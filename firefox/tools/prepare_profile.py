#!/usr/bin/env python3
"""Prepare a Firefox profile for the RuneCast temporary add-on.

Two things are fixed before every launch:

* Firefox's first-time "your new tab page was changed" doorhanger is stored as
  an ExtensionSettingsStore entry of type ``newTabNotification``.  Because the
  add-on is temporary and removed when Firefox exits, that confirmation is
  cleared on every shutdown, so the doorhanger would otherwise come back on
  every start.  We pre-seed the confirmation in ``extension-settings.json``.
* The launcher starts Firefox with ``--marionette``.  In that mode Firefox may
  apply its test-only "recommended" prefs, which replace the Firefox Accounts
  server with the dummy ``https://{server}/dummy/fxa`` URL.  As a result the
  built-in VPN (IP Protection) and Sync cannot get a token.  We keep
  ``remote.prefs.recommended`` disabled in ``user.js`` while the add-on is in
  use.

Only those small entries are added; the rest of the profile is untouched.
"""

from __future__ import annotations

import argparse
import configparser
import json
import os
import re
import sys
import time
from pathlib import Path

EXTENSION_ID = "runecast@thronel.local"
SETTINGS_VERSION = 3
USER_JS_PREF = 'user_pref("remote.prefs.recommended", false);'
USER_JS_MARKER = "// RuneCast: Firefox is started with --marionette; keep test prefs off."


def log(message: str) -> None:
    base = os.environ.get("XDG_CONFIG_HOME")
    root = Path(base) / "RuneCast" if base else Path.home() / ".config" / "RuneCast"
    try:
        root.mkdir(parents=True, exist_ok=True)
        stamp = time.strftime("%Y-%m-%d %H:%M:%S")
        with (root / "firefox-launcher.log").open("a", encoding="utf-8") as handle:
            handle.write(f"{stamp} prepare_profile: {message}\n")
    except OSError:
        pass


def profile_roots() -> list[Path]:
    roots = []
    config_home = os.environ.get("XDG_CONFIG_HOME")
    if config_home:
        roots.append(Path(config_home) / "mozilla" / "firefox")
    else:
        roots.append(Path.home() / ".config" / "mozilla" / "firefox")
    roots.append(Path.home() / ".mozilla" / "firefox")
    return roots


def parse_profiles(ini_path: Path) -> tuple[dict[str, dict[str, str]], Path]:
    parser = configparser.RawConfigParser()
    parser.read(ini_path, encoding="utf-8")
    sections: dict[str, dict[str, str]] = {}
    for section in parser.sections():
        sections[section] = {
            key.lower(): parser.get(section, key) for key in parser.options(section)
        }
    return sections, ini_path.parent


def resolve_profile_path(value: str, base: Path) -> Path:
    path = Path(value).expanduser()
    if not path.is_absolute():
        path = base / path
    return path.resolve()


def find_profile(name: str | None = None) -> Path | None:
    for root in profile_roots():
        ini = root / "profiles.ini"
        if not ini.is_file():
            continue
        try:
            sections, base = parse_profiles(ini)
        except Exception:  # noqa: BLE001
            continue

        by_name: dict[str, Path] = {}
        default_path: Path | None = None
        install_default: str | None = None

        for section, values in sections.items():
            if section.startswith("Profile"):
                raw = values.get("path")
                if not raw:
                    continue
                profile_path = resolve_profile_path(raw, base)
                profile_name = values.get("name", "")
                if profile_name:
                    by_name[profile_name] = profile_path
                if values.get("default") == "1":
                    default_path = profile_path
            elif section.startswith("Install"):
                install_default = values.get("default") or install_default

        if name:
            return by_name.get(name)

        if install_default:
            for section, values in sections.items():
                if section.startswith("Profile") and values.get("path"):
                    candidate = resolve_profile_path(values["path"], base)
                    if candidate.name == install_default or values.get("name") == install_default:
                        return candidate
        if default_path:
            return default_path
    return None


def ensure_marionette_pref(profile: Path) -> None:
    """Keep Firefox test prefs from breaking FxA, Sync and the built-in VPN."""
    path = profile / "user.js"
    try:
        text = path.read_text(encoding="utf-8") if path.exists() else ""
    except OSError as exc:
        log(f"cannot read {path}: {exc}")
        return

    active = re.search(
        r'^\s*user_pref\(\s*["\']remote\.prefs\.recommended["\']\s*,\s*false\s*\)\s*;',
        text,
        re.MULTILINE,
    )
    if active:
        return

    addition = f"{USER_JS_MARKER}\n{USER_JS_PREF}\n"
    text = text.rstrip() + ("\n\n" if text.strip() else "") + addition
    try:
        tmp = path.with_suffix(".tmp")
        tmp.write_text(text, encoding="utf-8")
        tmp.replace(path)
    except OSError as exc:
        log(f"cannot update {path}: {exc}")
        return
    log(f"disabled Marionette recommended prefs in {path}")


def seed(profile: Path) -> None:
    profile = profile.expanduser().resolve()
    if not profile.is_dir():
        log(f"profile not found: {profile}")
        return

    ensure_marionette_pref(profile)

    path = profile / "extension-settings.json"
    if path.exists():
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except Exception as exc:  # noqa: BLE001
            log(f"cannot parse {path}: {exc}")
            return
        if not isinstance(data, dict):
            log(f"unexpected settings root in {path}")
            return
    else:
        data = {
            "version": SETTINGS_VERSION,
            "prefs": {},
            "url_overrides": {},
            "default_search": {},
            "commands": {},
            "homepageNotification": {},
            "tabHideNotification": {},
            "newTabNotification": {},
        }

    changed = False
    now = int(time.time() * 1000)

    for store_name in ("newTabNotification", "homepageNotification"):
        notifications = data.setdefault(store_name, {})
        if not isinstance(notifications, dict):
            notifications = {}
            data[store_name] = notifications

        current = notifications.get(EXTENSION_ID)
        already = (
            isinstance(current, dict)
            and isinstance(current.get("precedenceList"), list)
            and any(
                isinstance(item, dict)
                and item.get("id") == EXTENSION_ID
                and item.get("value") is True
                for item in current["precedenceList"]
            )
        )
        if already:
            continue

        notifications[EXTENSION_ID] = {
            "initialValue": False,
            "precedenceList": [
                {
                    "id": EXTENSION_ID,
                    "installDate": now,
                    "value": True,
                    "enabled": True,
                }
            ],
        }
        changed = True

    if not changed:
        return

    tmp = path.with_suffix(".tmp")
    tmp.write_text(
        json.dumps(data, ensure_ascii=False, separators=(",", ":")),
        encoding="utf-8",
    )
    tmp.replace(path)
    log(f"seeded new-tab confirmation in {path}")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--profile", help="absolute or relative profile directory")
    parser.add_argument("--name", help="Firefox profile name from profiles.ini")
    args = parser.parse_args()

    try:
        if args.profile:
            profile = Path(args.profile).expanduser()
            if not profile.is_absolute():
                profile = (Path.cwd() / profile).resolve()
        else:
            profile = find_profile(args.name)
        if profile is None:
            log("could not determine the default profile")
            return 0
        seed(profile)
        return 0
    except Exception as exc:  # noqa: BLE001
        log(f"failed: {exc}")
        return 0


if __name__ == "__main__":
    sys.exit(main())
