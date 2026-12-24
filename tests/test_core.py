"""Tests for the pure logic and the OBS WebSocket client (against a mock server).

Run with:
    .venv\\Scripts\\python.exe -m unittest discover -s tests -v
"""
from __future__ import annotations

import asyncio
import base64
import hashlib
import json
import sys
import threading
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import websockets  # noqa: E402  (only needed for the mock server)

from detection import WinInfo, is_excluded, is_game_window  # noqa: E402
from obs_ws import ObsClient, ObsError, decode_window_string, encode_window_string  # noqa: E402

PASSWORD = "test-password"


def make_info(**kwargs) -> WinInfo:
    base = dict(
        hwnd=1,
        title="Some Game",
        cls="GameClass",
        exe="game.exe",
        exe_path=r"C:\Games\game.exe",
        pid=1234,
        fullscreen=False,
        rect=(0, 0, 1920, 1080),
    )
    base.update(kwargs)
    return WinInfo(**base)


class DetectionTests(unittest.TestCase):
    def test_window_string_roundtrip(self):
        enc = encode_window_string("Counter-Strike 2", "Valve001", "cs2.exe")
        self.assertEqual(enc, "Counter-Strike 2:Valve001:cs2.exe")
        self.assertEqual(
            decode_window_string(enc), ("Counter-Strike 2", "Valve001", "cs2.exe")
        )

    def test_window_string_escapes(self):
        enc = encode_window_string("a:b#c", "x:y", "e#x.exe")
        self.assertEqual(enc, "a#3Ab#22c:x#3Ay:e#22x.exe")
        self.assertEqual(
            decode_window_string(enc), ("a:b#c", "x:y", "e#x.exe")
        )

    def test_fullscreen_unknown_app_is_game(self):
        self.assertTrue(is_game_window(make_info(fullscreen=True)))

    def test_browser_fullscreen_is_excluded(self):
        info = make_info(exe="brave.exe", exe_path=r"C:\Program Files\Brave\brave.exe", fullscreen=True)
        self.assertTrue(is_excluded(info))
        self.assertFalse(is_game_window(info))

    def test_screen_clipping_and_overlay_windows_are_excluded(self):
        for exe in (
            "ScreenClippingHost.exe", "SnippingTool.exe", "ScreenSketch.exe",
            "GameBar.exe", "GameBarPresenceWriter.exe", "XboxGameOverlay.exe",
        ):
            info = make_info(
                exe=exe, exe_path=rf"C:\Windows\System32\{exe}",
                title="Screen snipping", cls="Windows.UI.Core.CoreWindow",
                fullscreen=True,
            )
            self.assertTrue(is_excluded(info), exe)
            self.assertFalse(is_game_window(info), exe)

    def test_own_new_executable_name_is_excluded(self):
        info = make_info(
            exe="OBS Game Audio Auto Switcher.exe",
            exe_path=r"D:\OBS Game Audio Auto Switcher\OBS Game Audio Auto Switcher.exe",
            title="OBS Game Audio Auto Switcher 1.0",
            fullscreen=True,
        )
        self.assertTrue(is_excluded(info))
        self.assertFalse(is_game_window(info))

    def test_steam_game_path_counts_even_when_windowed(self):
        info = make_info(
            exe="osu!.exe",
            exe_path=r"D:\SteamLibrary\steamapps\common\RimWorld\osu!.exe",
        )
        self.assertTrue(is_game_window(info))

    def test_extra_game_exe(self):
        info = make_info(exe="mygame.exe", exe_path=r"C:\Elsewhere\mygame.exe", fullscreen=False)
        self.assertFalse(is_game_window(info))
        self.assertTrue(is_game_window(info, extra_game_exes=["MYGAME.EXE"]))

    def test_unknown_windowed_app_is_not_game(self):
        info = make_info(exe="notepad.exe", exe_path=r"C:\Windows\notepad.exe")
        self.assertFalse(is_game_window(info))
        info = make_info(exe="whatever.exe", exe_path=r"C:\Tools\whatever.exe")
        self.assertFalse(is_game_window(info))


class MockObsServer:
    def __init__(self):
        self.requests: list[tuple[str, dict]] = []
        self.inputs = [
            {
                "inputName": "Game Audio",
                "inputKind": "wasapi_process_output_capture",
                "inputUuid": "uuid-game",
                "unversionedInputKind": "wasapi_process_output_capture",
            },
            {
                "inputName": "Desktop Audio",
                "inputKind": "wasapi_output_capture",
                "inputUuid": "uuid-desktop",
                "unversionedInputKind": "wasapi_output_capture",
            },
        ]
        self.input_settings = {"Game Audio": {"window": "", "priority": 2}}
        self.scenes = ["Scene"]
        self.scene_list_failures = 0
        self.current_program_scene = "Scene"
        self.scene_items = {
            "Scene": [
                {"sceneItemId": 1, "sourceName": "Game Audio", "sceneItemEnabled": True}
            ]
        }
        self.special_inputs = {
            "desktop1": "Desktop Audio",
            "desktop2": "",
            "desktop3": "",
        }
        self.input_mutes = {}
        self._next_scene_item_id = 100
        self._next_uuid = 10
        self.loop = None
        self.thread = None
        self.server = None
        self.port = None
        self.started = threading.Event()

    def start(self):
        self.loop = asyncio.new_event_loop()
        self.thread = threading.Thread(target=self.loop.run_forever, daemon=True)
        self.thread.start()

        async def runner():
            self.server = await websockets.serve(self._handler, "127.0.0.1", 0)
            self.port = self.server.sockets[0].getsockname()[1]
            self.started.set()
            await asyncio.Future()

        asyncio.run_coroutine_threadsafe(runner(), self.loop)
        if not self.started.wait(5):
            raise RuntimeError("mock OBS server did not start")

    async def _handler(self, websocket):
        salt = "mock-salt"
        challenge = "mock-challenge"
        await websocket.send(
            json.dumps(
                {
                    "op": 0,
                    "d": {
                        "obsWebSocketVersion": "5.5.0",
                        "rpcVersion": 1,
                        "authentication": {"challenge": challenge, "salt": salt},
                    },
                }
            )
        )
        ident = json.loads(await websocket.recv())
        if ident.get("op") != 1:
            await websocket.close(code=4007)
            return
        secret = base64.b64encode(
            hashlib.sha256((PASSWORD + salt).encode()).digest()
        ).decode("ascii")
        expected = base64.b64encode(
            hashlib.sha256((secret + challenge).encode()).digest()
        ).decode("ascii")
        if ident["d"].get("authentication") != expected:
            await websocket.close(code=4009, reason="Authentication failed")
            return
        await websocket.send(
            json.dumps({"op": 2, "d": {"negotiatedRpcVersion": 1}})
        )
        try:
            async for raw in websocket:
                msg = json.loads(raw)
                if msg.get("op") != 6:
                    continue
                data = msg["d"]
                rtype = data["requestType"]
                rdata = data.get("requestData") or {}
                self.requests.append((rtype, rdata))
                ok = True
                code = 100
                comment = ""
                response: dict = {}
                if rtype == "GetInputList":
                    response = {"inputs": self.inputs}
                elif rtype == "GetInputSettings":
                    response = {
                        "inputSettings": dict(
                            self.input_settings.get(rdata.get("inputName"), {})
                        )
                    }
                elif rtype == "SetInputSettings":
                    name = rdata.get("inputName")
                    settings = rdata.get("inputSettings") or {}
                    if rdata.get("overlay", True):
                        self.input_settings.setdefault(name, {}).update(settings)
                    else:
                        self.input_settings[name] = dict(settings)
                elif rtype == "GetSpecialInputs":
                    response = dict(self.special_inputs)
                elif rtype == "SetInputMute":
                    name = rdata.get("inputName")
                    self.input_mutes[name] = bool(rdata.get("inputMute"))
                elif rtype == "GetSceneList":
                    if self.scene_list_failures > 0:
                        self.scene_list_failures -= 1
                        ok = False
                        code = 207
                        comment = "OBS is not ready to perform the request."
                    else:
                        response = {
                            "scenes": [
                                {"sceneName": name, "sceneIndex": index}
                                for index, name in enumerate(self.scenes)
                            ],
                            "currentProgramSceneName": self.current_program_scene,
                        }
                elif rtype == "CreateScene":
                    name = rdata.get("sceneName")
                    if not name or name in self.scenes:
                        ok = False
                        code = 600
                        comment = "scene already exists or invalid"
                    else:
                        self.scenes.append(name)
                        self.scene_items.setdefault(name, [])
                elif rtype == "SetCurrentProgramScene":
                    name = rdata.get("sceneName")
                    if name not in self.scenes:
                        ok = False
                        code = 600
                        comment = "scene not found"
                    else:
                        self.current_program_scene = name
                elif rtype == "GetSceneItemList":
                    scene = rdata.get("sceneName")
                    if scene not in self.scenes:
                        ok = False
                        code = 600
                        comment = "scene not found"
                    else:
                        response = {
                            "sceneItems": [dict(item) for item in self.scene_items.get(scene, [])]
                        }
                elif rtype == "CreateSceneItem":
                    scene = rdata.get("sceneName")
                    source = rdata.get("sourceName")
                    if scene not in self.scenes:
                        ok = False
                        code = 600
                        comment = "scene not found"
                    elif any(
                        item.get("sourceName") == source
                        for item in self.scene_items.get(scene, [])
                    ):
                        ok = False
                        code = 600
                        comment = "scene item already exists"
                    else:
                        self._next_scene_item_id += 1
                        item_id = self._next_scene_item_id
                        item = {
                            "sceneItemId": item_id,
                            "sourceName": source,
                            "sceneItemEnabled": bool(rdata.get("sceneItemEnabled", True)),
                        }
                        self.scene_items.setdefault(scene, []).append(item)
                        response = {"sceneItemId": item_id}
                elif rtype == "CreateInput":
                    scene = rdata.get("sceneName")
                    name = rdata.get("inputName")
                    kind = rdata.get("inputKind")
                    if not name or any(
                        str(item.get("inputName", "")).lower() == str(name).lower()
                        for item in self.inputs
                    ):
                        ok = False
                        code = 600
                        comment = "input name already exists"
                    elif scene not in self.scenes:
                        ok = False
                        code = 600
                        comment = "scene not found"
                    else:
                        self._next_uuid += 1
                        input_uuid = f"uuid-{self._next_uuid}"
                        self.inputs.append(
                            {
                                "inputName": name,
                                "inputKind": kind,
                                "inputUuid": input_uuid,
                                "unversionedInputKind": kind,
                            }
                        )
                        self.input_settings[name] = dict(rdata.get("inputSettings") or {})
                        self._next_scene_item_id += 1
                        item_id = self._next_scene_item_id
                        self.scene_items.setdefault(scene, []).append(
                            {
                                "sceneItemId": item_id,
                                "sourceName": name,
                                "sceneItemEnabled": bool(rdata.get("sceneItemEnabled", True)),
                            }
                        )
                        response = {"inputUuid": input_uuid, "sceneItemId": item_id}
                else:
                    ok = False
                    code = 204
                    comment = "unknown request"
                await websocket.send(
                    json.dumps(
                        {
                            "op": 7,
                            "d": {
                                "requestType": rtype,
                                "requestId": data["requestId"],
                                "requestStatus": {
                                    "result": ok,
                                    "code": code,
                                    "comment": comment,
                                },
                                "responseData": response,
                            },
                        }
                    )
                )
        except websockets.ConnectionClosed:
            pass


class ObsClientTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = MockObsServer()
        cls.server.start()

    def test_connect_and_requests(self):
        client = ObsClient("127.0.0.1", self.server.port, PASSWORD, timeout=3)
        client.connect()
        try:
            inputs = client.call("GetInputList")["inputs"]
            self.assertEqual(inputs[0]["inputName"], "Game Audio")

            settings = client.call(
                "GetInputSettings", {"inputName": "Game Audio"}
            )["inputSettings"]
            self.assertIn("window", settings)

            client.call(
                "SetInputSettings",
                {
                    "inputName": "Game Audio",
                    "inputSettings": {
                        "window": encode_window_string("CS2", "Valve001", "cs2.exe"),
                        "priority": 2,
                    },
                    "overlay": True,
                },
            )
            self.assertEqual(
                self.server.input_settings["Game Audio"]["window"],
                "CS2:Valve001:cs2.exe",
            )
            self.assertEqual(self.server.input_settings["Game Audio"]["priority"], 2)
        finally:
            client.close()

    def test_wrong_password(self):
        client = ObsClient("127.0.0.1", self.server.port, "nope", timeout=3)
        with self.assertRaises(ObsError):
            client.connect()
        client.close()

    def test_request_error_raises(self):
        client = ObsClient("127.0.0.1", self.server.port, PASSWORD, timeout=3)
        client.connect()
        try:
            with self.assertRaises(ObsError):
                client.call("NoSuchRequest")
            self.assertTrue(client.is_open())
        finally:
            client.close()


if __name__ == "__main__":
    unittest.main()
