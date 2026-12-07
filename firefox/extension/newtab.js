"use strict";

/* RuneCast for Firefox — hex rune field on the new tab page.
 *
 * Geometry and palette follow RuneCast / Hex Casting:
 * axial coordinates, six neighbours, no reused edges, no 180° turns.
 * Drawing and matching happen locally; executing the bound command goes
 * through the native messaging host (see host/runecast_firefox_host.py).
 */

const APP_NAME = "runecast_firefox";
const SQRT3 = Math.sqrt(3);
const TAU = Math.PI * 2;
const HOLD_SECONDS = 0.55;
const FADE_SECONDS = 0.35;

const DIRS = [
  [1, -1], // NE
  [1, 0],  // E
  [0, 1],  // SE
  [-1, 1], // SW
  [-1, 0], // W
  [0, -1], // NW
];

const START_DOT = [91, 123, 215];

const PALETTES = {
  wip: { tail: [100, 200, 255], head: [254, 203, 230] },
  ok: { tail: [115, 133, 222], head: [254, 203, 230] },
  unresolved: { tail: [127, 127, 127], head: [204, 204, 204] },
  error: { tail: [222, 98, 98], head: [255, 199, 160] },
};

/* ------------------------------------------------------------------ math */

function clamp(value, low, high) {
  return Math.max(low, Math.min(high, value));
}

function lerp(a, b, t) {
  return a + (b - a) * t;
}

function pyRound(value) {
  const floor = Math.floor(value);
  const fraction = value - floor;
  if (fraction > 0.5) return floor + 1;
  if (fraction < 0.5) return floor;
  return floor % 2 === 0 ? floor : floor + 1;
}

function coordToPx(q, r, size, ox, oy) {
  return [SQRT3 * size * (q + r / 2) + ox, 1.5 * size * r + oy];
}

function pxToCoord(x, y, size, ox, oy) {
  const qf = (x - ox) / (SQRT3 * size) - (y - oy) / (3 * size);
  const rf = (y - oy) / (1.5 * size);
  const sf = -qf - rf;

  let q = pyRound(qf);
  let r = pyRound(rf);
  let s = pyRound(sf);

  const dq = Math.abs(q - qf);
  const dr = Math.abs(r - rf);
  const ds = Math.abs(s - sf);

  if (dq > dr && dq > ds) {
    q = -r - s;
  } else if (dr > ds) {
    r = -q - s;
  } else {
    s = -q - r;
  }

  return [q, r];
}

function snapDirection(dx, dy) {
  const angle = Math.atan2(dy, dx);
  const sector = Math.round(angle / (Math.PI / 3));
  return ((sector + 1) % 6 + 6) % 6;
}

function opposite(direction) {
  return (direction + 3) % 6;
}

function hexDistance(a, b) {
  const dq = a[0] - b[0];
  const dr = a[1] - b[1];
  return Math.floor((Math.abs(dq) + Math.abs(dq + dr) + Math.abs(dr)) / 2);
}

function normalizePoints(points) {
  if (!points.length) return [];
  const [oq, or] = points[0];
  return points.map(([q, r]) => [q - oq, r - or]);
}

function patternKey(points) {
  return normalizePoints(points).map(([q, r]) => `${q},${r}`).join(";");
}

function pointKey(q, r) {
  return `${q},${r}`;
}

function edgeKey(a, b) {
  const ka = pointKey(a[0], a[1]);
  const kb = pointKey(b[0], b[1]);
  return ka < kb ? `${ka}|${kb}` : `${kb}|${ka}`;
}

function fitTransform(points, width, height, padding = 10, base = 0.85) {
  const pts = normalizePoints(points);
  if (!pts.length) {
    return { hex: 20, ox: width / 2, oy: height / 2 };
  }

  const raw = pts.map(([q, r]) => coordToPx(q, r, 1, 0, 0));
  const minX = Math.min(...raw.map((p) => p[0]));
  const maxX = Math.max(...raw.map((p) => p[0]));
  const minY = Math.min(...raw.map((p) => p[1]));
  const maxY = Math.max(...raw.map((p) => p[1]));

  const spanX = Math.max(maxX - minX, 1e-6);
  const spanY = Math.max(maxY - minY, 1e-6);
  const usableW = Math.max(width - 2 * padding, 1);
  const usableH = Math.max(height - 2 * padding, 1);

  let scale = Math.min(usableW / spanX, usableH / spanY) * base;
  scale = Math.max(scale, 2);

  const ox = width / 2 - ((minX + maxX) / 2) * scale;
  const oy = height / 2 - ((minY + maxY) / 2) * scale;
  return { hex: scale, ox, oy };
}

/* --------------------------------------------------------------- builder */

class PatternBuilder {
  constructor(start, hexSize, origin) {
    this.start = start;
    this.hex = hexSize;
    this.origin = origin;
    this.coords = [start];
    this.dirs = [];
    this.edges = new Set();
  }

  get current() {
    return this.coords[this.coords.length - 1];
  }

  get empty() {
    return this.dirs.length === 0;
  }

  screenPoints() {
    return this.coords.map(([q, r]) =>
      coordToPx(q, r, this.hex, this.origin[0], this.origin[1])
    );
  }

  normalized() {
    return normalizePoints(this.coords);
  }

  feed(mx, my) {
    const [ax, ay] = coordToPx(this.current[0], this.current[1], this.hex, this.origin[0], this.origin[1]);
    const dx = mx - ax;
    const dy = my - ay;
    const threshold = this.hex * 0.78;
    if (dx * dx + dy * dy < threshold * threshold) return false;

    const direction = snapDirection(dx, dy);
    const lastDirection = this.dirs[this.dirs.length - 1];

    if (this.dirs.length && direction === opposite(lastDirection)) {
      const current = this.coords.pop();
      const previous = this.coords[this.coords.length - 1];
      this.edges.delete(edgeKey(previous, current));
      this.dirs.pop();
      return true;
    }

    const [dq, dr] = DIRS[direction];
    const target = [this.current[0] + dq, this.current[1] + dr];
    const key = edgeKey(this.current, target);
    if (this.edges.has(key)) return false;

    this.dirs.push(direction);
    this.coords.push(target);
    this.edges.add(key);
    return true;
  }
}

/* ------------------------------------------------------------------ draw */

function screenColor([r, g, b]) {
  return [
    Math.floor((r + 255) / 2),
    Math.floor((g + 255) / 2),
    Math.floor((b + 255) / 2),
  ];
}

function drawHex(ctx, x, y, radius, fill) {
  ctx.beginPath();
  for (let i = 0; i < 6; i += 1) {
    const angle = (TAU * i) / 6;
    const px = x + Math.cos(angle) * radius;
    const py = y + Math.sin(angle) * radius;
    if (i === 0) ctx.moveTo(px, py);
    else ctx.lineTo(px, py);
  }
  ctx.closePath();
  ctx.fillStyle = fill;
  ctx.fill();
}

function zappyPath(points, hexSize, time, wobble) {
  const path = new Path2D();
  if (!points.length) return path;

  path.moveTo(points[0][0], points[0][1]);
  if (points.length < 2) return path;

  let cumulative = 0;
  for (let i = 0; i < points.length - 1; i += 1) {
    const [x1, y1] = points[i];
    const [x2, y2] = points[i + 1];
    const segment = Math.hypot(x2 - x1, y2 - y1);
    if (segment <= 0.001) continue;

    if (wobble <= 0.001) {
      path.lineTo(x2, y2);
      cumulative += segment;
      continue;
    }

    const hops = 9;
    for (let j = 1; j <= hops; j += 1) {
      const t = j / hops;
      const envelope = clamp(8 * (0.5 - Math.abs(0.5 - t)), 0, 1);
      const amplitude = Math.min(hexSize * 0.11, segment * 0.1) * envelope * wobble;
      const phase = ((cumulative + segment * t) / Math.max(hexSize, 1)) * 2;
      const ox = Math.sin(phase * 1.17 + time * 2.1 + i * 0.83) * amplitude;
      const oy = Math.cos(phase * 0.93 + time * 2.55 + i * 1.27) * amplitude;
      path.lineTo(x1 + (x2 - x1) * t + ox, y1 + (y2 - y1) * t + oy);
    }
    cumulative += segment;
  }
  return path;
}

function gradientFor(ctx, points, tail, head) {
  const start = points[0];
  let end = points[points.length - 1];

  if (Math.hypot(end[0] - start[0], end[1] - start[1]) < 2) {
    let farthest = start;
    let best = -1;
    for (const point of points) {
      const distance = Math.hypot(point[0] - start[0], point[1] - start[1]);
      if (distance > best) {
        best = distance;
        farthest = point;
      }
    }
    end = farthest;
    if (Math.hypot(end[0] - start[0], end[1] - start[1]) < 2) {
      end = [start[0] + 1, start[1] + 1];
    }
  }

  const gradient = ctx.createLinearGradient(start[0], start[1], end[0], end[1]);
  gradient.addColorStop(0, `rgba(${tail[0]},${tail[1]},${tail[2]},1)`);
  gradient.addColorStop(1, `rgba(${head[0]},${head[1]},${head[2]},1)`);
  return gradient;
}

function paintRune(ctx, points, options = {}) {
  const {
    hex: hexSize = 64,
    time = 0,
    kind = "wip",
    wobble = 1,
    alpha = 1,
    nodeCount = null,
    showStart = true,
  } = options;

  if (!points.length || alpha <= 0.001) return;
  const palette = PALETTES[kind] || PALETTES.wip;

  ctx.save();
  ctx.globalAlpha = clamp(alpha, 0, 1);
  ctx.lineCap = "round";
  ctx.lineJoin = "round";

  if (points.length >= 2) {
    const path = zappyPath(points, hexSize, time, wobble);
    const coreTail = screenColor(palette.tail);
    const coreHead = screenColor(palette.head);

    ctx.strokeStyle = "rgba(0,0,0,0.451)";
    ctx.lineWidth = Math.max(2, hexSize * 0.2);
    ctx.stroke(path);

    const layers = [
      [0.36, 20 / 255, palette.tail, palette.head],
      [0.175, 62 / 255, palette.tail, palette.head],
      [0.1, 145 / 255, palette.tail, palette.head],
      [0.056, 1, coreTail, coreHead],
    ];

    for (const [widthMultiplier, layerAlpha, tail, head] of layers) {
      ctx.globalAlpha = clamp(alpha, 0, 1) * layerAlpha;
      ctx.strokeStyle = gradientFor(ctx, points, tail, head);
      ctx.lineWidth = Math.max(1.2, hexSize * widthMultiplier);
      ctx.stroke(path);
    }

    ctx.globalAlpha = clamp(alpha, 0, 1);
    const count = nodeCount === null ? points.length : Math.min(nodeCount, points.length);
    const nodeRadius = Math.max(1.2, hexSize * 0.048);
    for (let i = 1; i < count; i += 1) {
      const [x, y] = points[i];
      drawHex(ctx, x, y, nodeRadius * 2.7, "rgba(0,0,0,0.373)");
      drawHex(ctx, x, y, nodeRadius * 2.1, `rgba(${palette.head[0]},${palette.head[1]},${palette.head[2]},0.125)`);
      drawHex(ctx, x, y, nodeRadius, `rgba(${palette.head[0]},${palette.head[1]},${palette.head[2]},0.922)`);
    }
  }

  if (showStart) {
    const [x, y] = points[0];
    const radius = Math.max(2, hexSize * 0.105);
    drawHex(ctx, x, y, radius * 2.8, "rgba(0,0,0,0.451)");
    drawHex(ctx, x, y, radius * 2.4, "rgba(91,123,215,0.212)");
    drawHex(ctx, x, y, radius * 1.35, "rgba(91,123,215,0.706)");
    drawHex(ctx, x, y, radius, `rgba(${START_DOT[0]},${START_DOT[1]},${START_DOT[2]},1)`);
    drawHex(ctx, x, y, radius * 0.42, "rgba(255,255,255,0.412)");
  }

  ctx.restore();
}

/* ------------------------------------------------------------------ page */

const canvas = document.getElementById("surface");
const ctx = canvas.getContext("2d");
const clockEl = document.getElementById("clock");
const dateEl = document.getElementById("date");
const hintEl = document.getElementById("hint");
const toastEl = document.getElementById("toast");
const toastTitleEl = document.getElementById("toast-title");
const toastDetailEl = document.getElementById("toast-detail");
const hostErrorEl = document.getElementById("host-error");
const hostErrorDetailEl = document.getElementById("host-error-detail");
const hostRetryEl = document.getElementById("host-retry");
const runesToggleEl = document.getElementById("runes-toggle");
const runeCountEl = document.getElementById("rune-count");
const panelEl = document.getElementById("panel");
const panelCloseEl = document.getElementById("panel-close");
const runesRefreshEl = document.getElementById("runes-refresh");
const panelStatusEl = document.getElementById("panel-status");
const runeListEl = document.getElementById("rune-list");

const api = typeof browser !== "undefined" ? browser : null;

let viewWidth = 0;
let viewHeight = 0;
let dpr = 1;
let hexSize = 64;
let origin = [0, 0];
let density = 1;
let fullGrid = true;

const gridCache = document.createElement("canvas");
let gridCacheDirty = true;

let builder = null;
let drawing = false;
let used = new Set();
let cursor = { x: 0, y: 0, inside: false };
let result = null;
let hintHidden = false;

let runes = [];
let lastLoadAt = 0;
let toastTimer = null;
let panelCloseTimer = null;
let panelOpen = false;

function computeGeometry() {
  hexSize = Math.max(
    18,
    Math.sqrt((Math.max(viewWidth, 1) * Math.max(viewHeight, 1)) / 512) /
      Math.max(0.4, Math.min(2, density || 1))
  );
  origin = [viewWidth / 2, viewHeight / 2];
}

function resize() {
  viewWidth = window.innerWidth;
  viewHeight = window.innerHeight;
  dpr = Math.max(1, window.devicePixelRatio || 1);

  canvas.width = Math.max(1, Math.round(viewWidth * dpr));
  canvas.height = Math.max(1, Math.round(viewHeight * dpr));
  canvas.style.width = `${viewWidth}px`;
  canvas.style.height = `${viewHeight}px`;

  computeGeometry();
  gridCacheDirty = true;
}

function gridBounds() {
  const corners = [
    [0, 0],
    [viewWidth, 0],
    [0, viewHeight],
    [viewWidth, viewHeight],
  ].map(([x, y]) => pxToCoord(x, y, hexSize, origin[0], origin[1]));

  const qs = corners.map((c) => c[0]);
  const rs = corners.map((c) => c[1]);
  return [
    Math.min(...qs) - 2,
    Math.max(...qs) + 2,
    Math.min(...rs) - 2,
    Math.max(...rs) + 2,
  ];
}

function buildGridCache() {
  const width = Math.max(1, Math.round(viewWidth * dpr));
  const height = Math.max(1, Math.round(viewHeight * dpr));

  if (gridCache.width !== width || gridCache.height !== height) {
    gridCache.width = width;
    gridCache.height = height;
  }

  const g = gridCache.getContext("2d");
  g.setTransform(dpr, 0, 0, dpr, 0, 0);
  g.clearRect(0, 0, viewWidth, viewHeight);

  if (!fullGrid) return;

  const [qmin, qmax, rmin, rmax] = gridBounds();
  const baseRadius = Math.max(1.3, hexSize * 0.05);

  for (let q = qmin; q <= qmax; q += 1) {
    for (let r = rmin; r <= rmax; r += 1) {
      const [x, y] = coordToPx(q, r, hexSize, origin[0], origin[1]);
      if (x < -hexSize || x > viewWidth + hexSize || y < -hexSize || y > viewHeight + hexSize) {
        continue;
      }
      drawHex(g, x, y, baseRadius * 1.8, "rgba(0,0,0,0.18)");
      drawHex(g, x, y, baseRadius, "rgba(210,200,220,0.243)");
    }
  }
}

function drawUsed(g) {
  if (!used.size) return;
  const baseRadius = Math.max(1.3, hexSize * 0.05);
  for (const key of used) {
    const [q, r] = key.split(",").map(Number);
    const [x, y] = coordToPx(q, r, hexSize, origin[0], origin[1]);
    drawHex(g, x, y, baseRadius * 1.8, "rgba(0,0,0,0.035)");
    drawHex(g, x, y, baseRadius, "rgba(210,200,220,0.051)");
  }
}

function drawGuides(g) {
  if (!cursor.inside) return;

  const center = pxToCoord(cursor.x, cursor.y, hexSize, origin[0], origin[1]);
  const guideRadius = 3;

  for (let dq = -guideRadius; dq <= guideRadius; dq += 1) {
    for (let dr = -guideRadius; dr <= guideRadius; dr += 1) {
      if (hexDistance([dq, dr], [0, 0]) > guideRadius) continue;
      const q = center[0] + dq;
      const r = center[1] + dr;
      if (used.has(pointKey(q, r))) continue;

      const [x, y] = coordToPx(q, r, hexSize, origin[0], origin[1]);
      const distance = Math.hypot(x - cursor.x, y - cursor.y);
      const t = clamp(1 - (distance - hexSize) / (guideRadius * hexSize), 0, 1);
      if (t <= 0) continue;

      const radius = Math.max(1, t * hexSize * 0.08);
      const red = Math.round(255 * lerp(0.4, 0.5, t));
      const green = Math.round(255 * lerp(0.8, 1.0, t));
      const blue = Math.round(255 * lerp(0.7, 0.9, t));
      const alpha = Math.round(255 * t);

      drawHex(g, x, y, radius * 2.4, `rgba(0,0,0,${0.353 * t})`);
      if (t > 0.3) {
        drawHex(g, x, y, radius * 2.5, `rgba(${red},${green},${blue},${0.18 * t})`);
      }
      drawHex(g, x, y, radius, `rgba(${red},${green},${blue},${alpha / 255})`);
    }
  }
}

let lastFrameTime = 0;

function frame(now) {
  requestAnimationFrame(frame);

  if (document.hidden) return;

  const time = now / 1000;
  lastFrameTime = time;

  ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
  ctx.clearRect(0, 0, viewWidth, viewHeight);

  if (cursor.inside && !result) {
    const halo = ctx.createRadialGradient(
      cursor.x,
      cursor.y,
      0,
      cursor.x,
      cursor.y,
      hexSize * 4.2
    );
    halo.addColorStop(0, "rgba(150,95,230,0.078)");
    halo.addColorStop(1, "rgba(0,0,0,0)");
    ctx.fillStyle = halo;
    ctx.fillRect(0, 0, viewWidth, viewHeight);
  }

  if (gridCacheDirty) {
    buildGridCache();
    gridCacheDirty = false;
  }

  ctx.drawImage(gridCache, 0, 0, viewWidth, viewHeight);
  drawUsed(ctx);

  if (!result) drawGuides(ctx);

  if (builder) {
    const points = builder.screenPoints();
    if (drawing) {
      const last = points[points.length - 1];
      if (Math.hypot(cursor.x - last[0], cursor.y - last[1]) > 1.5) {
        points.push([cursor.x, cursor.y]);
      }
    }
    paintRune(ctx, points, {
      hex: hexSize,
      time,
      kind: "wip",
      wobble: 1,
      alpha: 1,
      nodeCount: builder.coords.length,
    });
  } else if (result) {
    const age = time - result.at;
    const alpha = age <= HOLD_SECONDS ? 1 : Math.max(0, 1 - (age - HOLD_SECONDS) / FADE_SECONDS);

    if (alpha <= 0) {
      result = null;
      used = new Set();
    } else {
      paintRune(ctx, result.points, {
        hex: result.hex,
        time,
        kind: result.kind,
        wobble: 0.55,
        alpha,
        nodeCount: result.vertices,
      });
    }
  }
}

/* ------------------------------------------------------------- interaction */

function hideHint() {
  if (hintHidden) return;
  hintHidden = true;
  hintEl.classList.add("hidden");
}

function cancelDrawing() {
  builder = null;
  drawing = false;
  used = new Set();
  result = null;
}

function startDrawing(event) {
  if (panelOpen) closePanel();
  hideHint();
  result = null;

  cursor.x = event.clientX;
  cursor.y = event.clientY;
  cursor.inside = true;

  const start = pxToCoord(event.clientX, event.clientY, hexSize, origin[0], origin[1]);
  builder = new PatternBuilder(start, hexSize, origin);
  drawing = true;
  used = new Set([pointKey(start[0], start[1])]);
}

function finishDrawing() {
  if (!drawing) return;
  drawing = false;

  const current = builder;
  builder = null;

  if (!current || current.empty) {
    used = new Set();
    return;
  }

  const normalized = current.normalized();
  const points = current.screenPoints();
  const vertices = current.coords.length;
  used = new Set(current.coords.map(([q, r]) => pointKey(q, r)));

  applyRune(normalized, points, vertices);
}

function applyRune(normalized, points, vertices) {
  const rune = findRune(normalized);
  const kind = rune ? "ok" : "unresolved";

  result = {
    kind,
    points,
    vertices,
    hex: hexSize,
    at: lastFrameTime || performance.now() / 1000,
  };

  if (!rune) {
    showToast("Руна не распознана", "error", "Такой формы нет среди рун RuneCast");
    return;
  }

  showToast(`✦ ${rune.name}`, "ok", rune.target || "команда запущена");
  executeRune(rune, false).then((ok) => {
    if (!ok && result) result.kind = "error";
  });
}

function findRune(points) {
  const key = patternKey(points);
  if (!key || key.indexOf(";") === -1) return null;
  return runes.find((rune) => patternKey(rune.points) === key) || null;
}

function onPointerDown(event) {
  if (event.button !== 0) {
    if (event.button === 2) cancelDrawing();
    return;
  }
  event.preventDefault();
  startDrawing(event);
  try {
    canvas.setPointerCapture(event.pointerId);
  } catch (_) {
    /* ignore */
  }
}

function onPointerMove(event) {
  cursor.x = event.clientX;
  cursor.y = event.clientY;
  cursor.inside = true;

  if (drawing && builder) {
    if (builder.feed(cursor.x, cursor.y)) {
      used = new Set(builder.coords.map(([q, r]) => pointKey(q, r)));
    }
  }
}

function onPointerUp(event) {
  if (event.button !== 0) return;
  finishDrawing();
  try {
    canvas.releasePointerCapture(event.pointerId);
  } catch (_) {
    /* ignore */
  }
}

function onPointerCancel() {
  cancelDrawing();
}

function onContextMenu(event) {
  event.preventDefault();
  cancelDrawing();
}

function onKeyDown(event) {
  if (event.key === "Escape") {
    cancelDrawing();
    closePanel();
  }
}

/* ---------------------------------------------------------------- toasts */

function showToast(title, kind, detail) {
  toastTitleEl.textContent = title;
  toastDetailEl.textContent = detail || "";
  toastEl.className = `toast show ${kind || ""}`.trim();

  if (toastTimer) clearTimeout(toastTimer);
  toastTimer = setTimeout(() => {
    toastEl.className = "toast";
  }, 2800);
}

function showHostError(detail) {
  hostErrorDetailEl.textContent = detail || "Не удалось связаться с мостом RuneCast.";
  hostErrorDetailEl.title = detail || "";
  hostErrorEl.hidden = false;
}

function hideHostError() {
  hostErrorEl.hidden = true;
}

/* ------------------------------------------------------------------ host */

function validRune(raw) {
  if (!raw || typeof raw !== "object") return null;
  if (typeof raw.id !== "string" || !raw.id) return null;
  if (!Array.isArray(raw.points) || raw.points.length < 2) return null;

  const points = [];
  for (const point of raw.points) {
    if (!Array.isArray(point) || point.length !== 2) return null;
    const q = Number(point[0]);
    const r = Number(point[1]);
    if (!Number.isFinite(q) || !Number.isFinite(r)) return null;
    points.push([Math.trunc(q), Math.trunc(r)]);
  }

  return {
    id: raw.id,
    name: String(raw.name || "Без названия").slice(0, 64),
    points: normalizePoints(points),
    target: String(raw.target || ""),
    args: String(raw.args || ""),
  };
}

async function sendMessage(message) {
  if (!api || !api.runtime || !api.runtime.sendNativeMessage) {
    throw new Error("Native messaging API недоступен");
  }
  return api.runtime.sendNativeMessage(APP_NAME, message);
}

async function loadRunes(manual = false) {
  panelStatusEl.textContent = "загрузка…";

  try {
    const response = await sendMessage({ cmd: "list" });
    if (!response || response.ok !== true) {
      throw new Error((response && response.error) || "мост вернул пустой ответ");
    }

    runes = (Array.isArray(response.runes) ? response.runes : [])
      .map(validRune)
      .filter(Boolean);

    const settings = response.settings || {};
    fullGrid = settings.full_grid !== false;
    const nextDensity = Number(settings.grid_density);
    density = Number.isFinite(nextDensity) ? clamp(nextDensity, 0.6, 1.6) : 1;

    computeGeometry();
    gridCacheDirty = true;

    runeCountEl.textContent = String(runes.length);
    panelStatusEl.textContent = `${runes.length} рун · мост активен`;
    hideHostError();
    renderPanel();

    lastLoadAt = Date.now();

    if (manual) {
      showToast("Руны обновлены", "ok", `${runes.length} шт. из RuneCast`);
    }
  } catch (error) {
    runes = [];
    runeCountEl.textContent = "0";
    panelStatusEl.textContent = "мост недоступен";
    renderPanel();
    showHostError(String((error && error.message) || error));
  }
}

async function executeRune(rune, fromCard) {
  try {
    const response = await sendMessage({ cmd: "run", id: rune.id });
    if (!response || response.ok !== true) {
      throw new Error((response && response.error) || "не удалось выполнить команду");
    }
    if (fromCard) {
      showToast(`✦ ${rune.name}`, "ok", rune.target || "команда запущена");
    }
    return true;
  } catch (error) {
    showToast("Ошибка запуска", "error", String((error && error.message) || error));
    return false;
  }
}

/* ----------------------------------------------------------------- panel */

function displayTarget(rune) {
  const parts = [rune.target, rune.args].filter((part) => part && part.trim());
  return parts.join(" ") || "без команды";
}

function paintPreview(preview, points) {
  const width = 88;
  const height = 56;
  const scale = Math.max(1, window.devicePixelRatio || 1);

  preview.width = Math.round(width * scale);
  preview.height = Math.round(height * scale);

  const g = preview.getContext("2d");
  g.setTransform(scale, 0, 0, scale, 0, 0);
  g.clearRect(0, 0, width, height);

  const norm = normalizePoints(points);
  if (norm.length < 2) return;

  const transform = fitTransform(norm, width, height, 10, 0.88);
  const screen = norm.map(([q, r]) => coordToPx(q, r, transform.hex, transform.ox, transform.oy));

  paintRune(g, screen, {
    hex: transform.hex,
    time: 0.4,
    kind: "ok",
    wobble: 0.35,
    alpha: 1,
  });
}

function makeRuneCard(rune) {
  const card = document.createElement("button");
  card.type = "button";
  card.className = "rune-card";
  card.title = displayTarget(rune);

  const preview = document.createElement("canvas");
  preview.setAttribute("aria-hidden", "true");

  const meta = document.createElement("div");
  meta.className = "rune-meta";

  const name = document.createElement("div");
  name.className = "rune-name";
  name.textContent = rune.name;

  const target = document.createElement("div");
  target.className = "rune-target";
  target.textContent = displayTarget(rune);

  meta.append(name, target);
  card.append(preview, meta);

  card.addEventListener("click", () => {
    executeRune(rune, true);
  });

  requestAnimationFrame(() => paintPreview(preview, rune.points));
  return card;
}

function renderPanel() {
  runeListEl.textContent = "";

  if (!runes.length) {
    const empty = document.createElement("div");
    empty.className = "rune-empty";

    const title = document.createElement("strong");
    title.textContent = "Пока нет рун";

    const text = document.createElement("span");
    text.textContent = "Добавьте их в RuneCast: Win + Shift + D, затем «＋ Новая руна».";

    empty.append(title, text);
    runeListEl.append(empty);
    return;
  }

  for (const rune of runes) {
    runeListEl.append(makeRuneCard(rune));
  }
}

function openPanel() {
  if (panelCloseTimer) {
    clearTimeout(panelCloseTimer);
    panelCloseTimer = null;
  }
  panelOpen = true;
  document.body.classList.add("panel-open");
  panelEl.hidden = false;
  // Force a layout pass so the transform transition runs.
  void panelEl.offsetWidth;
  panelEl.classList.add("open");
  runesToggleEl.setAttribute("aria-expanded", "true");
  renderPanel();
}

function closePanel() {
  if (!panelOpen) return;
  panelOpen = false;
  document.body.classList.remove("panel-open");
  panelEl.classList.remove("open");
  runesToggleEl.setAttribute("aria-expanded", "false");
  panelCloseTimer = setTimeout(() => {
    if (!panelOpen) panelEl.hidden = true;
    panelCloseTimer = null;
  }, 320);
}

function togglePanel() {
  if (panelOpen) closePanel();
  else openPanel();
}

/* ----------------------------------------------------------------- clock */

function updateClock() {
  const now = new Date();
  clockEl.textContent = now.toLocaleTimeString("ru-RU", {
    hour: "2-digit",
    minute: "2-digit",
  });
  dateEl.textContent = now.toLocaleDateString("ru-RU", {
    weekday: "long",
    day: "numeric",
    month: "long",
  });
}

/* ------------------------------------------------------------------- init */

/* Test/debug hook; harmless in normal use. */
window.__runeCastDebug = {
  snapshot() {
    return {
      builder: builder ? builder.coords.map(([q, r]) => [q, r]) : null,
      dirs: builder ? [...builder.dirs] : [],
      used: [...used],
      result: result ? { kind: result.kind, vertices: result.vertices } : null,
      cursor: { ...cursor },
      hex: hexSize,
      origin: [...origin],
      runes: runes.map((rune) => ({ id: rune.id, name: rune.name, points: rune.points })),
    };
  },
};

function init() {
  resize();
  computeGeometry();
  updateClock();
  setInterval(updateClock, 1000);

  window.addEventListener("resize", resize);
  window.addEventListener("pointerdown", (event) => {
    if (event.target === canvas) onPointerDown(event);
  });
  window.addEventListener("pointermove", onPointerMove);
  window.addEventListener("pointerup", onPointerUp);
  window.addEventListener("pointercancel", onPointerCancel);
  window.addEventListener("keydown", onKeyDown);
  window.addEventListener("blur", () => {
    cursor.inside = false;
  });
  document.addEventListener("pointerleave", () => {
    cursor.inside = false;
  });
  canvas.addEventListener("contextmenu", onContextMenu);

  runesToggleEl.addEventListener("click", togglePanel);
  panelCloseEl.addEventListener("click", closePanel);
  runesRefreshEl.addEventListener("click", () => loadRunes(true));
  hostRetryEl.addEventListener("click", () => loadRunes(true));

  runesToggleEl.addEventListener("pointerdown", (event) => event.stopPropagation());
  panelEl.addEventListener("pointerdown", (event) => event.stopPropagation());

  document.addEventListener("visibilitychange", () => {
    if (!document.hidden && Date.now() - lastLoadAt > 60000) {
      loadRunes(false);
    }
  });

  renderPanel();
  loadRunes(false);
  requestAnimationFrame(frame);
}

init();
