# Changelog

## 1.0 — 2026-12-24

Initial public release.

### Highlights

- Renamed the app to **OBS Game Audio Auto Switcher**.
- Added **English**, **简体中文**, and **繁體中文** interfaces.
- English is the default interface language. The current language can be changed with the globe icon menu at the top right and is saved in `config.json`.
- Added English and Simplified Chinese README translations, and renamed the README files to `README.en.txt`, `README.zh-TC.txt`, and `README.zh-SC.txt`.
- Added Windows file version metadata for **1.0**.
- Added an optional background watcher that launches the tool when OBS starts.
- Excluded Windows screenshot and overlay processes (including `ScreenClippingHost.exe`) from game detection so taking a screenshot does not redirect Game Audio.
- One-click setup enables the OBS WebSocket server when needed, creates or reuses the `Game Audio` Application Audio Capture source, selects/creates a scene, and mutes Desktop Audio inputs.
- Added a known-issue note about OBS's Application Audio Capture (BETA) to all READMEs.
- Added an AI-assisted development disclosure to the README files.

### Known issues

- The executable is not code-signed. Windows SmartScreen may display an "Unknown publisher" warning.
- OBS's Application Audio Capture (BETA) has a known issue that may cause distorted, robotic, or popping game audio. Try reloading the source or using Desktop Audio temporarily if this happens.
- The interface is translated, but OBS itself has its own language setting; OBS's own source names and menus may appear in a different language.

### Release asset

- `OBSGameAudioAutoSwitcher_v1.0.zip`
- SHA-256: `FEBD737309687470135900012CEF4CA459082EB31EC2EAAC23D6E463CF97B84F`
