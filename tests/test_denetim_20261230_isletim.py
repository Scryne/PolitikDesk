"""Denetim 2026-12-30: canlı bildirim, gün sınırı, ortam örneği ve imaj."""

from __future__ import annotations

import json
import re
from contextlib import contextmanager
from datetime import UTC, date, datetime
from pathlib import Path
from unittest.mock import MagicMock

import pytest
from fastapi.testclient import TestClient

from politikdesk import tasks, turkce
from politikdesk.api.main import app
from politikdesk.config import Settings
from politikdesk.events_stream import sse_event_stream
from politikdesk.feature_flags import _bool_env
from politikdesk.web import live_events
from politikdesk.web.war_room import _war_room_js

ROOT = Path(__file__).resolve().parents[1]
client = TestClient(app, headers={"Origin": "http://testserver"})


# ------------------------------------------------- 79: canlı bildirim
def _loopback_hub(monkeypatch) -> tuple[live_events.EventHub, list[str]]:  # noqa: ANN001
    """Redis'e yazılanı aynı süreçteki dinleyiciye geri veren hub."""
    wire: list[str] = []
    hub = live_events.EventHub(enable_redis=True)
    pubsub = MagicMock()

    def _get_message(**_kw: object) -> dict[str, str] | None:
        if wire:
            return {"type": "message", "data": wire.pop(0)}
        hub._redis_stop_event.set()
        return None

    pubsub.get_message.side_effect = _get_message
    redis = MagicMock()
    redis.pubsub.return_value = pubsub
    redis.publish.side_effect = lambda _channel, body: wire.append(body)
    monkeypatch.setattr(hub, "_get_redis", lambda: redis)
    monkeypatch.setattr(hub, "_ensure_listener_started", lambda: None)
    return hub, wire


def test_own_message_is_not_delivered_twice(monkeypatch) -> None:  # noqa: ANN001
    hub, wire = _loopback_hub(monkeypatch)
    inbox = hub.subscribe()
    hub.broadcast_critical_event("Başlık", "ekonomi", 70, event_id=1)
    foreign = {**json.loads(wire[0]), "origin": "baska-surec"}
    wire.append(json.dumps(foreign))
    hub._redis_listener_loop()
    assert inbox.qsize() == 2, "biri kendi yayını, biri başka sürecinki"


def test_war_room_listens_to_the_event_that_is_sent(monkeypatch) -> None:  # noqa: ANN001
    hub, wire = _loopback_hub(monkeypatch)
    hub.broadcast_critical_event("Başlık", "ekonomi", 70)
    sent = json.loads(wire[0])["event_type"]
    assert f"addEventListener('{sent}'" in _war_room_js()


def test_prominent_event_is_announced_once(monkeypatch) -> None:  # noqa: ANN001
    cur = MagicMock()
    cur.fetchall.return_value = [
        {"id": 5, "title": "Olay", "category": "ekonomi", "salience_score": 66}
    ]
    conn = MagicMock()
    conn.cursor.return_value.__enter__.return_value = cur

    @contextmanager
    def _connection():  # noqa: ANN202
        yield conn

    seen: set[str] = set()

    def _set(key: str, *_a: object, **_k: object) -> bool:
        fresh = key not in seen
        seen.add(key)
        return fresh

    hub = MagicMock()
    monkeypatch.setattr("politikdesk.db.connection", _connection)
    monkeypatch.setattr("politikdesk.sre_metrics.get_redis_client", lambda: MagicMock(set=_set))
    monkeypatch.setattr(live_events, "hub", hub)
    assert tasks._announce_prominent([5]) == 1
    assert tasks._announce_prominent([5]) == 0
    hub.broadcast_critical_event.assert_called_once()
    monkeypatch.setenv("PD_LIVE_NOTIFICATIONS_ENABLED", "false")
    seen.clear()
    assert tasks._announce_prominent([5]) == 0


@pytest.mark.asyncio
async def test_feed_stream_without_redis_asks_for_a_slow_retry(monkeypatch) -> None:  # noqa: ANN001
    redis = MagicMock()

    async def _fail(*_a: object) -> None:
        raise ConnectionError("redis yok")

    async def _close() -> None:
        return None

    redis.pubsub.return_value.subscribe = _fail
    redis.aclose = _close
    monkeypatch.setattr("politikdesk.events_stream.aioredis.from_url", lambda *_a, **_k: redis)
    chunks = [c async for c in sse_event_stream(MagicMock())]
    assert len(chunks) == 1
    assert chunks[0].startswith("retry: 60000")


# -------------------------------------------------------- 80: gün sınırı
def test_today_follows_the_application_timezone(monkeypatch) -> None:  # noqa: ANN001
    class _Clock(datetime):
        @classmethod
        def now(cls, tz=None):  # noqa: ANN001, ANN206
            return datetime(2026, 12, 30, 22, 30, tzinfo=UTC).astimezone(tz)

    monkeypatch.setattr(turkce, "datetime", _Clock)
    assert turkce.today() == date(2026, 12, 31)


@pytest.mark.db
def test_database_days_are_istanbul_days(db_conn) -> None:  # noqa: ANN001
    from politikdesk.db import connection

    with connection() as conn, conn.cursor() as cur:
        cur.execute("SELECT '2026-12-30 22:30+00'::timestamptz::date AS d")
        row = cur.fetchone()
    assert row is not None
    assert row["d"] == date(2026, 12, 31)


@pytest.mark.db
def test_rollup_rejects_bad_days(db_conn) -> None:  # noqa: ANN001
    assert client.post("/admin/metrics/rollup?day=dun").status_code == 422
    assert client.post("/admin/metrics/rollup?day=2999-01-01").status_code == 422


# ------------------------------------------------------ 81-82: ortam ve imaj
def test_env_example_names_are_actually_read() -> None:
    """`SENTRY_DSN` örnekte duruyor ama hiçbir kod okumuyordu; hata izleme hiç açılmıyordu."""
    example = (ROOT / ".env.example").read_text(encoding="utf-8")
    code = "\n".join(
        p.read_text(encoding="utf-8")
        for folder in ("politikdesk", "scripts", "eval")
        for p in (ROOT / folder).rglob("*.py")
    ) + (ROOT / "docker-compose.yml").read_text(encoding="utf-8")
    settings = {f"PD_{name.upper()}" for name in Settings.model_fields}
    for name in re.findall(r"(?m)^([A-Z][A-Z0-9_]+)=", example):
        assert name in settings or name in code, name
    assert "PD_API_TOKEN=" in example
    assert _bool_env("PD_OLMAYAN_BAYRAK", default=True)


def test_image_installs_the_locked_versions() -> None:
    dockerfile = (ROOT / "Dockerfile").read_text(encoding="utf-8")
    assert "uv.lock" in dockerfile
    installs = re.findall(r"pip install (?!--upgrade)([^\n]*)", dockerfile)
    assert installs
    assert all("-c /tmp/kilit.txt" in i or "--no-deps" in i for i in installs)
