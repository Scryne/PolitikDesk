"""30 Aralık 2026 denetimi: bildirim, brifing gönderimi, iddia kuyruğu, DLQ ve göstergeler.

Telegram, webhook ve SMTP yolları YEREL sahte sunucularla uçtan uca sınanır: gerçek
HTTP/SMTP konuşulur, dışarı hiçbir istek çıkmaz.
"""

from __future__ import annotations

import json
import socketserver
import threading
from collections.abc import Iterator
from datetime import UTC, date, datetime
from http.server import BaseHTTPRequestHandler, HTTPServer
from typing import Any

import pytest

from politikdesk import dlq, sre_alerts, sre_metrics, telegram_notifier
from politikdesk.briefing import mailer
from politikdesk.config import Settings, get_settings
from politikdesk.db import advisory_lock, connection
from politikdesk.editorial import auto_draft
from politikdesk.llm.errors import BudgetExceeded, LLMHTTPError
from politikdesk.nlp import claims_pipeline as cp
from politikdesk.nlp.claims import ExtractedClaim, ExtractionResult

pytestmark = pytest.mark.db


class FakeHttp:
    """İstekleri kaydeden, sıradaki durum koduyla yanıtlayan yerel sunucu."""

    def __init__(self) -> None:
        self.requests: list[tuple[str, dict[str, Any]]] = []
        self.statuses: list[int] = []
        outer = self

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self) -> None:  # noqa: N802
                body = self.rfile.read(int(self.headers["Content-Length"]))
                outer.requests.append((self.path, json.loads(body)))
                status = outer.statuses.pop(0) if outer.statuses else 200
                self.send_response(status)
                self.end_headers()
                self.wfile.write(b'{"ok": true, "result": {"message_id": 7}}')

            def log_message(self, *_: object) -> None: ...

        self.server = HTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.server.server_port}"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()


@pytest.fixture
def fake_http() -> Iterator[FakeHttp]:
    fake = FakeHttp()
    yield fake
    fake.server.shutdown()
    fake.server.server_close()


@pytest.fixture
def telegram(fake_http: FakeHttp, monkeypatch: pytest.MonkeyPatch) -> Iterator[FakeHttp]:
    monkeypatch.setattr(telegram_notifier, "TELEGRAM_API_BASE", f"{fake_http.url}/bot")
    monkeypatch.setenv("PD_TELEGRAM_BOT_TOKEN", "111:sahte")
    monkeypatch.setenv("PD_TELEGRAM_CHAT_ID", "42")
    get_settings.cache_clear()
    yield fake_http
    get_settings.cache_clear()


@pytest.fixture
def event(db_conn) -> dict[str, Any]:  # noqa: ANN001
    """Kısmen teyitli tek iddiası olan, taslaksız bir olay ve iki makalesi."""
    with db_conn.cursor() as cur:
        cur.execute("SELECT id FROM sources ORDER BY id LIMIT 2")
        sources = [r["id"] for r in cur.fetchall()]
        cur.execute(
            """
            INSERT INTO events (title, vertical, category, salience_score, article_count,
                                first_reported_at, last_update_at)
            VALUES ('pytest denetim <olay>', 'macro_economy', 'ekonomi', 60, 1, now(), now())
            RETURNING id, title, salience_score, status, category
            """
        )
        row = dict(cur.fetchone())
        cur.execute(
            """
            INSERT INTO claims (event_id, claim_text, claim_type, evidence_status, status_reason)
            VALUES (%s, 'pytest iddia', 'fact', 'partially_corroborated', '{"rule": "R4"}'::jsonb)
            """,
            (row["id"],),
        )
        cur.execute(
            """
            INSERT INTO articles (source_id, canonical_url, title, content_hash, event_id, published_at)
            VALUES (%s, %s, 'pytest makale', %s, %s, now()) RETURNING id
            """,
            (sources[0], f"https://pytest.test/d/{row['id']}", f"pytest-d-{row['id']}", row["id"]),
        )
        row["article_id"] = cur.fetchone()["id"]
        row["sources"] = sources
    return row


def _draft_for(event_id: int, *, body: str = "Taslak <metni>", grounded: bool = True) -> int:
    with connection() as conn, conn.cursor() as cur:
        cur.execute(
            """
            INSERT INTO drafts (user_id, event_id, angle, body, cited_claim_ids, check_result,
                                prompt_version, is_grounded)
            VALUES (1, %s, 'inform', %s, '{}', '{}'::jsonb, 'pytest', %s) RETURNING id
            """,
            (event_id, body, grounded),
        )
        draft_id = int(cur.fetchone()["id"])
        conn.commit()
    return draft_id


def _notify_row(draft_id: int) -> dict[str, Any]:
    with connection() as conn, conn.cursor() as cur:
        cur.execute(
            "SELECT notified_at, notify_attempts, notify_error, notify_next_at > now() AS bekliyor "
            "FROM drafts WHERE id = %s",
            (draft_id,),
        )
        return dict(cur.fetchone())


def _run_auto(monkeypatch: pytest.MonkeyPatch, event: dict[str, Any], *, grounded: bool = True) -> dict:
    """Üretim sahte, geri kalan her şey (seçim, kayıt, HTTP) gerçek."""
    monkeypatch.setattr(auto_draft, "find_pending_auto_draft_events", lambda **_: [event])
    monkeypatch.setattr(auto_draft.service, "can_generate", lambda _id: {"allowed": True})

    def generate(**kwargs: Any) -> dict[str, Any]:
        body = "Taslak <metni>"
        draft_id = _draft_for(kwargs["event_id"], body=body, grounded=grounded)
        return {"draft_id": draft_id, "body": body, "is_grounded": grounded}

    monkeypatch.setattr(auto_draft.service, "generate_for_event", generate)
    return auto_draft.process_pending_auto_drafts()


def _last_draft(event_id: int) -> int:
    with connection() as conn, conn.cursor() as cur:
        cur.execute("SELECT max(id) AS id FROM drafts WHERE event_id = %s", (event_id,))
        return int(cur.fetchone()["id"])


# ── 12, 13: Telegram
def test_notification_reaches_telegram_escaped_and_measured(telegram, event, monkeypatch) -> None:  # noqa: ANN001
    result = _run_auto(monkeypatch, event)
    assert result["telegram_sent"] == 1

    path, payload = telegram.requests[0]
    assert path == "/bot111:sahte/sendMessage"
    text = payload["text"]
    assert "pytest denetim &lt;olay&gt;" in text
    assert "Taslak &lt;metni&gt;" in text
    assert "🟡 1 kısmen teyitli" in text
    assert "Doğrulandı" not in text and "DOĞRULANMIŞ" not in text
    assert _notify_row(_last_draft(event["id"]))["notified_at"] is not None


def test_failed_notification_is_retried_and_sent_once(telegram, event, monkeypatch) -> None:  # noqa: ANN001
    telegram.statuses = [429]
    assert _run_auto(monkeypatch, event)["telegram_sent"] == 0
    draft_id = _last_draft(event["id"])
    row = _notify_row(draft_id)
    assert row["notified_at"] is None
    assert row["notify_attempts"] == 1
    assert row["notify_error"]

    # Bekleme süresi dolmadan yeniden denenmez.
    assert row["bekliyor"]
    assert auto_draft.retry_pending_notifications() == 0

    with connection() as conn, conn.cursor() as cur:
        cur.execute("UPDATE drafts SET notify_next_at = now() - interval '1 second' WHERE id = %s", (draft_id,))
        conn.commit()
    assert auto_draft.retry_pending_notifications() == 1
    assert auto_draft.retry_pending_notifications() == 0
    assert len(telegram.requests) == 2
    assert _notify_row(draft_id)["notify_error"] is None


def test_ungrounded_draft_has_no_share_button(telegram, event, monkeypatch) -> None:  # noqa: ANN001
    _run_auto(monkeypatch, event, grounded=False)
    payload = telegram.requests[0][1]
    assert "DAYANAĞI DOĞRULANAMAYAN" in payload["text"]
    assert "intent/tweet" not in json.dumps(payload["reply_markup"])


def test_long_draft_stays_within_telegram_limits() -> None:
    text, markup = telegram_notifier.format_draft_telegram_message(
        {"id": 1, "title": "B" * 900, "salience_score": 5}, {"body": "ş" * 9000}, []
    )
    import html
    import re

    assert len(html.unescape(re.sub(r"<[^>]+>", "", text))) <= 4096
    assert all(len(b["url"]) < 2000 for row in markup["inline_keyboard"] for b in row)


# ── 11: eşzamanlılık
def test_auto_draft_runs_as_single_copy(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        auto_draft, "find_pending_auto_draft_events", lambda **_: pytest.fail("ikinci kopya koştu")
    )
    with advisory_lock("auto_draft") as first:
        assert first
        assert auto_draft.process_pending_auto_drafts()["status"] == "busy"
    with advisory_lock("auto_draft") as again:
        assert again, "kilit bırakılmadı"


def test_auto_draft_is_routed_to_the_llm_queue() -> None:
    from politikdesk.worker import app

    assert app.conf.task_routes["politikdesk.auto_generate_drafts"]["queue"] == "llm"


# ── 15: brifing
class _Smtp(socketserver.StreamRequestHandler):
    def handle(self) -> None:
        def say(line: str) -> None:
            self.wfile.write(line.encode() + b"\r\n")

        say("220 sahte")
        while line := self.rfile.readline():
            verb = line.split()[0].upper() if line.strip() else b""
            if verb == b"DATA":
                say("354 devam")
                data = b""
                while (chunk := self.rfile.readline()) != b".\r\n":
                    data += chunk
                reject = self.server.reject.pop(0) if self.server.reject else False  # type: ignore[attr-defined]
                if reject:
                    say("451 gecici hata")
                    continue
                self.server.mails.append(data)  # type: ignore[attr-defined]
                say("250 ok")
            elif verb == b"QUIT":
                say("221 hosca kal")
                return
            else:
                say("250 ok")


@pytest.fixture
def smtp() -> Iterator[Any]:
    server = socketserver.ThreadingTCPServer(("127.0.0.1", 0), _Smtp)
    server.mails, server.reject = [], []  # type: ignore[attr-defined]
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield server
    server.shutdown()
    server.server_close()


@pytest.fixture
def briefing(db_conn) -> int:  # noqa: ANN001
    with db_conn.cursor() as cur:
        cur.execute("DELETE FROM briefings WHERE briefing_date = '2031-01-01'")
        cur.execute(
            """
            INSERT INTO briefings (user_id, briefing_date, slot, body_html, body_text, open_token)
            VALUES (1, '2031-01-01', 'morning', '<p>merhaba</p>', 'merhaba', 'pytest-denetim')
            RETURNING id
            """
        )
        return int(cur.fetchone()["id"])


def _smtp_settings(server: Any) -> Settings:
    return Settings(
        env="test",
        smtp_host="127.0.0.1",
        smtp_port=server.server_address[1],
        smtp_from="masa@example.test",
        smtp_starttls=False,
    )


def test_briefing_is_sent_once_and_retry_after_error(smtp, briefing: int) -> None:  # noqa: ANN001
    settings = _smtp_settings(smtp)
    smtp.reject.append(True)
    first = mailer.send_briefing(briefing, settings=settings)
    assert not first.sent and first.error

    assert mailer.send_briefing(briefing, settings=settings).sent, "hata talebi bırakmalı"
    assert mailer.send_briefing(briefing, settings=settings).skipped_reason == "already_sent"
    assert len(smtp.mails) == 1
    assert b"merhaba" in smtp.mails[0]


def test_concurrent_briefing_send_is_claimed_by_one_worker(smtp, briefing: int) -> None:  # noqa: ANN001
    settings = _smtp_settings(smtp)
    results: list[mailer.SendResult] = []
    threads = [
        threading.Thread(target=lambda: results.append(mailer.send_briefing(briefing, settings=settings)))
        for _ in range(4)
    ]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert sum(r.sent for r in results) == 1
    assert len(smtp.mails) == 1


def test_failed_briefing_send_is_queued_for_retry(monkeypatch: pytest.MonkeyPatch) -> None:
    from politikdesk import tasks

    queued: list[dict[str, Any]] = []
    monkeypatch.setattr(
        "politikdesk.briefing.generator.generate",
        lambda slot: {"briefing_id": 5, "events": [], "unverified": []},
    )
    monkeypatch.setattr(
        "politikdesk.briefing.mailer.send_briefing", lambda _id: mailer.SendResult(False, error="451")
    )
    monkeypatch.setattr(tasks.send_briefing_email, "apply_async", lambda **kw: queued.append(kw))
    tasks.generate_briefing.apply(kwargs={"slot": "morning"})
    assert queued == [{"args": [5], "countdown": 300}]


def test_briefing_day_follows_local_clock() -> None:
    from politikdesk.briefing.generator import build_content

    # 31 Aralık 22:30 UTC = 1 Ocak 01:30 İstanbul
    content = build_content("morning", now=datetime(2026, 12, 31, 22, 30, tzinfo=UTC))
    assert content.briefing_date == date(2027, 1, 1)


# ── 17, 18, 19, 20: iddia kuyruğu
def _claim(text: str) -> ExtractedClaim:
    return ExtractedClaim(claim_text=text, claim_type="fact", quote_span=text)


def _extractor(monkeypatch: pytest.MonkeyPatch, fn: Any) -> list[str]:
    seen: list[str] = []

    def fake(**kwargs: Any) -> ExtractionResult:
        seen.append(kwargs["title"])
        return ExtractionResult(claims=fn(kwargs["title"]), rejected=[], model="sahte", prompt_version="t")

    monkeypatch.setattr(cp, "extract_claims", fake)
    return seen


def _pending(event_id: int) -> bool:
    return event_id in cp.pending_events(limit=100_000)


def test_late_article_is_extracted_even_if_published_earlier(event, monkeypatch) -> None:  # noqa: ANN001
    """Yayını eski, varışı yeni makale: `last_update_at` ilerlemez, olay yine sıraya girer."""
    from politikdesk.clustering.repository import _attach_article

    _extractor(monkeypatch, lambda title: [_claim(f"{title} rezerv artisi acikladi")])
    stats = cp.run(client=object(), event_ids=[event["id"]])
    assert stats.claims_saved == 1
    assert not _pending(event["id"])

    with connection() as conn, conn.cursor() as cur:
        cur.execute(
            """
            INSERT INTO articles (source_id, canonical_url, title, content_hash, published_at)
            VALUES (%s, %s, 'pytest gec gelen', %s, now() - interval '20 hours') RETURNING id
            """,
            (event["sources"][1], f"https://pytest.test/gec/{event['id']}", f"pytest-gec-{event['id']}"),
        )
        late = cur.fetchone()["id"]
        _attach_article(cur, event["id"], late, 0.95)
        conn.commit()
    assert _pending(event["id"])

    # Sağlayıcı arızası yeni makaleyi işlenmiş SAYMAZ.
    def down(_title: str) -> list[ExtractedClaim]:
        raise LLMHTTPError(503, "down")

    _extractor(monkeypatch, down)
    cp.run(client=object(), event_ids=[event["id"]])
    assert _pending(event["id"])

    _extractor(monkeypatch, lambda title: [_claim(f"{title} rezerv artisi acikladi")])
    cp.run(client=object(), event_ids=[event["id"]])
    assert not _pending(event["id"])


def test_article_arriving_during_extraction_is_not_marked_covered(event, monkeypatch) -> None:  # noqa: ANN001
    from politikdesk.clustering.repository import touch_articles_changed

    def arrive(title: str) -> list[ExtractedClaim]:
        with connection() as conn, conn.cursor() as cur:
            touch_articles_changed(cur, event["id"])
            conn.commit()
        return [_claim(title)]

    _extractor(monkeypatch, arrive)
    cp.run(client=object(), event_ids=[event["id"]])
    assert _pending(event["id"])


def test_budget_exhaustion_stops_the_round_without_burning_events(event, monkeypatch) -> None:  # noqa: ANN001
    def broke(_title: str) -> list[ExtractedClaim]:
        raise BudgetExceeded("gunluk", 1.0, 0.5)

    seen = _extractor(monkeypatch, broke)
    stats = cp.run(client=object(), event_ids=[event["id"], event["id"]])
    assert stats.as_dict()["budget_exceeded"] == 1
    assert len(seen) == 1
    with connection() as conn, conn.cursor() as cur:
        cur.execute("SELECT claims_attempted_at FROM events WHERE id = %s", (event["id"],))
        assert cur.fetchone()["claims_attempted_at"] is None


def test_reextract_keeps_old_claims_when_the_model_fails(event, monkeypatch) -> None:  # noqa: ANN001
    def down(_title: str) -> list[ExtractedClaim]:
        raise LLMHTTPError(503, "down")

    def texts() -> list[str]:
        with connection() as conn, conn.cursor() as cur:
            cur.execute("SELECT claim_text FROM claims WHERE event_id = %s", (event["id"],))
            return [r["claim_text"] for r in cur.fetchall()]

    _extractor(monkeypatch, down)
    cp.reextract([event["id"]], client=object())
    assert texts() == ["pytest iddia"]

    _extractor(monkeypatch, lambda _t: [_claim("pytest yeni surum")])
    cp.reextract([event["id"]], client=object())
    assert texts() == ["pytest yeni surum"]


# ── 37: DLQ
def test_dlq_entry_is_requeued_once_under_concurrency(monkeypatch: pytest.MonkeyPatch) -> None:
    from politikdesk.worker import app

    entry = dlq.record_dead_letter_task(task_id="pytest-yaris", task_name="politikdesk.ping")
    sent: list[str] = []
    gate = threading.Barrier(2, timeout=5)

    def send(name: str, **_: Any) -> None:
        sent.append(name)
        with __import__("contextlib").suppress(threading.BrokenBarrierError):
            gate.wait(0.5)

    monkeypatch.setattr(app, "send_task", send)
    results: list[bool] = []
    threads = [
        threading.Thread(target=lambda: results.append(dlq.requeue_dead_letter_task(entry))) for _ in range(2)
    ]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert sorted(results) == [False, True]
    assert len(sent) == 1
    assert dlq.discard_dead_letter_task(entry) is False  # artık beklemede değil
    assert dlq.discard_dead_letter_task(2_000_000_000) is False
    with connection() as conn, conn.cursor() as cur:
        cur.execute("DELETE FROM dead_letter_tasks WHERE id = %s", (entry,))
        conn.commit()


# ── 38: göstergeler
def test_unreadable_redis_is_an_alarm_not_an_empty_queue(monkeypatch: pytest.MonkeyPatch) -> None:
    class Down:
        def llen(self, _key: str) -> int:
            raise ConnectionError("redis yok")

    monkeypatch.setattr(sre_metrics, "get_redis_client", lambda: Down())
    snapshot = sre_metrics.get_sre_snapshot()
    assert not snapshot.queues.readable
    alerts = sre_metrics.evaluate_alert_rules(snapshot)
    assert any(a.source == "telemetry" and "görev kuyrukları" in a.detail for a in alerts)
    assert not any(a.source == "system" for a in alerts)

    from politikdesk.api.metrics_exporter import generate_prometheus_metrics

    assert 'politikdesk_queue_depth{queue="celery"} nan' in generate_prometheus_metrics()


@pytest.mark.parametrize(("status", "age", "healthy"), [("green", 2, True), ("amber", 18.5, True), ("red", 37, False), ("amber", None, False)])
def test_backup_alarm_matches_its_own_threshold(monkeypatch, status, age, healthy) -> None:  # noqa: ANN001
    from politikdesk.pipeline_health import StageReport

    reports = [
        StageReport(key, key, status, 0, age, 36, "", "heartbeat") for key in ("backup", "recovery_drill")
    ]
    monkeypatch.setattr("politikdesk.pipeline_health.stage_report", lambda: reports)
    assert sre_metrics.get_backup_dr_status().backup_healthy is healthy


# ── 39: alarm metni
def test_alert_text_is_escaped_and_delivered(fake_http: FakeHttp) -> None:
    detail = "<class 'ValueError'> & <b>"
    telegram = sre_alerts.format_telegram_payload("a<b", detail, "CRITICAL", "s", "")["text"]
    assert "&lt;class" in telegram and "<class" not in telegram
    slack = json.dumps(sre_alerts.format_slack_payload("a<b", detail, "CRITICAL", "s", ""))
    assert "<class" not in slack

    ok = sre_alerts.send_alert_notification("Denetim", detail, webhook_url=f"{fake_http.url}/kanca", force=True)
    assert ok
    assert fake_http.requests[0][1]["detail"] == detail
