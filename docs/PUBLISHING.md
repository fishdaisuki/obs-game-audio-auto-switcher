# Publishing checklist and post drafts

Replace `<your-github-username>` with your GitHub username before posting.

## GitHub

1. Create a new **public** repository named `obs-game-audio-auto-switcher`.
2. From this folder, initialize Git and push (after setting your Git identity):

   ```powershell
   git init -b main
   git add .
   git commit -m "Release OBS Game Audio Auto Switcher v1.0"
   git tag -a v1.0 -m "OBS Game Audio Auto Switcher v1.0"
   git remote add origin https://github.com/<your-github-username>/obs-game-audio-auto-switcher.git
   git push -u origin main --tags
   ```

3. Create a GitHub Release from tag `v1.0`:
   - Title: `OBS Game Audio Auto Switcher 1.0`
   - Paste the `1.0` section of `CHANGELOG.md` as the release notes.
   - Upload `release-assets/OBSGameAudioAutoSwitcher_v1.0.zip` as the release asset.
   - Optionally attach `release-assets/SHA256SUMS.txt` for download verification.
   - Keep the SHA-256 in the release notes:
     `FEBD737309687470135900012CEF4CA459082EB31EC2EAAC23D6E463CF97B84F`
4. Do **not** commit the zip, `config.json`, logs, or `.venv`. The included `.gitignore` excludes them. `release-assets/` is intentionally local-only; upload its zip using the GitHub Release form.
5. Pin the repository and add topics such as `obs`, `obs-studio`, `audio`, `windows`, `python`.

## 巴哈姆特－繁體中文貼文草稿

**標題：** [工具分享] OBS Game Audio Auto Switcher 1.0 — 自動切換遊戲音訊來源

各位好，想分享一個自己開發的 Windows 小工具：**OBS Game Audio Auto Switcher**。

它可以自動偵測目前正在遊玩的遊戲，並更新 OBS「應用程式音訊擷取 (Application Audio Capture)」來源的視窗設定，讓你切換遊戲時不用再手動更改 OBS 的來源。它只會改那個音訊來源所擷取的程式，不會動你的麥克風或其他音源。

主要功能：
- 首次使用有「一鍵設定」：協助啟用 OBS WebSocket、建立／沿用 Game Audio 來源、選擇場景，並靜音 Desktop Audio。
- 自動偵測遊戲並切換來源；也可手動選擇來源、鎖定目前來源。
- 可設定 OBS 啟動時自動開啟工具。
- 介面支援 English、简体中文、繁體中文；預設英文，可在右上角地球圖示選單切換。

需求：Windows 10/11 64-bit、OBS Studio（我測試時使用 33.0.3）、OBS WebSocket 伺服器。免安裝，解壓縮後執行 `OBS Game Audio Auto Switcher.exe` 即可。

下載及詳細說明：https://github.com/fishdaisuki/obs-game-audio-auto-switcher/releases/latest

請留意：
- 這個工具沒有程式碼簽章，Windows 第一次執行時可能會顯示「未知的發行者」警告。
- OBS 的「應用程式音訊擷取 (BETA)」有已知問題，可能導致遊戲音訊出現失真、電音或爆音；遇到時可先重新載入來源或改用 Desktop Audio。
- 本工具不是 OBS 官方工具，與 OBS Project 沒有關係。
- 本工具使用 AI 編碼工具輔助開發；需求、測試及最終發佈由維護者負責。

歡迎試用及回報問題，謝謝！

## X (Twitter) — English post draft

OBS Game Audio Auto Switcher 1.0 is out.

A small Windows tool that follows your game and switches OBS's Application Audio Capture source automatically. One-click setup, optional launch with OBS, and English / 简体中文 / 繁體中文 UI.

Download: https://github.com/fishdaisuki/obs-game-audio-auto-switcher/releases/latest

Unsigned build; see README for known OBS (BETA) issues.
Built with AI assistance.

#OBSStudio #StreamingTools

## Optional reply/post with details

- Windows 10/11, tested with OBS Studio 33.0.3.
- Set up once, then switch games without manually editing the OBS source.
- Not affiliated with the OBS Project.
