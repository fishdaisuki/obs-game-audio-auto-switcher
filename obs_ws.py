"""Minimal OBS WebSocket v5 client + window-string helpers."""
from __future__ import annotations

import base64
import hashlib
import json
import uuid

import websocket

from i18n import tr


class ObsError(Exception):
    """Any error talking to OBS. The GUI turns this into a status message."""


def _encode_part(s: str) -> str:
    # Matches encode_dstr() in obs-studio/libobs/util/windows/window-helpers.c
    return s.replace("#", "#22").replace(":", "#3A")


def _decode_part(s: str) -> str:
    return s.replace("#3A", ":").replace("#22", "#")


def encode_window_string(title: str, cls: str, exe: str) -> str:
    """Build the 'title:class:exe' value OBS stores for window/app sources."""
    return f"{_encode_part(title or '')}:{_encode_part(cls or '')}:{_encode_part(exe or '')}"


def decode_window_string(value: str) -> tuple[str, str, str]:
    """Inverse of encode_window_string(). Returns (title, cls, exe)."""
    if not value:
        return "", "", ""
    parts = value.split(":", 2)
    if len(parts) != 3:
        return value, "", ""
    return _decode_part(parts[0]), _decode_part(parts[1]), _decode_part(parts[2])


class ObsClient:
    """One authenticated WebSocket connection to the OBS WebSocket server."""

    def __init__(self, host: str = "127.0.0.1", port: int = 4455, password: str = "", timeout: float = 2.0):
        self.host = host
        self.port = int(port)
        self.password = password or ""
        self.timeout = timeout
        self.ws: websocket.WebSocket | None = None

    # -- lifecycle ---------------------------------------------------------
    def close(self) -> None:
        if self.ws is not None:
            try:
                self.ws.close()
            except Exception:
                pass
            self.ws = None

    def is_open(self) -> bool:
        return self.ws is not None and bool(getattr(self.ws, "connected", False))

    def _recv(self) -> dict:
        try:
            raw = self.ws.recv()
        except websocket.WebSocketTimeoutException as exc:
            self.close()
            raise ObsError(tr("OBS 沒有回應（逾時）")) from exc
        except Exception as exc:  # connection dropped, auth rejected, ...
            self.close()
            raise ObsError(tr("WebSocket 連線中斷：{error}", error=exc)) from exc
        if isinstance(raw, (bytes, bytearray)):
            raw = raw.decode("utf-8", errors="replace")
        if not raw:
            self.close()
            raise ObsError(tr("WebSocket 連線已關閉"))
        try:
            return json.loads(raw)
        except json.JSONDecodeError as exc:
            self.close()
            raise ObsError(tr("OBS 回應無法解析：{error}", error=exc)) from exc

    def connect(self) -> None:
        self.close()
        url = f"ws://{self.host}:{self.port}"
        try:
            self.ws = websocket.create_connection(
                url, timeout=self.timeout, suppress_origin=True
            )
        except ConnectionRefusedError as exc:
            raise ObsError(
                tr(
                    "無法連線到 OBS：OBS 未開啟，或未啟用 WebSocket 伺服器"
                    "（OBS → 工具 → WebSocket 伺服器設定）"
                )
            ) from exc
        except Exception as exc:
            self.close()
            raise ObsError(tr("無法連線到 OBS：{error}", error=exc)) from exc

        try:
            hello = self._recv()
            if hello.get("op") != 0:
                raise ObsError(tr("OBS WebSocket 問候訊息格式錯誤"))
            data = hello.get("d") or {}

            identify = {"rpcVersion": 1, "eventSubscriptions": 0}
            auth = data.get("authentication")
            if auth:
                if not self.password:
                    raise ObsError(
                        tr(
                            "OBS WebSocket 要求密碼，但工具讀不到密碼；"
                            "請確認 OBS 設定檔或關閉驗證"
                        )
                    )
                secret = base64.b64encode(
                    hashlib.sha256((self.password + auth["salt"]).encode("utf-8")).digest()
                ).decode("ascii")
                key = base64.b64encode(
                    hashlib.sha256((secret + auth["challenge"]).encode("utf-8")).digest()
                ).decode("ascii")
                identify["authentication"] = key

            self.ws.send(json.dumps({"op": 1, "d": identify}))
            identified = self._recv()
            if identified.get("op") != 2:
                raise ObsError(tr("OBS 拒絕了 WebSocket 識別（密碼可能錯誤）"))
        except ObsError:
            self.close()
            raise
        except Exception as exc:
            self.close()
            raise ObsError(tr("OBS WebSocket 握手失敗：{error}", error=exc)) from exc

    # -- requests ----------------------------------------------------------
    def call(self, request_type: str, request_data: dict | None = None) -> dict:
        if not self.is_open():
            raise ObsError(tr("尚未連線到 OBS"))
        request_id = str(uuid.uuid4())
        payload = {
            "op": 6,
            "d": {"requestType": request_type, "requestId": request_id},
        }
        if request_data is not None:
            payload["d"]["requestData"] = request_data
        try:
            self.ws.send(json.dumps(payload))
        except Exception as exc:
            self.close()
            raise ObsError(tr("傳送失敗：{error}", error=exc)) from exc

        while True:
            msg = self._recv()
            if msg.get("op") != 7:
                continue  # ignore events / stray messages
            data = msg.get("d") or {}
            if data.get("requestId") != request_id:
                continue
            status = data.get("requestStatus") or {}
            if not status.get("result"):
                raise ObsError(
                    tr(
                        "OBS 請求 {request_type} 失敗（{code}）：{comment}",
                        request_type=request_type,
                        code=status.get("code"),
                        comment=status.get("comment"),
                    )
                )
            return data.get("responseData") or {}
