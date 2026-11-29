# Bill Launcher

A modern, dark-themed **offline (cracked) Minecraft launcher** for Linux.
No Microsoft account needed — pick any username and play.

![python](https://img.shields.io/badge/python-3.8%2B-blue) ![tk](https://img.shields.io/badge/UI-tkinter%20dark-green)

## Run

```bash
cd ~/MinecraftLauncher
python3 launcher.py
```

A desktop shortcut is already installed (Applications menu → *Bill Launcher*).

## Features

- **Play page** — one-click Play. Client, libraries, assets, natives and the correct
  Mojang Java runtime (Java 8 / 17 / 21 / 25) are downloaded and SHA1-verified
  automatically, with a live progress bar and cancel button.
- **Installations** — create profiles for any version: releases (1.0 … 26.x),
  snapshots, old alpha/beta. Search + filter by type. Rename / delete / show folder.
- **Accounts (offline)** — multiple usernames with proper offline-mode UUIDs
  (`OfflinePlayer:<name>` UUID v3). Your username is your identity on cracked servers.
- **Settings** — RAM slider, custom resolution/fullscreen, Java (auto Mojang runtime
  or custom binary), extra JVM args, custom game folder.
- **Modern & legacy version formats** — `arguments` (1.13+ incl. 26.x) and
  `minecraftArguments` (legacy) JSON handled, natives extracted, log4j config wired.

## Notes

- Singleplayer works fully offline. Multiplayer works on **offline-mode (cracked)
  servers**; premium-only servers will reject offline sessions.
- Game files live in `~/MinecraftLauncher/minecraft/` (versions, libraries, assets,
  runtimes, saves, logs). Worlds are in `minecraft/saves/`.
- Launch logs: `minecraft/logs/`. Launcher error log: `logs/launcher-error.log`.
- Console self-test (no UI):
  `python3 launcher.py --selftest --version 1.8.9 --launch`
- Regenerate the icon: `python3 make_icon.py`

## Files

| File | Purpose |
|---|---|
| `launcher.py` | Engine: Mojang API, downloads, Java runtimes, command builder, self-test |
| `ui_app.py` | Dark tkinter UI (Play / Installations / Settings, dialogs, toasts) |
| `config.json` | Accounts, settings, installations |
| `icon.png` | App icon (pixel-art grass block) |
