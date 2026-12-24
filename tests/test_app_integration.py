"""GUI/app wiring tests: fake foreground game / window list -> Tk app -> mock OBS.

Runs the real App class with the real ObsClient against the mock server from
test_core.py. The Tk window is withdrawn for direct method-level tests.
"""
from __future__ import annotations

import gc
import json
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from test_core import PASSWORD, MockObsServer  # noqa: E402

import app as appmod  # noqa: E402
import i18n  # noqa: E402
from detection import WinInfo  # noqa: E402
from obs_ws import encode_window_string  # noqa: E402


def make_game(exe: str, title: str, fullscreen: bool = True) -> WinInfo:
    return WinInfo(
        hwnd=abs(hash((exe, title))) % 100000,
        title=title,
        cls="TestClass",
        exe=exe,
        exe_path=rf"D:\SteamLibrary\steamapps\common\{title}\{exe}",
        pid=4242,
        fullscreen=fullscreen,
    )


class AppIntegrationTests(unittest.TestCase):
    def _make_app(self, server: MockObsServer, foreground: WinInfo, windows):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        # Tk roots must be collected on the main thread; run GC after every app test.
        self.addCleanup(gc.collect)

        old_config = appmod.CONFIG_PATH
        old_fg = appmod.win_info.get_foreground_info
        old_iter = appmod.win_info.iter_windows
        self.addCleanup(setattr, appmod, "CONFIG_PATH", old_config)
        self.addCleanup(setattr, appmod.win_info, "get_foreground_info", old_fg)
        self.addCleanup(setattr, appmod.win_info, "iter_windows", old_iter)

        appmod.CONFIG_PATH = Path(tmp.name) / "config.json"
        cfg = appmod.default_config()
        cfg["language"] = "zh-TW"  # Most UI text assertions use Traditional Chinese.
        cfg["obs_password"] = PASSWORD
        cfg["obs_port"] = server.port
        cfg["source_name"] = "Game Audio"
        cfg["poll_seconds"] = 0.5
        appmod.CONFIG_PATH.write_text(json.dumps(cfg), encoding="utf-8")
        appmod.win_info.get_foreground_info = lambda: foreground
        appmod.win_info.iter_windows = lambda: list(windows)

        app = appmod.App()
        app.root.withdraw()

        def _close():
            if app.client is not None:
                app.client.close()
            try:
                app.root.destroy()
            except Exception:
                pass

        self.addCleanup(_close)
        return app

    def test_auto_switch_sets_input_window(self):
        server = MockObsServer()
        server.start()
        fake_game = make_game("testgame.exe", "Test Game")
        server.input_settings["Game Audio"]["window"] = ""

        app = self._make_app(server, fake_game, [fake_game])
        app._connect()
        app._tick()

        self.assertTrue(app.connected, app.last_error)
        self.assertTrue(app.last_message.startswith("自動切換"), app.last_message)
        self.assertEqual(
            server.input_settings["Game Audio"]["window"],
            encode_window_string("Test Game", "TestClass", "testgame.exe"),
        )
        self.assertEqual(server.input_settings["Game Audio"]["priority"], 2)
        self.assertEqual(
            app.current_window, encode_window_string("Test Game", "TestClass", "testgame.exe")
        )

    def test_combo_lists_all_games_and_switches_to_picked_one(self):
        server = MockObsServer()
        server.start()
        game_a = make_game("gamea.exe", "Game A")
        game_b = make_game("gameb.exe", "Game B")
        browser = WinInfo(
            hwnd=1,
            title="YouTube - Brave",
            cls="Chrome_WidgetWin_1",
            exe="brave.exe",
            exe_path=r"C:\Program Files\BraveSoftware\Brave-Browser\Application\brave.exe",
            pid=99,
            fullscreen=True,
        )
        server.input_settings["Game Audio"]["window"] = ""

        app = self._make_app(server, game_a, [game_a, game_b, browser])
        app._connect()
        app._tick()  # auto-switch to foreground Game A
        self.assertEqual(
            server.input_settings["Game Audio"]["window"],
            encode_window_string("Game A", "TestClass", "gamea.exe"),
        )

        app._refresh_sources(time.time())
        exes = sorted(info.exe for info in app.combo_map.values())
        self.assertEqual(exes, ["gamea.exe", "gameb.exe"])

        label_b = next(
            label for label, info in app.combo_map.items() if info.exe == "gameb.exe"
        )
        app.source_pick_var.set(label_b)
        app._on_combo_selected()
        # Picking alone must NOT switch OBS yet.
        self.assertEqual(
            server.input_settings["Game Audio"]["window"],
            encode_window_string("Game A", "TestClass", "gamea.exe"),
        )
        self.assertIn("立即切換", app.last_message)

        # Only "立即切換" applies the picked source.
        app._manual_switch()
        self.assertEqual(
            server.input_settings["Game Audio"]["window"],
            encode_window_string("Game B", "TestClass", "gameb.exe"),
        )
        self.assertEqual(app.current_window, encode_window_string("Game B", "TestClass", "gameb.exe"))
        self.assertEqual(app.source_pick_var.get(), label_b)

    def test_lock_stops_auto_but_manual_pick_and_switch_works(self):
        server = MockObsServer()
        server.start()
        game_a = make_game("gamea.exe", "Game A")
        game_b = make_game("gameb.exe", "Game B")
        server.input_settings["Game Audio"]["window"] = ""

        app = self._make_app(server, game_a, [game_a, game_b])
        app._connect()
        app.lock_var.set(True)
        app._on_lock_toggle()
        app._tick()
        self.assertEqual(server.input_settings["Game Audio"]["window"], "")
        self.assertIn("[已鎖定]", app.status_var.get())

        # Picking a source and pressing 立即切換 still works while locked
        # (lock only pauses the automatic switching).
        label_b = next(
            label for label, info in app.combo_map.items() if info.exe == "gameb.exe"
        )
        app.source_pick_var.set(label_b)
        app._on_combo_selected()
        self.assertEqual(server.input_settings["Game Audio"]["window"], "")
        app._manual_switch()
        self.assertEqual(
            server.input_settings["Game Audio"]["window"],
            encode_window_string("Game B", "TestClass", "gameb.exe"),
        )

        # Unlocking resumes the automatic switch to the foreground game.
        app.lock_var.set(False)
        app._on_lock_toggle()
        app._tick()
        self.assertEqual(
            server.input_settings["Game Audio"]["window"],
            encode_window_string("Game A", "TestClass", "gamea.exe"),
        )

        # Pressing 立即切換 with no picked source only shows guidance.
        app.source_pick_var.set("（請選擇要切換的程式）")
        app._follows_current = False
        app._manual_switch()
        self.assertIn("請先在", app.last_message)

    def test_autostart_setting_saves_config_and_manages_watcher(self):
        server = MockObsServer()
        server.start()
        game_a = make_game("gamea.exe", "Game A")
        app = self._make_app(server, game_a, [game_a])

        calls = []
        old_install = appmod._install_autostart
        old_remove = appmod._remove_autostart
        old_spawn = appmod._spawn_watcher
        appmod._install_autostart = lambda: (calls.append(("install",)), "run")[1]
        appmod._remove_autostart = lambda method: (calls.append(("remove", method)), [])[1]
        appmod._spawn_watcher = lambda: calls.append(("watch",))
        try:
            app.autostart_var.set(appmod.AUTOSTART_ON)
            app._on_autostart_changed()
            self.assertEqual(calls, [("install",), ("watch",)])
            self.assertTrue(app.cfg["autostart_with_obs"])
            self.assertEqual(app.cfg["autostart_method"], "run")
            saved = json.loads(appmod.CONFIG_PATH.read_text(encoding="utf-8"))
            self.assertTrue(saved["autostart_with_obs"])
            self.assertEqual(saved["autostart_method"], "run")

            calls.clear()
            app.autostart_var.set(appmod.AUTOSTART_OFF)
            app._on_autostart_changed()
            self.assertEqual(calls, [("remove", "run")])
            self.assertFalse(app.cfg["autostart_with_obs"])
            self.assertNotIn("autostart_method", app.cfg)
        finally:
            appmod._install_autostart = old_install
            appmod._remove_autostart = old_remove
            appmod._spawn_watcher = old_spawn

    def test_autostart_falls_back_to_startup_folder(self):
        tmp = tempfile.TemporaryDirectory(dir=ROOT)
        self.addCleanup(tmp.cleanup)
        startup = Path(tmp.name) / "Startup"
        old_folder = appmod._startup_folder
        old_set = appmod._set_run_entry
        appmod._startup_folder = lambda: startup

        def deny(_enabled):
            raise PermissionError(13, "Access is denied")

        appmod._set_run_entry = deny
        try:
            method = appmod._install_autostart()
            self.assertEqual(method, "startup")
            files = appmod._startup_files()
            self.assertTrue(any(p.exists() for p in files), files)
            self.assertEqual(appmod._remove_autostart("startup"), [])
            self.assertFalse(any(p.exists() for p in files), files)
        finally:
            appmod._startup_folder = old_folder
            appmod._set_run_entry = old_set

    def test_quick_setup_reuses_source_selects_scene_and_mutes_all_desktop(self):
        server = MockObsServer()
        server.start()
        server.scenes = ["Scene", "Streaming Scene"]
        server.current_program_scene = "Scene"
        server.scene_items = {
            "Scene": [
                {"sceneItemId": 1, "sourceName": "Game Audio", "sceneItemEnabled": True}
            ],
            "Streaming Scene": [],
        }
        server.special_inputs = {
            "desktop1": "Desktop Audio",
            "desktop2": "Desktop Audio 2",
            "desktop3": "Desktop Audio 3",
        }
        game_a = make_game("gamea.exe", "Game A")
        app = self._make_app(server, game_a, [game_a])
        prompts = []
        app._prompt_scene_choice = (
            lambda scenes, current: prompts.append((list(scenes), current)) or "Streaming Scene"
        )

        with mock.patch.object(appmod.messagebox, "showinfo") as showinfo, \
                mock.patch.object(appmod.messagebox, "showwarning") as showwarning, \
                mock.patch.object(appmod.messagebox, "showerror") as showerror:
            app._quick_setup()

        self.assertTrue(app.connected, app.last_error)
        self.assertEqual(prompts, [(["Scene", "Streaming Scene"], "Scene")])
        self.assertFalse(any(rtype == "CreateInput" for rtype, _ in server.requests))
        self.assertEqual(
            sum(1 for item in server.inputs if item["inputName"] == "Game Audio"), 1
        )
        self.assertTrue(
            any(
                item["sourceName"] == "Game Audio"
                for item in server.scene_items["Streaming Scene"]
            )
        )
        self.assertEqual(
            server.input_settings["Game Audio"]["window"],
            encode_window_string("Game A", "TestClass", "gamea.exe"),
        )
        self.assertEqual(
            server.input_mutes,
            {"Desktop Audio": True, "Desktop Audio 2": True, "Desktop Audio 3": True},
        )
        self.assertTrue(showinfo.called)
        self.assertFalse(showwarning.called)
        self.assertFalse(showerror.called)
        summary = showinfo.call_args[0][1]
        self.assertIn("Streaming Scene", summary)
        self.assertIn("Game Audio（已沿用）", summary)
        self.assertIn("Desktop Audio 2", summary)
        self.assertEqual(app.source_name, "Game Audio")
        self.assertEqual(app.current_window, encode_window_string("Game A", "TestClass", "gamea.exe"))
        saved = json.loads(appmod.CONFIG_PATH.read_text(encoding="utf-8"))
        self.assertEqual(saved["source_name"], "Game Audio")
        self.assertEqual(saved["auto_setup_source"], "Game Audio")

    def test_quick_setup_creates_game_audio_and_mutes_desktop(self):
        server = MockObsServer()
        server.start()
        server.inputs = [
            {
                "inputName": "Desktop Audio",
                "inputKind": "wasapi_output_capture",
                "inputUuid": "uuid-desktop",
                "unversionedInputKind": "wasapi_output_capture",
            }
        ]
        server.input_settings = {}
        server.scene_items = {"Scene": []}
        game_a = make_game("gamea.exe", "Game A")
        app = self._make_app(server, game_a, [game_a])

        with mock.patch.object(appmod.messagebox, "showinfo") as showinfo, \
                mock.patch.object(appmod.messagebox, "showwarning") as showwarning, \
                mock.patch.object(appmod.messagebox, "showerror") as showerror:
            app._quick_setup()

        self.assertTrue(app.connected, app.last_error)
        created = [item for item in server.inputs if item["inputName"] == "Game Audio"]
        self.assertEqual(len(created), 1)
        self.assertEqual(created[0]["inputKind"], "wasapi_process_output_capture")
        self.assertTrue(
            any(
                item["sourceName"] == "Game Audio" for item in server.scene_items["Scene"]
            )
        )
        self.assertEqual(
            server.input_settings["Game Audio"]["window"],
            encode_window_string("Game A", "TestClass", "gamea.exe"),
        )
        self.assertTrue(server.input_mutes["Desktop Audio"])
        self.assertTrue(showinfo.called)
        self.assertFalse(showwarning.called)
        self.assertFalse(showerror.called)
        summary = showinfo.call_args[0][1]
        self.assertIn("Game Audio（已新建）", summary)
        self.assertIn("已靜音：Desktop Audio", summary)

    def test_quick_setup_creates_scene_when_none_exists(self):
        server = MockObsServer()
        server.start()
        server.scenes = []
        server.current_program_scene = ""
        server.scene_items = {}
        server.inputs = []
        server.input_settings = {}
        server.special_inputs = {"desktop1": "", "desktop2": "", "desktop3": ""}
        game_a = make_game("gamea.exe", "Game A")
        app = self._make_app(server, game_a, [game_a])

        with mock.patch.object(appmod.messagebox, "showinfo") as showinfo, \
                mock.patch.object(appmod.messagebox, "showwarning") as showwarning, \
                mock.patch.object(appmod.messagebox, "showerror") as showerror:
            app._quick_setup()

        self.assertTrue(app.connected, app.last_error)
        self.assertEqual(server.scenes, ["場景 1"])
        self.assertEqual(server.current_program_scene, "場景 1")
        self.assertTrue(
            any(
                item["sourceName"] == "Game Audio"
                for item in server.scene_items["場景 1"]
            )
        )
        self.assertTrue(any(rtype == "CreateScene" for rtype, _ in server.requests))
        self.assertTrue(showinfo.called)
        self.assertFalse(showerror.called)
        summary = showinfo.call_args[0][1]
        self.assertIn("場景 1（已自動建立）", summary)
        self.assertIn("沒有偵測到已啟用的 Desktop Audio", summary)

    def test_quick_setup_renames_on_conflict_and_reuses_on_second_run(self):
        server = MockObsServer()
        server.start()
        server.inputs = [
            {
                "inputName": "Game Audio",
                "inputKind": "game_capture",
                "inputUuid": "uuid-old-game",
                "unversionedInputKind": "game_capture",
            },
            {
                "inputName": "Game Audio_1",
                "inputKind": "text_gdiplus",
                "inputUuid": "uuid-old-text",
                "unversionedInputKind": "text_gdiplus",
            },
            {
                "inputName": "Desktop Audio",
                "inputKind": "wasapi_output_capture",
                "inputUuid": "uuid-desktop",
                "unversionedInputKind": "wasapi_output_capture",
            },
        ]
        server.input_settings = {}
        server.scene_items = {"Scene": []}
        game_a = make_game("gamea.exe", "Game A")
        app = self._make_app(server, game_a, [game_a])

        with mock.patch.object(appmod.messagebox, "showinfo") as showinfo, \
                mock.patch.object(appmod.messagebox, "showwarning") as showwarning, \
                mock.patch.object(appmod.messagebox, "showerror") as showerror:
            app._quick_setup()

        caps = [item["inputName"] for item in server.inputs if item["inputKind"] == "wasapi_process_output_capture"]
        self.assertEqual(caps, ["Game Audio_2"])
        self.assertEqual(app.source_name, "Game Audio_2")
        self.assertTrue(showwarning.called)
        self.assertFalse(showerror.called)
        warning_text = showwarning.call_args[0][1]
        self.assertIn("Game Audio_2", warning_text)
        self.assertIn("不是應用程式音訊擷取", warning_text)
        self.assertTrue(
            any(
                item["sourceName"] == "Game Audio_2"
                for item in server.scene_items["Scene"]
            )
        )

        count_before = len(server.inputs)
        requests_before = len(server.requests)
        with mock.patch.object(appmod.messagebox, "showinfo") as showinfo2, \
                mock.patch.object(appmod.messagebox, "showwarning") as showwarning2, \
                mock.patch.object(appmod.messagebox, "showerror") as showerror2:
            app._quick_setup()

        self.assertEqual(len(server.inputs), count_before)
        self.assertFalse(
            any(rtype == "CreateInput" for rtype, _ in server.requests[requests_before:])
        )
        self.assertEqual(app.source_name, "Game Audio_2")
        self.assertTrue(showwarning2.called)
        self.assertFalse(showerror2.called)

    def test_quick_setup_warns_about_other_application_audio_sources(self):
        server = MockObsServer()
        server.start()
        server.inputs = [
            {
                "inputName": "ABC",
                "inputKind": "wasapi_process_output_capture",
                "inputUuid": "uuid-abc",
                "unversionedInputKind": "wasapi_process_output_capture",
            },
            {
                "inputName": "Desktop Audio",
                "inputKind": "wasapi_output_capture",
                "inputUuid": "uuid-desktop",
                "unversionedInputKind": "wasapi_output_capture",
            },
        ]
        server.input_settings = {"ABC": {"window": "", "priority": 2}}
        server.scene_items = {
            "Scene": [
                {"sceneItemId": 1, "sourceName": "ABC", "sceneItemEnabled": True}
            ]
        }
        game_a = make_game("gamea.exe", "Game A")
        app = self._make_app(server, game_a, [game_a])

        with mock.patch.object(appmod.messagebox, "showinfo") as showinfo, \
                mock.patch.object(appmod.messagebox, "showwarning") as showwarning, \
                mock.patch.object(appmod.messagebox, "showerror") as showerror:
            app._quick_setup()

        self.assertTrue(app.connected, app.last_error)
        self.assertEqual(app.source_name, "Game Audio")
        self.assertTrue(any(item["inputName"] == "Game Audio" for item in server.inputs))
        self.assertTrue(any(item["inputName"] == "ABC" for item in server.inputs))
        self.assertTrue(server.input_mutes["Desktop Audio"])
        self.assertTrue(showwarning.called)
        self.assertFalse(showerror.called)
        text = showwarning.call_args[0][1]
        self.assertIn("ABC", text)
        self.assertIn("Game Audio", text)
        self.assertIn("建議", text)
        self.assertIn("重複或衝突", text)

    def test_enable_obs_ws_server_preserves_existing_settings(self):
        tmp = tempfile.TemporaryDirectory(dir=ROOT)
        self.addCleanup(tmp.cleanup)
        path = Path(tmp.name) / "obs-studio" / "plugin_config" / "obs-websocket" / "config.json"
        old_path = appmod._obs_ws_config_path
        appmod._obs_ws_config_path = lambda: path
        try:
            data = appmod._enable_obs_ws_server(4567)
            self.assertTrue(data["server_enabled"])
            self.assertTrue(data["server_password"])
            self.assertEqual(data["server_port"], 4567)
            on_disk = json.loads(path.read_text(encoding="utf-8"))
            self.assertTrue(on_disk["server_enabled"])

            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(
                json.dumps(
                    {
                        "server_enabled": False,
                        "server_password": "old-password",
                        "server_port": 4456,
                        "custom_key": 123,
                    }
                ),
                encoding="utf-8",
            )
            data2 = appmod._enable_obs_ws_server(4567)
            self.assertTrue(data2["server_enabled"])
            self.assertEqual(data2["server_password"], "old-password")
            self.assertEqual(data2["server_port"], 4456)
            self.assertEqual(data2["custom_key"], 123)
            on_disk2 = json.loads(path.read_text(encoding="utf-8"))
            self.assertEqual(on_disk2["custom_key"], 123)
        finally:
            appmod._obs_ws_config_path = old_path

    def test_ui_has_top_right_setup_button_and_removed_hotkey_and_config_button(self):
        server = MockObsServer()
        server.start()
        game_a = make_game("gamea.exe", "Game A")
        app = self._make_app(server, game_a, [game_a])

        self.assertEqual(str(app.setup_button.cget("text")), "一鍵設定")
        self.assertIsInstance(app.setup_button, appmod.PillButton)
        button_pack = app.setup_button.pack_info()
        self.assertEqual(str(button_pack.get("side")), "right")
        self.assertIn("n", str(button_pack.get("anchor")))
        self.assertIs(app.setup_button.master, app.current_card.master.winfo_children()[0])
        self.assertFalse(hasattr(app, "hotkey_var"))
        self.assertFalse(hasattr(app, "hotkey_holder"))

        def collect_texts(widget):
            texts = []
            for child in widget.winfo_children():
                try:
                    texts.append(str(child.cget("text")))
                except Exception:
                    pass
                texts.extend(collect_texts(child))
            return texts

        texts = collect_texts(app.root)
        self.assertFalse(any("開啟設定檔" in text for text in texts))
        self.assertFalse(any("熱鍵" in text for text in texts))
        self.assertTrue(any("第一次使用請按右上角" in text for text in texts))
        self.assertTrue(
            any("自動啟用 WebSocket、建立 Game Audio 來源" in text for text in texts)
        )

    def test_app_icon_assets_are_present(self):
        self.assertTrue((ROOT / "assets" / "app-icon.ico").is_file())
        self.assertTrue((ROOT / "assets" / "app-icon.png").is_file())
        self.assertTrue(appmod._resource_path("assets", "app-icon.ico").is_file())

    def test_language_switch_translates_ui_and_persists(self):
        server = MockObsServer()
        server.start()
        game_a = make_game("gamea.exe", "Game A")
        app = self._make_app(server, game_a, [game_a])

        self.assertEqual(appmod.default_config()["language"], "en")
        self.assertEqual(appmod.APP_NAME, "OBS Game Audio Auto Switcher")
        self.assertEqual(appmod.APP_VERSION, "1.0")
        self.assertEqual(str(app.root.title()), appmod.APP_TITLE)
        self.assertEqual(str(app.setup_button.cget("text")), "一鍵設定")
        self.assertIsInstance(app.language_icon, appmod.tk.Canvas)

        def collect_texts(widget):
            texts = []
            for child in widget.winfo_children():
                try:
                    texts.append(str(child.cget("text")))
                except Exception:
                    pass
                texts.extend(collect_texts(child))
            return texts

        texts = collect_texts(app.root)
        self.assertFalse(any(text in ("語言", "Language", "语言") for text in texts))

        app.lock_switch._click()
        app.language_var.set("English")
        app._on_language_selected()
        self.assertEqual(i18n.get_language(), "en")
        self.assertEqual(str(app.setup_button.cget("text")), "One-click setup")
        self.assertEqual(str(app.root.title()), "OBS Game Audio Auto Switcher 1.0")
        self.assertTrue(app.lock_var.get())
        self.assertIn("[Locked]", app.status_var.get())
        saved = json.loads(appmod.CONFIG_PATH.read_text(encoding="utf-8"))
        self.assertEqual(saved["language"], "en")

        app.language_var.set("简体中文")
        app._on_language_selected()
        self.assertEqual(i18n.get_language(), "zh-CN")
        self.assertEqual(str(app.setup_button.cget("text")), "一键设置")
        self.assertTrue(app.lock_var.get())
        saved = json.loads(appmod.CONFIG_PATH.read_text(encoding="utf-8"))
        self.assertEqual(saved["language"], "zh-CN")

        app.language_var.set("繁體中文")
        app._on_language_selected()
        self.assertEqual(i18n.get_language(), "zh-TW")
        self.assertEqual(str(app.setup_button.cget("text")), "一鍵設定")

    def test_custom_controls_wire_clicks_to_existing_commands(self):
        server = MockObsServer()
        server.start()
        game_a = make_game("gamea.exe", "Game A")
        game_b = make_game("gameb.exe", "Game B")
        app = self._make_app(server, game_a, [game_a, game_b])

        self.assertTrue(app.auto_var.get())
        app.auto_switch._click()
        self.assertFalse(app.auto_var.get())
        self.assertFalse(app.cfg["auto_switch"])
        app.auto_switch._click()
        self.assertTrue(app.auto_var.get())

        app.lock_switch._click()
        self.assertTrue(app.lock_var.get())
        self.assertIn("[已鎖定]", app.status_var.get())
        app.lock_switch._click()
        self.assertFalse(app.lock_var.get())

        app._refresh_sources(time.time())
        labels = tuple(app.source_combo.values)
        self.assertEqual(set(labels), set(app.combo_map))
        chosen = next(label for label in labels if "gameb.exe" in label)
        app.source_combo._choose(chosen)
        self.assertEqual(app.source_pick_var.get(), chosen)
        self.assertIn("立即切換", app.last_message)

    def test_async_connect_does_not_block_tick_and_connects(self):
        server = MockObsServer()
        server.start()
        game_a = make_game("gamea.exe", "Game A")
        app = self._make_app(server, game_a, [game_a])
        self.assertFalse(app.connected)

        started = time.perf_counter()
        app._tick()
        elapsed = time.perf_counter() - started
        self.assertLess(elapsed, 0.5)

        deadline = time.time() + 3.0
        while not app.connected and time.time() < deadline:
            time.sleep(0.05)
            app._tick()
        self.assertTrue(app.connected, app.last_error)
        self.assertEqual(app.source_name, "Game Audio")

    def test_async_connect_failure_does_not_block_tick(self):
        server = MockObsServer()
        server.start()
        game_a = make_game("gamea.exe", "Game A")
        app = self._make_app(server, game_a, [game_a])

        def slow_fail(_timeout):
            time.sleep(0.6)
            raise appmod.ObsError("simulated timeout")

        app._connect_attempt = slow_fail
        started = time.perf_counter()
        app._tick()
        elapsed = time.perf_counter() - started
        self.assertLess(elapsed, 0.3)
        self.assertEqual(app.last_error, "")

        deadline = time.time() + 3.0
        while not app.last_error and time.time() < deadline:
            time.sleep(0.05)
            app._tick()
        self.assertIn("simulated timeout", app.last_error)
        self.assertFalse(app.connected)
        self.assertGreater(app.next_connect_at, time.time())

    def test_prepare_obs_client_enables_websocket_and_launches_obs(self):
        server = MockObsServer()
        server.start()
        game_a = make_game("gamea.exe", "Game A")
        app = self._make_app(server, game_a, [game_a])
        tmp = tempfile.TemporaryDirectory(dir=ROOT)
        self.addCleanup(tmp.cleanup)
        ws_path = Path(tmp.name) / "obs-websocket" / "config.json"
        ws_path.parent.mkdir(parents=True, exist_ok=True)
        ws_path.write_text(
            json.dumps(
                {
                    "server_enabled": False,
                    "server_password": "pw",
                    "server_port": 4455,
                }
            ),
            encoding="utf-8",
        )
        old_path = appmod._obs_ws_config_path
        appmod._obs_ws_config_path = lambda: ws_path
        client = appmod.ObsClient("127.0.0.1", server.port, PASSWORD, timeout=3)
        client.connect()
        try:
            with mock.patch.object(appmod, "_obs_process_running", return_value=False), \
                    mock.patch.object(app, "_open_obs_client", side_effect=appmod.ObsError("not connected")), \
                    mock.patch.object(app, "_get_obs_exe_for_setup", return_value=r"C:\Fake\obs64.exe"), \
                    mock.patch.object(app, "_launch_obs_for_setup") as launch, \
                    mock.patch.object(app, "_wait_for_obs_client", return_value=client), \
                    mock.patch.object(app, "_setup_status"):
                result = app._prepare_obs_client_for_setup()
            self.assertIs(result, client)
            launch.assert_called_once_with(r"C:\Fake\obs64.exe")
            data = json.loads(ws_path.read_text(encoding="utf-8"))
            self.assertTrue(data["server_enabled"])
            self.assertEqual(data["server_password"], "pw")
        finally:
            appmod._obs_ws_config_path = old_path
            client.close()

    def test_wait_for_obs_client_retries_until_obs_is_ready(self):
        server = MockObsServer()
        server.start()
        game_a = make_game("gamea.exe", "Game A")
        app = self._make_app(server, game_a, [game_a])
        # Two answer 207 while OBS is still loading; the third succeeds.
        server.scene_list_failures = 2
        client = None
        app._setting_up = True
        try:
            client = app._wait_for_obs_client(8.0)
            self.assertIsNotNone(client)
            self.assertTrue(client.is_open())
        finally:
            app._setting_up = False
            if client is not None:
                client.close()
        scene_requests = [item for item in server.requests if item[0] == "GetSceneList"]
        self.assertEqual(len(scene_requests), 3)

    def test_prepare_obs_client_validates_existing_connection(self):
        server = MockObsServer()
        server.start()
        game_a = make_game("gamea.exe", "Game A")
        app = self._make_app(server, game_a, [game_a])
        stale = mock.Mock()
        stale.is_open.return_value = True
        stale.call.side_effect = appmod.ObsError("WebSocket 連線已關閉")
        app.client = stale
        client = None
        try:
            client = app._prepare_obs_client_for_setup()
            self.assertIsNotNone(client)
            self.assertIsNot(client, stale)
            self.assertTrue(stale.close.called)
        finally:
            if client is not None:
                client.close()


if __name__ == "__main__":
    unittest.main()
