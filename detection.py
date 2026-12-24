"""Game-window detection heuristics.

Pure Python logic (no Win32 imports) so it can be unit tested easily.
"""
from __future__ import annotations

from dataclasses import dataclass


@dataclass
class WinInfo:
    hwnd: int
    title: str
    cls: str
    exe: str
    exe_path: str
    pid: int
    fullscreen: bool
    rect: tuple = (0, 0, 0, 0)

    @property
    def exe_lower(self) -> str:
        return self.exe.lower()


# Process names we never treat as "the game".
DEFAULT_EXCLUDED_EXES = frozenset({
    # Windows shell / system
    "explorer.exe", "applicationframehost.exe", "shellexperiencehost.exe",
    "startmenuexperiencehost.exe", "peopleexperiencehost.exe", "searchapp.exe",
    "searchui.exe", "searchhost.exe", "textinputhost.exe", "systemsettings.exe",
    "lockapp.exe", "taskmgr.exe", "windowsterminal.exe", "conhost.exe",
    "cmd.exe", "powershell.exe", "pwsh.exe", "python.exe", "pythonw.exe",
    # Windows screenshot tools and full-screen overlays.  Win+Shift+S creates a
    # full-screen "ScreenClippingHost.exe" window which would otherwise look
    # like a game and make the switcher repoint Game Audio to it.
    "screenclippinghost.exe", "snippingtool.exe", "screensketch.exe",
    "gamebar.exe", "gamebarft.exe", "gamebarftserver.exe",
    "gamebarpresencewriter.exe", "gamebarelevated.exe",
    "xboxgameoverlay.exe", "xboxgamebar.exe", "xboxgamebarwidgets.exe",
    "microsoft.notes.exe", "notepad.exe", "wordpad.exe", "write.exe",
    "winword.exe", "excel.exe", "powerpnt.exe", "acrobat.exe", "acrord32.exe",
    "mstsc.exe", "control.exe", "mmc.exe", "regedit.exe", "computerdefaults.exe",
    # Browsers (fullscreen YouTube must never be mistaken for a game)
    "chrome.exe", "msedge.exe", "brave.exe", "firefox.exe", "opera.exe",
    "vivaldi.exe", "msedgewebview2.exe", "iexplore.exe", "tor.exe",
    # Streaming / voice / chat
    "obs64.exe", "obs32.exe", "obs-game-audio-switcher.exe",
    "obs game audio auto switcher.exe", "obsgameaudioautoswitcher.exe",
    "discord.exe", "discordcanary.exe", "discordptb.exe", "slack.exe",
    "teams.exe", "ms-teams.exe", "skype.exe", "telegram.exe", "whatsapp.exe",
    "zoom.exe", "wemeetapp.exe", "feishu.exe", "lark.exe",
    # Music / video players
    "spotify.exe", "music.ui.exe", "itunes.exe", "vlc.exe", "mpv.exe",
    "mpc-hc64.exe", "mpc-be64.exe", "mpc-hc.exe", "mpc-be.exe",
    "potplayermini64.exe", "potplayermini.exe", "mediaplayer.exe",
    "wmplayer.exe", "foobar2000.exe", "audacity.exe",
    # Launchers
    "steam.exe", "steamwebhelper.exe", "steamservice.exe",
    "epicgameslauncher.exe", "epicwebhelper.exe",
    "riotclient.exe", "riotclientservices.exe",
    "battle.net.exe", "battle.net launcher.exe", "agent.exe",
    "galaxyclient.exe", "galaxyclient helper.exe",
    "ubisoftconnect.exe", "upc.exe", "ubisoftgamelauncher.exe",
    "origin.exe", "eadesktop.exe", "eaapp.exe", "ealauncher.exe",
    "xboxapp.exe", "gamingapp_console.exe",
    # Editor / creative
    "code.exe", "cursor.exe", "photoshop.exe", "blender.exe",
    # Hardware / utility software that likes fullscreen overlays
    "nzxt cam.exe", "wallpaper32.exe", "wallpaper64.exe", "lghub.exe",
    "logioptionsplus.exe", "icue.exe", "armourycrate.exe",
    "asusarmourycrate.exe", "msiafterburner.exe", "rtss.exe", "rtss64.exe",
    "steelseriesgg.exe", "steelseries gg.exe", "synapse.exe",
    "razer synapse.exe", "razercentral.exe", "nvidia app.exe",
    "nvidia overlay.exe", "geforceexperience.exe", "amdsoftware.exe",
})

DEFAULT_GAME_PATH_HINTS = (
    "\\steamapps\\common\\",
    "\\steamapps\\workshop\\",
    "\\epic games\\",
    "\\gog games\\",
    "\\gog galaxy\\games\\",
    "\\riot games\\",
    "\\battle.net\\",
    "\\xboxgames\\",
    "\\ubisoft game launcher\\games\\",
    "\\ea games\\",
    "\\origin games\\",
    "\\program files (x86)\\steam\\steamapps\\",
)


def is_excluded(info: WinInfo | None, extra_excluded_exes=()) -> bool:
    if info is None or not info.exe:
        return True
    exe = info.exe_lower
    if exe in DEFAULT_EXCLUDED_EXES:
        return True
    return exe in {e.lower() for e in extra_excluded_exes if e}


def is_game_window(
    info: WinInfo | None,
    extra_game_exes=(),
    extra_excluded_exes=(),
    path_hints=DEFAULT_GAME_PATH_HINTS,
) -> bool:
    """Return True if *info* looks like a game window.

    Rules, in order:
      * never excluded processes
      * explicit extra_game_exes match wins
      * a fullscreen window counts
      * an executable living under a common game directory counts
    """
    if info is None or not info.exe:
        return False
    if is_excluded(info, extra_excluded_exes):
        return False

    exe = info.exe_lower
    if exe in {e.lower() for e in extra_game_exes if e}:
        return True

    if info.fullscreen:
        return True

    path = (info.exe_path or "").lower()
    for hint in path_hints:
        if hint.lower() in path:
            return True
    return False
