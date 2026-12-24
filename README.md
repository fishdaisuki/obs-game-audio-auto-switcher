# OBS Game Audio Auto Switcher 1.0

A small Windows utility that follows the game you are playing and automatically switches an OBS Studio **Application Audio Capture** source to that game. Set it up once and you no longer need to edit the OBS source window by hand when you change games.

![English UI](language-previews/ui-preview-en.png)

## Features

- Detects game windows and switches the OBS source window automatically.
- **One-click setup** creates/reuses the `Game Audio` source, adds it to the chosen scene, enables the OBS WebSocket server when needed, and mutes all Desktop Audio inputs.
- Keeps `Desktop Audio` disabled while you capture game audio separately from Discord and browser audio.
- Manual source picker, auto-switch toggle, and a lock toggle that pauses automatic switching.
- Optional **When OBS starts** watcher: launches the tool when OBS starts, with a short delay handled automatically.
- Three interface languages: **English** (default), **简体中文**, and **繁體中文**. Use the globe icon menu at the top right; the choice is saved in `config.json`.
- No telemetry. The only network connection is to OBS WebSocket on your own machine (default `127.0.0.1:4455`).

## Requirements

- Windows 10 or Windows 11 (64-bit)
- OBS Studio with its WebSocket server (tested with OBS Studio 33.0.3)
- OBS's WebSocket server enabled, or let One-click setup enable it for you
- An Application Audio Capture source; One-click setup can create `Game Audio` for you

## Download and run

Download `OBSGameAudioAutoSwitcher_v1.0.zip` from the repository's Releases page and extract it. The app is portable; no installer is included.

1. Run `OBS Game Audio Auto Switcher.exe`.
2. Click **One-click setup** and follow the prompts.
3. Start your game.

The app opens in English. Use the globe-icon menu at the top right to switch to **简体中文** or **繁體中文**.

For full instructions, see:

- [English README](README.en.txt)
- [繁體中文 README](README.zh-TC.txt)
- [简体中文 README](README.zh-SC.txt)

## Important notes

- The executable is unsigned. Windows SmartScreen may show an **Unknown publisher** warning the first time it runs. Only download the release from this repository's Releases page.
- If **When OBS starts: Auto-launch this tool** is enabled, the watcher starts at sign-in and the Windows warning may appear again.
- OBS's **Application Audio Capture (BETA)** has a known issue that may cause distorted, robotic, or popping game audio. If this happens, try reloading the source or using Desktop Audio temporarily.
- This project is not affiliated with or endorsed by the OBS Project.

## Development disclosure

This project was developed with the help of AI coding tools. The maintainer set the requirements, tested the application, and is responsible for this release.

## Build from source

Tested with Python 3.11 on Windows.

```powershell
python -m venv .venv
.venv\Scripts\python -m pip install -r requirements-build.txt
.venv\Scripts\python -m unittest discover -s tests
.venv\Scripts\pyinstaller --noconfirm --clean --onedir --windowed `
  --name "OBS Game Audio Auto Switcher" `
  --icon assets\app-icon.ico `
  --add-data "assets\app-icon.ico;assets" `
  --version-file version_info.txt `
  app.py
```

The build output is a one-folder application in `dist\OBS Game Audio Auto Switcher\`. Copy the three `README*.txt` files and `config.example.json` (as `config.json` for a clean install) beside the executable.

## License

[MIT](LICENSE)
