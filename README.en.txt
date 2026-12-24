OBS Game Audio Auto Switcher 1.0
================================

A small Windows utility that helps separate game audio so your stream only includes the game, not Discord, a browser, or other computer sounds. It watches the game you are playing and updates the window setting of OBS's Application Audio Capture source to that game. Configure it once and you will not need to edit OBS manually when you change games.

This matches the "disable Desktop Audio and capture only the game + microphone" approach: the tool only changes which program the application audio source captures. It does not modify your microphone or other audio sources.

Interface language: the app opens in English by default. Use the menu next to the globe icon at the top right of the window to switch between 繁體中文, 简体中文, and English. The choice is saved automatically in config.json under the language field (zh-TW, zh-CN, or en).


First-time setup (One-click setup)
----------------------------------

1. Double-click "OBS Game Audio Auto Switcher.exe", then click "One-click setup" in the tool.

2. Follow the on-screen prompts:
   - If OBS's WebSocket server is not enabled, the tool may ask you to close and reopen OBS. Stop streaming or recording first.
   - If OBS has more than one scene, the tool asks which one to use. Choose the scene you normally stream with.

3. When you see "One-click setup complete", start your game.

One-click setup automatically:
- Enables OBS's WebSocket server (skipped if already enabled; does not restart OBS).
- Creates or reuses the "Game Audio" Application Audio Capture source, sets its window, and adds it to the chosen scene.
- Mutes all Desktop Audio inputs (including Desktop Audio 2/3).
- If there is already a source named "Game Audio" of a different type (such as Game Capture or Text), it uses Game Audio_1, Game Audio_2, ... instead and shows a notice.
- If other Application Audio Capture sources are found, it reminds you to mute them so audio is not captured twice.
- If OBS has no scenes, it creates and uses "Scene 1". If there is one scene, it uses it. If there are several, it asks you.


Manual setup (without One-click setup)
--------------------------------------

If you prefer to configure OBS yourself, or One-click setup is unavailable:

1. Open OBS, go to Tools → WebSocket Server Settings, and enable "Enable WebSocket server".
   (You can leave authentication/password at the default. The tool reads OBS's password automatically, so you do not need to enter it.)

2. In OBS's Sources panel, click + and choose "Application Audio Capture (BETA)".
   1) Name it "Game Audio" (recommended for easy identification), then click OK.
   2) If there are multiple Application Audio Capture sources in OBS, set config.json's source_name to the one you want to use. With only one, the tool finds it automatically.

3. Make sure OBS Settings → Audio → Global Audio Devices → Desktop Audio is Disabled (or mute all Desktop Audio inputs).

4. Open the tool and then start your game.


Important notes
----------------------------

1. If the "When OBS starts: Auto-launch this tool" setting does not take effect, open the tool with "Run as administrator" and apply the setting again.

2. If "When OBS starts: Auto-launch this tool" is enabled, Windows may show an "Unknown publisher" warning at each sign-in while the watcher starts in the background. To stop seeing that warning, choose "Don't auto-launch" instead.

3. After using this tool, unless you configure additional audio sources, OBS captures only game audio. We recommend adding two more Application Audio Capture sources for your browser and for Discord. Unmute them when needed and keep them muted otherwise.
   1) In OBS's Sources panel, click + and choose "Application Audio Capture (BETA)".
   2) For Window, choose Discord or your browser.
   3) Change Window Match Priority to "Match title, otherwise find window of same executable".

4. Please be aware: OBS's "Application Audio Capture (BETA)" has a known issue that may cause distorted, robotic, or popping game audio. If this happens, try reloading the source or using Desktop Audio temporarily.

Development disclosure
----------------------
This project was developed with the help of AI coding tools. The maintainer set the requirements, tested the application, and is responsible for this release.

繁體中文說明：README.zh-TC.txt
简体中文说明：README.zh-SC.txt
