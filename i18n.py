# -*- coding: utf-8 -*-
"""Small, dependency-free translation layer for the desktop app.

Traditional Chinese source strings are the translation keys.  The default
language is Traditional Chinese; English and Simplified Chinese are provided by
the dictionaries below.  ``tr()`` also accepts named format arguments so UI
messages can be translated as a whole rather than by concatenating fragments.
"""
from __future__ import annotations

LANGUAGE_NAMES = {
    "zh-TW": "繁體中文",
    "zh-CN": "简体中文",
    "en": "English",
}
LANGUAGE_ORDER = ("zh-TW", "zh-CN", "en")
DEFAULT_LANGUAGE = "en"
_current_language = DEFAULT_LANGUAGE


def normalize_language(value) -> str:
    value = str(value or "").strip()
    return value if value in LANGUAGE_NAMES else DEFAULT_LANGUAGE


def set_language(value) -> str:
    global _current_language
    _current_language = normalize_language(value)
    return _current_language


def get_language() -> str:
    return _current_language


# The source text in the left column is the key.  Keep placeholders identical
# across all three languages.
TRANSLATIONS = {
    "zh-CN": {
        # Header / labels / tips
        "● 正在連線…": "● 正在连接…",
        "等待 OBS 啟動…": "等待 OBS 启动…",
        "（未設定）": "（未设置）",
        "無": "无",
        "（未偵測到可切換的程式）": "（未检测到可切换的程序）",
        "一鍵設定": "一键设置",
        "目前擷取": "当前采集",
        "前景": "前台",
        "偵測到遊戲": "检测到游戏",
        "切換來源": "切换来源",
        "立即切換": "立即切换",
        "自動切換": "自动切换",
        "偵測到遊戲時自動切換": "检测到游戏时自动切换",
        "鎖定目前擷取": "锁定当前采集",
        "暫停自動切換": "暂停自动切换",
        "OBS 啟動時": "OBS 启动时",
        "提示": "提示",
        "第一次使用請按右上角「一鍵設定」": "第一次使用请按右上角「一键设置」",
        "自動啟用 WebSocket、建立 Game Audio 來源，並靜音所有 Desktop Audio。": "自动启用 WebSocket、创建 Game Audio 来源，并静音所有 Desktop Audio。",
        "語言": "语言",
        "語言已切換為 {language}。": "语言已切换为{language}。",
        "不要自動開啟": "不要自动开启",
        "自動開啟此工具": "自动开启此工具",
        # Autostart / lock messages
        "自動啟動安裝失敗（權限不足）；請改用檔案總管直接開啟本工具再設定一次。": "自动启动设置失败（权限不足）；请改用文件资源管理器直接打开本工具再设置一次。",
        "設定自動啟動失敗（系統拒絕寫入）。請關閉工具，改用檔案總管直接雙擊 exe 再試一次。": "设置自动启动失败（系统拒绝写入）。请关闭工具，改用文件资源管理器直接双击 exe 再试一次。",
        "已設定：開啟 OBS 時自動啟動此工具（背景監視中）。": "已设置：打开 OBS 时自动启动此工具（后台监视中）。",
        "已停用自動啟動（但未能移除啟動項目：{error}）": "已停用自动启动（但未能移除启动项：{error}）",
        "已停用：開啟 OBS 時自動啟動。": "已停用：打开 OBS 时自动启动。",
        "已鎖定目前擷取：自動切換暫停；手動用「切換來源」揀選後按「立即切換」仍然可以。": "已锁定当前采集：自动切换暂停；仍可在「切换来源」中选择来源，然后按「立即切换」。",
        "已解除鎖定，自動切換恢復運作。": "已解除锁定，自动切换恢复运行。",
        "所選的就是目前擷取：{exe}": "所选的就是当前采集：{exe}",
        "已選擇 {exe} — {title}；按「立即切換」套用。": "已选择 {exe} — {title}；按「立即切换」应用。",
        # Dialogs
        "請選擇 OBS 的 obs64.exe": "请选择 OBS 的 obs64.exe",
        "執行檔": "可执行文件",
        "所有檔案": "所有文件",
        "無法啟動 OBS：{error}": "无法启动 OBS：{error}",
        "OBS 正在執行，但無法連線到 WebSocket 伺服器。請確認 OBS 已完全啟動，且「WebSocket 伺服器設定」已啟用、密碼正確。": "OBS 正在运行，但无法连接到 WebSocket 服务器。请确认 OBS 已完全启动，且「WebSocket 服务器设置」已启用、密码正确。",
        "需要重新啟動 OBS": "需要重新启动 OBS",
        "需要重新啟動 OBS 才能啟用 WebSocket 伺服器。\n若正在錄影或直播，請先停止。\n\n要立即關閉並重新開啟 OBS 嗎？": "需要重新启动 OBS 才能启用 WebSocket 服务器。\n若正在录像或直播，请先停止。\n\n要立即关闭并重新打开 OBS 吗？",
        "已取消一鍵設定。": "已取消一键设置。",
        "找不到 OBS 程式（obs64.exe）；請確認已安裝 OBS。": "找不到 OBS 程序（obs64.exe）；请确认已安装 OBS。",
        "無法要求 OBS 關閉。請手動關閉 OBS 後再按一次「一鍵設定」。": "无法要求 OBS 关闭。请手动关闭 OBS 后再按一次「一键设置」。",
        "OBS 尚未關閉。請手動關閉 OBS（若出現確認視窗，請按「是」），然後再按一次「一鍵設定」。": "OBS 尚未关闭。请手动关闭 OBS（若出现确认窗口，请按「是」），然后再按一次「一键设置」。",
        "等候 OBS WebSocket 連線逾時。請確認 OBS 已完成啟動，然後再按一次「一鍵設定」。": "等待 OBS WebSocket 连接超时。请确认 OBS 已完成启动，然后再按一次「一键设置」。",
        "選擇場景": "选择场景",
        "偵測到多個場景，請選擇要用於遊戲音訊的場景：\n（建議選擇你直播時使用的場景）": "检测到多个场景，请选择要用于游戏音频的场景：\n（建议选择你直播时使用的场景）",
        "取消": "取消",
        "確定": "确定",
        # Setup progress and results
        "一鍵設定：正在連線到 OBS…": "一键设置：正在连接到 OBS…",
        "一鍵設定：正在檢查場景…": "一键设置：正在检查场景…",
        "一鍵設定：正在設定 Game Audio 來源…": "一键设置：正在设置 Game Audio 来源…",
        "一鍵設定：正在靜音 Desktop Audio…": "一键设置：正在静音 Desktop Audio…",
        "一鍵設定：正在關閉 OBS…": "一键设置：正在关闭 OBS…",
        "一鍵設定：正在等候 OBS 啟動…": "一键设置：正在等待 OBS 启动…",
        "一鍵設定：正在啟動 OBS…": "一键设置：正在启动 OBS…",
        "一鍵設定完成。": "一键设置完成。",
        "一鍵設定失敗：{error}": "一键设置失败：{error}",
        "發生未預期的錯誤：{error}": "发生未预期的错误：{error}",
        "一鍵設定完成（請留意）": "一键设置完成（请注意）",
        "一鍵設定完成": "一键设置完成",
        "一鍵設定失敗": "一键设置失败",
        "一鍵設定完成！": "一键设置完成！",
        "場景：{scene}": "场景：{scene}",
        "場景：{scene}（已自動建立）": "场景：{scene}（已自动创建）",
        "遊戲音訊來源：{name}（已新建）": "游戏音频来源：{name}（已新建）",
        "遊戲音訊來源：{name}（已沿用）": "游戏音频来源：{name}（已沿用）",
        "新場景已設為目前的節目場景。": "新场景已设为当前的节目场景。",
        "已靜音：{names}": "已静音：{names}",
        "沒有偵測到已啟用的 Desktop Audio，無需靜音。": "没有检测到已启用的 Desktop Audio，无需静音。",
        "提醒：OBS 中原本已有名為「Game Audio」的來源，但類型不是應用程式音訊擷取。": "提醒：OBS 中原本已有名为「Game Audio」的来源，但类型不是应用程序音频采集。",
        "因此已改用新的應用程式音訊擷取來源「{name}」。": "因此已改用新的应用程序音频采集来源「{name}」。",
        "提醒：偵測到其他應用程式音訊擷取來源：{names}": "提醒：检测到其他应用程序音频采集来源：{names}",
        "它們可能仍在擷取聲音，而與「{name}」重複或衝突。": "它们可能仍在采集声音，而与「{name}」重复或冲突。",
        "建議將上述來源靜音（或停用）。": "建议将上述来源静音（或停用）。",
        "目前沒有偵測到遊戲視窗；開始遊戲後，工具會自動設定擷取視窗。": "目前没有检测到游戏窗口；开始游戏后，工具会自动设置采集窗口。",
        "之後開啟遊戲即可。詳細說明請參閱 {file}。": "之后打开游戏即可。详细说明请参阅 {file}。",
        # Picker and connection status
        "（目前擷取）[{exe}] {title}": "（当前采集）[{exe}] {title}",
        "（請選擇要切換的程式）": "（请选择要切换的程序）",
        "OBS 中找不到名為「{wanted}」的應用程式音訊擷取來源": "OBS 中找不到名为「{wanted}」的应用程序音频采集来源",
        "OBS 中沒有「應用程式音訊擷取」來源；請先在 OBS 加入一個（或設定 config.json 的 source_name）": "OBS 中没有「应用程序音频采集」来源；请先在 OBS 添加一个（或设置 config.json 的 source_name）",
        "OBS 未連線，無法切換": "OBS 未连接，无法切换",
        "目前已經是 {exe}，不需切換": "当前已经是 {exe}，无需切换",
        "自動切換 → {exe} — {title}": "自动切换 → {exe} — {title}",
        "已切換 → {exe} — {title}": "已切换 → {exe} — {title}",
        "請先在「切換來源」清單揀一個來源。": "请先在「切换来源」列表中选择一个来源。",
        "● OBS 已連線": "● OBS 已连接",
        "● OBS 未連線": "● OBS 未连接",
        "來源：{source}": "来源：{source}",
        "　[已鎖定]": "　[已锁定]",
        " ・ 全螢幕": " ・ 全屏",
        "場景 1": "场景 1",
        # OBS WebSocket errors
        "OBS 沒有回應（逾時）": "OBS 没有响应（超时）",
        "WebSocket 連線中斷：{error}": "WebSocket 连接中断：{error}",
        "WebSocket 連線已關閉": "WebSocket 连接已关闭",
        "OBS 回應無法解析：{error}": "无法解析 OBS 响应：{error}",
        "無法連線到 OBS：OBS 未開啟，或未啟用 WebSocket 伺服器（OBS → 工具 → WebSocket 伺服器設定）": "无法连接到 OBS：OBS 未开启，或未启用 WebSocket 服务器（OBS → 工具 → WebSocket 服务器设置）",
        "無法連線到 OBS：{error}": "无法连接到 OBS：{error}",
        "OBS WebSocket 問候訊息格式錯誤": "OBS WebSocket 问候消息格式错误",
        "OBS WebSocket 要求密碼，但工具讀不到密碼；請確認 OBS 設定檔或關閉驗證": "OBS WebSocket 要求密码，但工具读取不到密码；请确认 OBS 配置文件或关闭验证",
        "OBS 拒絕了 WebSocket 識別（密碼可能錯誤）": "OBS 拒绝了 WebSocket 身份验证（密码可能错误）",
        "OBS WebSocket 握手失敗：{error}": "OBS WebSocket 握手失败：{error}",
        "尚未連線到 OBS": "尚未连接到 OBS",
        "傳送失敗：{error}": "发送失败：{error}",
        "OBS 請求 {request_type} 失敗（{code}）：{comment}": "OBS 请求 {request_type} 失败（{code}）：{comment}",
        "config.json 讀取失敗，使用預設值：{error}": "config.json 读取失败，使用默认值：{error}",
        "config.json 寫入失敗：{error}": "config.json 写入失败：{error}",
        "OBS WebSocket 設定檔讀取失敗：{error}": "OBS WebSocket 配置文件读取失败：{error}",
        "無法寫入 OBS WebSocket 設定：{error}": "无法写入 OBS WebSocket 设置：{error}",
        "OBS WebSocket 已啟用（設定檔：{path}）": "OBS WebSocket 已启用（配置文件：{path}）",
    },
    "en": {
        # Header / labels / tips
        "● 正在連線…": "● Connecting…",
        "等待 OBS 啟動…": "Waiting for OBS to start…",
        "（未設定）": "(Not set)",
        "無": "None",
        "（未偵測到可切換的程式）": "(No switchable program detected)",
        "一鍵設定": "One-click setup",
        "目前擷取": "Current capture",
        "前景": "Foreground",
        "偵測到遊戲": "Detected game",
        "切換來源": "Switch source",
        "立即切換": "Switch now",
        "自動切換": "Auto switch",
        "偵測到遊戲時自動切換": "Switch automatically when a game is detected",
        "鎖定目前擷取": "Lock current capture",
        "暫停自動切換": "Pause auto switching",
        "OBS 啟動時": "When OBS starts",
        "提示": "Tip",
        "第一次使用請按右上角「一鍵設定」": "First time? Click “One-click setup” at the top right.",
        "自動啟用 WebSocket、建立 Game Audio 來源，並靜音所有 Desktop Audio。": "Automatically enables WebSocket, creates the Game Audio source, and mutes all Desktop Audio.",
        "語言": "Language",
        "語言已切換為 {language}。": "Language changed to {language}.",
        "不要自動開啟": "Don’t auto-launch",
        "自動開啟此工具": "Auto-launch this tool",
        # Autostart / lock messages
        "自動啟動安裝失敗（權限不足）；請改用檔案總管直接開啟本工具再設定一次。": "Auto-start setup failed (permission denied). Open this tool directly from File Explorer and try again.",
        "設定自動啟動失敗（系統拒絕寫入）。請關閉工具，改用檔案總管直接雙擊 exe 再試一次。": "Could not enable auto-start (the system denied the write). Close the tool, then double-click the exe in File Explorer and try again.",
        "已設定：開啟 OBS 時自動啟動此工具（背景監視中）。": "Enabled: launch this tool automatically when OBS starts (watching in the background).",
        "已停用自動啟動（但未能移除啟動項目：{error}）": "Auto-start disabled, but the startup entry could not be removed: {error}",
        "已停用：開啟 OBS 時自動啟動。": "Disabled: automatic launch when OBS starts.",
        "已鎖定目前擷取：自動切換暫停；手動用「切換來源」揀選後按「立即切換」仍然可以。": "Current capture locked: auto switching is paused. You can still choose a source under “Switch source” and press “Switch now”.",
        "已解除鎖定，自動切換恢復運作。": "Unlocked: auto switching is active again.",
        "所選的就是目前擷取：{exe}": "The selected program is already the current capture: {exe}",
        "已選擇 {exe} — {title}；按「立即切換」套用。": "Selected {exe} — {title}. Press “Switch now” to apply.",
        # Dialogs
        "請選擇 OBS 的 obs64.exe": "Select OBS’s obs64.exe",
        "執行檔": "Executable",
        "所有檔案": "All files",
        "無法啟動 OBS：{error}": "Could not start OBS: {error}",
        "OBS 正在執行，但無法連線到 WebSocket 伺服器。請確認 OBS 已完全啟動，且「WebSocket 伺服器設定」已啟用、密碼正確。": "OBS is running, but the WebSocket server could not be reached. Make sure OBS has fully started and that WebSocket Server Settings are enabled with the correct password.",
        "需要重新啟動 OBS": "Restart OBS required",
        "需要重新啟動 OBS 才能啟用 WebSocket 伺服器。\n若正在錄影或直播，請先停止。\n\n要立即關閉並重新開啟 OBS 嗎？": "OBS must be restarted to enable the WebSocket server.\nIf you are recording or streaming, stop first.\n\nClose and reopen OBS now?",
        "已取消一鍵設定。": "One-click setup cancelled.",
        "找不到 OBS 程式（obs64.exe）；請確認已安裝 OBS。": "OBS (obs64.exe) was not found. Make sure OBS Studio is installed.",
        "無法要求 OBS 關閉。請手動關閉 OBS 後再按一次「一鍵設定」。": "Could not ask OBS to close. Close OBS manually, then click “One-click setup” again.",
        "OBS 尚未關閉。請手動關閉 OBS（若出現確認視窗，請按「是」），然後再按一次「一鍵設定」。": "OBS has not closed yet. Close OBS manually (click “Yes” if a confirmation appears), then click “One-click setup” again.",
        "等候 OBS WebSocket 連線逾時。請確認 OBS 已完成啟動，然後再按一次「一鍵設定」。": "Timed out waiting for OBS WebSocket. Make sure OBS has finished starting, then click “One-click setup” again.",
        "選擇場景": "Choose a scene",
        "偵測到多個場景，請選擇要用於遊戲音訊的場景：\n（建議選擇你直播時使用的場景）": "Multiple scenes were found. Choose the scene to use for game audio:\n(Use the scene you normally stream with.)",
        "取消": "Cancel",
        "確定": "OK",
        # Setup progress and results
        "一鍵設定：正在連線到 OBS…": "One-click setup: connecting to OBS…",
        "一鍵設定：正在檢查場景…": "One-click setup: checking scenes…",
        "一鍵設定：正在設定 Game Audio 來源…": "One-click setup: configuring the Game Audio source…",
        "一鍵設定：正在靜音 Desktop Audio…": "One-click setup: muting Desktop Audio…",
        "一鍵設定：正在關閉 OBS…": "One-click setup: closing OBS…",
        "一鍵設定：正在等候 OBS 啟動…": "One-click setup: waiting for OBS to start…",
        "一鍵設定：正在啟動 OBS…": "One-click setup: starting OBS…",
        "一鍵設定完成。": "One-click setup complete.",
        "一鍵設定失敗：{error}": "One-click setup failed: {error}",
        "發生未預期的錯誤：{error}": "An unexpected error occurred: {error}",
        "一鍵設定完成（請留意）": "One-click setup complete (please check)",
        "一鍵設定完成": "One-click setup complete",
        "一鍵設定失敗": "One-click setup failed",
        "一鍵設定完成！": "One-click setup complete!",
        "場景：{scene}": "Scene: {scene}",
        "場景：{scene}（已自動建立）": "Scene: {scene} (created automatically)",
        "遊戲音訊來源：{name}（已新建）": "Game audio source: {name} (created)",
        "遊戲音訊來源：{name}（已沿用）": "Game audio source: {name} (reused)",
        "新場景已設為目前的節目場景。": "The new scene is now the current program scene.",
        "已靜音：{names}": "Muted: {names}",
        "沒有偵測到已啟用的 Desktop Audio，無需靜音。": "No active Desktop Audio inputs were found, so nothing needed to be muted.",
        "提醒：OBS 中原本已有名為「Game Audio」的來源，但類型不是應用程式音訊擷取。": "Notice: OBS already had a source named “Game Audio”, but it is not an Application Audio Capture source.",
        "因此已改用新的應用程式音訊擷取來源「{name}」。": "A new Application Audio Capture source named “{name}” was created instead.",
        "提醒：偵測到其他應用程式音訊擷取來源：{names}": "Notice: other Application Audio Capture sources were found: {names}",
        "它們可能仍在擷取聲音，而與「{name}」重複或衝突。": "They may still be capturing audio and could duplicate or conflict with “{name}”.",
        "建議將上述來源靜音（或停用）。": "It is recommended to mute (or disable) those sources.",
        "目前沒有偵測到遊戲視窗；開始遊戲後，工具會自動設定擷取視窗。": "No game window is detected yet. The tool will set the capture window automatically once you start a game.",
        "之後開啟遊戲即可。詳細說明請參閱 {file}。": "Then just start your game. See {file} for details.",
        # Picker and connection status
        "（目前擷取）[{exe}] {title}": "(Current capture) [{exe}] {title}",
        "（請選擇要切換的程式）": "(Choose a program to switch to)",
        "OBS 中找不到名為「{wanted}」的應用程式音訊擷取來源": "Could not find an Application Audio Capture source named “{wanted}” in OBS",
        "OBS 中沒有「應用程式音訊擷取」來源；請先在 OBS 加入一個（或設定 config.json 的 source_name）": "OBS has no Application Audio Capture source. Add one in OBS first (or set config.json’s source_name).",
        "OBS 未連線，無法切換": "OBS is not connected; cannot switch",
        "目前已經是 {exe}，不需切換": "Already capturing {exe}; no switch needed",
        "自動切換 → {exe} — {title}": "Auto switched → {exe} — {title}",
        "已切換 → {exe} — {title}": "Switched → {exe} — {title}",
        "請先在「切換來源」清單揀一個來源。": "Choose a source from the “Switch source” list first.",
        "● OBS 已連線": "● OBS connected",
        "● OBS 未連線": "● OBS not connected",
        "來源：{source}": "Source: {source}",
        "　[已鎖定]": " [Locked]",
        " ・ 全螢幕": " ・ Fullscreen",
        "場景 1": "Scene 1",
        # OBS WebSocket errors
        "OBS 沒有回應（逾時）": "OBS did not respond (timed out)",
        "WebSocket 連線中斷：{error}": "WebSocket connection lost: {error}",
        "WebSocket 連線已關閉": "WebSocket connection closed",
        "OBS 回應無法解析：{error}": "Could not parse the OBS response: {error}",
        "無法連線到 OBS：OBS 未開啟，或未啟用 WebSocket 伺服器（OBS → 工具 → WebSocket 伺服器設定）": "Could not connect to OBS: OBS is not running, or its WebSocket server is disabled (OBS → Tools → WebSocket Server Settings).",
        "無法連線到 OBS：{error}": "Could not connect to OBS: {error}",
        "OBS WebSocket 問候訊息格式錯誤": "Invalid OBS WebSocket hello message",
        "OBS WebSocket 要求密碼，但工具讀不到密碼；請確認 OBS 設定檔或關閉驗證": "OBS WebSocket requires a password, but the tool could not read it. Check the OBS config file or disable authentication.",
        "OBS 拒絕了 WebSocket 識別（密碼可能錯誤）": "OBS rejected the WebSocket identification (the password may be incorrect)",
        "OBS WebSocket 握手失敗：{error}": "OBS WebSocket handshake failed: {error}",
        "尚未連線到 OBS": "Not connected to OBS",
        "傳送失敗：{error}": "Send failed: {error}",
        "OBS 請求 {request_type} 失敗（{code}）：{comment}": "OBS request {request_type} failed ({code}): {comment}",
        "config.json 讀取失敗，使用預設值：{error}": "Failed to read config.json; using defaults: {error}",
        "config.json 寫入失敗：{error}": "Failed to write config.json: {error}",
        "OBS WebSocket 設定檔讀取失敗：{error}": "Failed to read OBS WebSocket settings: {error}",
        "無法寫入 OBS WebSocket 設定：{error}": "Could not write OBS WebSocket settings: {error}",
        "OBS WebSocket 已啟用（設定檔：{path}）": "OBS WebSocket enabled (config: {path})",
    },
}


def tr(template: str, **kwargs) -> str:
    """Return *template* translated into the current language.

    Named keywords are substituted with str.format().  Any missing translation
    falls back to the Traditional Chinese source string.
    """
    if _current_language == "zh-TW":
        text = template
    else:
        text = TRANSLATIONS.get(_current_language, {}).get(template, template)
    if kwargs:
        return text.format(**kwargs)
    return text
