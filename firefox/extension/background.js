"use strict";

/* When Firefox starts, the temporary add-on is installed a moment after the
 * first window begins loading.  If that window shows the built-in new tab
 * (or a blank/home page), replace it with the RuneCast page as soon as the
 * add-on is ready.  Normal restored pages are left alone.
 */

const NEWTAB_URL = browser.runtime.getURL("newtab.html");
const HOME_URLS = new Set(["about:newtab", "about:home", "about:blank"]);
const reloaded = new Set();
let startupGuard = true;

setTimeout(() => {
  startupGuard = false;
}, 20000);

function isStartupUrl(url) {
  return HOME_URLS.has(url) || url === NEWTAB_URL;
}

async function fixTab(tab) {
  if (!tab || !tab.active || tab.pinned) return;

  const url = tab.url || "";
  if (!isStartupUrl(url)) return;

  try {
    if (url === NEWTAB_URL) {
      // A first load may have failed before the add-on was ready.  Reload it
      // once, but do not reload a page that is still loading or one that
      // already rendered the RuneCast document.
      if (tab.status === "complete" && tab.title !== "RuneCast" && !reloaded.has(tab.id)) {
        reloaded.add(tab.id);
        await browser.tabs.reload(tab.id);
      }
      return;
    }

    await browser.tabs.update(tab.id, { url: NEWTAB_URL });
  } catch (error) {
    console.warn("RuneCast: cannot replace the startup tab", error);
  }
}

async function fixActiveTabs() {
  try {
    const windows = await browser.windows.getAll({ populate: true });
    for (const win of windows) {
      const active = (win.tabs || []).find((tab) => tab.active);
      if (active) await fixTab(active);
    }
  } catch (error) {
    console.warn("RuneCast: cannot inspect windows", error);
  }
}

browser.tabs.onUpdated.addListener((tabId, changeInfo, tab) => {
  if (!startupGuard || !changeInfo.url || !isStartupUrl(changeInfo.url)) return;
  fixTab(tab);
});

browser.runtime.onInstalled.addListener(() => {
  fixActiveTabs();
});

browser.runtime.onStartup.addListener(() => {
  fixActiveTabs();
});

fixActiveTabs();
setTimeout(fixActiveTabs, 400);
setTimeout(fixActiveTabs, 1200);
setTimeout(fixActiveTabs, 2500);
