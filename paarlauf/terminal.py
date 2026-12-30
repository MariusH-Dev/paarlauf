"""Ephemeral activity for one UI worker. Only fixed event names and counts leave the adapter."""

import json
from contextlib import contextmanager
from contextvars import ContextVar

_sink = ContextVar("activity", default=None)
_labels = {
    "thread.started": "Sitzung gestartet",
    "system.init": "Sitzung bereit",
    "agent_start": "Agent gestartet",
    "agent_end": "Agent beendet",
    "turn.started": "Anfrage gestartet",
    "turn_start": "Anfrage gestartet",
    "turn.completed": "Anfrage abgeschlossen",
    "turn_end": "Anfrage abgeschlossen",
    "turn.failed": "Anfrage fehlgeschlagen",
    "result": "Ergebnis empfangen",
    "message_start": "Antwort begonnen",
    "message_stop": "Antwort beendet",
    "item.started": "Antwort begonnen",
    "item.completed": "Antwort empfangen",
}


@contextmanager
def listen(callback):
    token = _sink.set(callback)
    try:
        yield
    finally:
        _sink.reset(token)


def active():
    return _sink.get() is not None


def emit(source, message):
    if callback := _sink.get():
        callback(source, message)


class Stream:
    def __init__(self, provider):
        self.provider = provider
        self.count = 0

    def event(self, kind):
        emit(self.provider.capitalize(), f"{_labels[kind]} · {kind}")

    def line(self, line):
        try:
            event = json.loads(line)
        except (ValueError, RecursionError):
            return
        if not isinstance(event, dict):
            return
        kind = event.get("type")
        delta = None
        if self.provider == "codex":
            if kind in ("thread.started", "turn.started", "turn.completed", "turn.failed"):
                self.event(kind)
            item = event.get("item")
            if isinstance(item, dict) and item.get("type") == "agent_message":
                if kind in ("item.started", "item.completed"):
                    self.event(kind)
        elif self.provider == "pi":
            if kind in ("agent_start", "turn_start", "turn_end", "agent_end"):
                self.event(kind)
            part = event.get("assistantMessageEvent")
            if kind == "message_update" and isinstance(part, dict) and part.get("type") == "text_delta":
                delta = part.get("delta")
        elif self.provider == "claude":
            if kind == "system" and event.get("subtype") == "init":
                self.event("system.init")
            if kind == "result":
                self.event("result")
            part = event.get("event")
            if kind == "stream_event" and isinstance(part, dict):
                if part.get("type") in ("message_start", "message_stop"):
                    self.event(part["type"])
                block = part.get("delta")
                if isinstance(block, dict) and block.get("type") == "text_delta":
                    delta = block.get("text")
        if isinstance(delta, str) and delta:
            previous = self.count
            self.count += len(delta)
            if not previous or self.count // 256 > previous // 256:
                emit("Pi" if self.provider == "pi" else "Claude", f"text_delta · {self.count} Zeichen")
