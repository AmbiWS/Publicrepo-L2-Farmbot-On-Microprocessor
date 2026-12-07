"""Bounded asynchronous notifications. Network errors never contain bot tokens."""
from dataclasses import dataclass, field
import json
import logging
import time
import os
from pathlib import Path
import queue
import re
import socket
import ssl
import http.client
import threading
import urllib.request
import urllib.error

from app_runtime import config_path
from .tls import verified_context, trust_diagnostics, error_diagnostics
DEFAULT_CONFIG = config_path("notifications.local.json")


@dataclass(frozen=True)
class NotificationConfig:
    bot_token: str = field(default="", repr=False)
    chat_id: str = ""
    sound: bool = True

    @property
    def telegram_enabled(self):
        return bool(self.bot_token and self.chat_id)

    @classmethod
    def load(cls, path=DEFAULT_CONFIG):
        path = Path(path)
        data = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
        token = os.environ.get("DISPLAYTOOLS_TELEGRAM_BOT_TOKEN", data.get("bot_token", ""))
        chat = str(os.environ.get("DISPLAYTOOLS_TELEGRAM_CHAT_ID", data.get("chat_id", "")))
        sound = data.get("sound", True)
        if type(sound) is not bool or not isinstance(token, str):
            raise ValueError("Invalid notification settings")
        if token and not re.fullmatch(r"\d+:[A-Za-z0-9_-]+", token):
            raise ValueError("Invalid Telegram bot token format")
        if chat and not re.fullmatch(r"-?\d+", chat):
            raise ValueError("Telegram chat_id must be numeric")
        if bool(token) != bool(chat):
            raise ValueError("Telegram needs both bot_token and chat_id")
        return cls(token, chat, sound)


class TelegramError(RuntimeError):
    def __init__(self, message, *, diagnostics=None):
        super().__init__(message)
        self.diagnostics = diagnostics


def _connection_error(exc):
    reason = exc.reason if isinstance(exc, urllib.error.URLError) else exc
    if isinstance(reason, ssl.SSLCertVerificationError):
        return "TLS_CERTIFICATE: could not verify the Telegram certificate; check the Windows date, certificates and HTTPS proxy"
    if isinstance(reason, ssl.SSLError):
        return "TLS_CONNECTION: secure connection to Telegram failed"
    if isinstance(reason, (TimeoutError, socket.timeout)):
        return "TIMEOUT: Telegram did not respond in time; check the network and retry"
    if isinstance(reason, socket.gaierror):
        return "DNS: Windows could not resolve api.telegram.org; check DNS and connectivity"
    if isinstance(reason, (ConnectionError, http.client.HTTPException)):
        return "CONNECTION: Telegram connection was interrupted or refused"
    code = getattr(reason, "winerror", None) or getattr(reason, "errno", None)
    suffix = f" (OS code {code})" if isinstance(code, int) else ""
    return "NETWORK: could not connect to Telegram; check the network and proxy"+suffix


def telegram_call(token, method, payload, *, timeout=3., opener=None):
    if method not in ("sendMessage", "getUpdates", "getMe"):
        raise ValueError("Unsupported Telegram method")
    request = urllib.request.Request(f"https://api.telegram.org/bot{token}/{method}",
                                     data=json.dumps(payload).encode("utf-8"),
                                     headers={"Content-Type": "application/json"}, method="POST")
    trust = trust_diagnostics()
    try:
        context = verified_context()
        trust = trust_diagnostics(context)
        response = (urllib.request.urlopen(request, timeout=timeout, context=context)
                    if opener is None else opener(request, timeout=timeout))
        with response:
            data = json.loads(response.read(1024*1024))
        if not isinstance(data, dict):
            raise ValueError("Expected JSON object")
        if not data.get("ok"):
            raise TelegramError("Telegram rejected the request; check the bot and chat settings")
        result = data["result"]
        expected = list if method == "getUpdates" else dict
        if not isinstance(result, expected):
            raise ValueError("Unexpected Telegram result type")
        return result
    except urllib.error.HTTPError as exc:
        exc.close()
        hints = {401: "token is invalid or revoked; obtain a current token from @BotFather",
                 403: "bot is blocked or cannot access the chat; open the bot and send /start",
                 409: "getUpdates conflict: stop the other poller or check the bot webhook",
                 429: "request limit reached; retry later"}
        raise TelegramError(f"Telegram HTTP {exc.code}: "+hints.get(exc.code, "request rejected; check settings")) from None
    except (urllib.error.URLError, TimeoutError, OSError, http.client.HTTPException) as exc:
        raise TelegramError(_connection_error(exc),
                            diagnostics=error_diagnostics(exc, trust)) from None
    except (ValueError, KeyError):
        raise TelegramError("INVALID_RESPONSE: Telegram returned invalid JSON or a missing result; check the proxy") from None


def windows_sound():
    if os.name == "nt":
        import winsound
        winsound.MessageBeep(winsound.MB_ICONEXCLAMATION)


class NotificationDispatcher:
    def __init__(self, config=None, *, sender=telegram_call, sound=windows_sound):
        self.config = config if config is not None else NotificationConfig.load()
        self._sender, self._sound = sender, sound
        self._queue = queue.Queue(maxsize=64)
        self._stop = threading.Event()
        self._lock = threading.Lock()
        self._status = "Telegram: Ready" if self.config.telegram_enabled else "Telegram: Not configured"
        self._thread = threading.Thread(target=self._run, name="event-notifications", daemon=True)
        self._thread.start()

    @property
    def status(self):
        with self._lock:
            return self._status

    def _set_status(self, status):
        with self._lock:
            self._status = status

    def publish(self, event):
        if self._stop.is_set():
            return
        if event.kind == 'NAME_GUARD':
            # MessageBeep returns immediately; do not wait behind Telegram I/O.
            try:
                self._sound()
            except Exception:
                self._set_status("System sound is unavailable")
        try:
            self._queue.put_nowait(event)
            from routine.diagnostics import trace
            trace("notification_queued", kind=event.kind, telegram_enabled=self.config.telegram_enabled)
        except queue.Full:
            self._set_status("Notification queue is full; some messages were skipped")

    def discard_pending(self):
        """Discard queued notices on STOP; an in-flight request may finish."""
        while True:
            try:
                self._queue.get_nowait()
                self._queue.task_done()
            except queue.Empty:
                return

    def _run(self):
        while not self._stop.is_set():
            try:
                event = self._queue.get(timeout=.1)
            except queue.Empty:
                continue
            started = time.monotonic()
            outcome = "not_configured"
            diagnostics = None
            try:
                if self.config.sound and event.kind != 'NAME_GUARD':
                    try:
                        self._sound()
                    except Exception:
                        self._set_status("System sound is unavailable")
                if self.config.telegram_enabled:
                    from routine.diagnostics import trace
                    trace("notification_attempt", kind=event.kind)
                    logging.getLogger(__name__).info("Telegram send attempt kind=%s", event.kind)
                    try:
                        self._sender(self.config.bot_token, "sendMessage",
                                     {"chat_id": self.config.chat_id, "text": f"[{socket.gethostname()}]\n{event.text}",
                                      "disable_notification": False})
                        outcome = "sent"
                        self._set_status("Telegram: Message sent")
                    except TelegramError as exc:
                        outcome = str(exc)
                        diagnostics = exc.diagnostics
                        self._set_status("Telegram: "+outcome)
                    except Exception:
                        # Never stringify arbitrary network exceptions: URL has a token.
                        outcome = "Delivery failed; check the network and settings"
                        self._set_status("Telegram: "+outcome)
            finally:
                # Only sanitized diagnostics: no token, URL, chat id or payload.
                logging.getLogger(__name__).info("Notification kind=%s telegram=%s elapsed_ms=%.1f",
                                                 event.kind, outcome, (time.monotonic()-started)*1000)
                from routine.diagnostics import trace
                trace("notification_delivery", kind=event.kind, telegram=outcome,
                      network_diagnostics=diagnostics,
                      elapsed_ms=(time.monotonic()-started)*1000)
                if diagnostics is not None:
                    logging.getLogger(__name__).info("Notification network diagnostics=%s",
                                                     json.dumps(diagnostics, ensure_ascii=False))
                self._queue.task_done()

    def close(self, timeout=0):
        self._stop.set()
        if threading.current_thread() is not self._thread:
            self._thread.join(timeout)
        # Discard pending notices on exit; one network call may finish within its
        # socket timeout. This daemon thread never keeps the app alive.
        while True:
            try:
                self._queue.get_nowait()
                self._queue.task_done()
            except queue.Empty:
                break
