"""Denetim 2026-12-30: dışa aktarım, karşılaştırma, ekranlar, işlem düğmeleri ve graf."""

from __future__ import annotations

import re
import xml.etree.ElementTree as ET
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from politikdesk.analysis.anomaly_alerts import MacroAnomalyAlert, deviation_text
from politikdesk.analysis.pipeline import open_anomalies
from politikdesk.api.main import app
from politikdesk.clustering.merger import resolve_review
from politikdesk.context.scheduler_match import match_pending
from politikdesk.editorial.infographics import generate_event_svg_card
from politikdesk.editorial.social_publisher import evaluate_social_safety_gate, format_x_thread
from politikdesk.political_memory import service as memory_service
from politikdesk.political_memory import shift_store
from politikdesk.political_memory.comparison import compare_actor_statements, get_tracked_actors
from politikdesk.political_memory.service import ActorMemory, MemoryEntry
from politikdesk.turkce import fold_search, like_pattern
from politikdesk.web import export_formats, promises_view, repository, war_room

client = TestClient(app, headers={"Origin": "http://testserver"})

EVENT = {"id": 7, "title": "Merkez Bankası faizi açıkladı", "salience_score": None}
CLAIMS = [
    {"claim_text": "Politika faizi değişmedi", "evidence_status": "single_source"},
    {"claim_text": "Karar oy birliğiyle alındı", "evidence_status": "bilinmeyen-durum"},
]
ARTICLES = [
    {"title": "A", "source_name": "Ajans", "independence_group": "g1"},
    {"title": "B", "source_name": "Ajans", "independence_group": "g1"},
]


# ------------------------------------------------- 46-48: dışa aktarılan metin
@pytest.mark.parametrize(
    "make",
    [
        export_formats.to_linkedin_brief,
        export_formats.to_instant_dispatch,
        export_formats.to_newsletter_markdown,
    ],
)
def test_exports_carry_each_claims_own_status(make) -> None:  # noqa: ANN001
    text = make(EVENT, CLAIMS, ARTICLES)
    assert "TEK KAYNAKLI" in text
    assert "DOĞRULANMAMIŞ" in text, "bilinmeyen durum olumluya düşmemeli"
    assert "2 haber · 1 yayın grubu" in text
    assert "bağımsız kaynak" not in text
    assert "doğrulanan" not in text.lower()


def test_short_posts_respect_platform_limits() -> None:
    long = [{"claim_text": "çok uzun iddia " * 60, "evidence_status": "single_source"}] * 6
    event = {**EVENT, "title": "uzun başlık " * 40, "salience_score": 60}
    assert all(len(t) <= 280 for t in export_formats.to_x_thread(event, long, ARTICLES))
    assert all(
        len(t) <= 280 for t in format_x_thread(event["title"], "giriş " * 80, long, event_id=1)
    )
    assert len(export_formats.to_bluesky_post(event, long, ARTICLES)) <= 300
    assert len(export_formats.to_mastodon_post(event, long, ARTICLES)) <= 500


def test_infographic_is_valid_svg_and_invents_nothing() -> None:
    svg = generate_event_svg_card({**EVENT, "title": 'İ "tırnak" & <etiket>'}, CLAIMS)
    ET.fromstring(svg)  # noqa: S314 — kendi ürettiğimiz metin
    assert "75" not in "".join(ET.fromstring(svg).itertext())  # noqa: S314
    assert "Birincil Veri Tabanı" not in svg


@pytest.mark.db
def test_omnichannel_for_missing_event_is_404(db_conn) -> None:  # noqa: ANN001
    assert client.get("/api/events/999999999/omnichannel").status_code == 404


def test_safety_gate_is_case_insensitive_in_turkish() -> None:
    for text in ("savaş başladı", "SAVAŞ BAŞLADI"):
        assert evaluate_social_safety_gate(text, evidence_status="strongly_corroborated").reasons
    assert not evaluate_social_safety_gate("Faiz kararı açıklandı").passed, (
        "durumu verilmeyen metin teyitli sayılmamalı"
    )


# ------------------------------------------------------- ortak örnek kayıtlar
@pytest.fixture
def desk(db_conn):  # noqa: ANN001, ANN201
    """Bir kaynak ve istenen olay/iddialar; bitince yalnız kendi kayıtlarını siler."""
    made = SimpleNamespace(events=[], claims=[], scheduled=[], series=[])
    with db_conn.cursor() as cur:
        cur.execute(
            "INSERT INTO sources (name, slug, tier, kind, access_method, tos_status) "
            "VALUES ('Ekran', 'pytest-ekran', 3, 'media', 'official_feed', 'allowed') RETURNING id"
        )
        made.source = cur.fetchone()["id"]
        cur.execute("SELECT id FROM publication_cycles WHERE status = 'active'")
        cycle = cur.fetchone()["id"]
    db_conn.commit()

    def event(title: str, *, hours: float = 0, article: str | None = None) -> int:
        with db_conn.cursor() as cur:
            cur.execute(
                "INSERT INTO events (title, vertical, first_reported_at, last_update_at, cycle_id, "
                "article_count, salience_score) VALUES (%s, 'macro_economy', "
                "now() - make_interval(mins => %s), now(), %s, 1, 40) RETURNING id",
                (title, int(hours * 60), cycle),
            )
            event_id = cur.fetchone()["id"]
            cur.execute(
                "INSERT INTO articles (source_id, canonical_url, title, content_hash, event_id, "
                "published_at) VALUES (%s, %s, %s, %s, %s, now())",
                (made.source, f"https://pytest.test/e/{event_id}", article or title,
                 f"ekran-{event_id}", event_id),
            )
        db_conn.commit()
        made.events.append(event_id)
        return event_id

    def claim(event_id: int, text: str, claim_type: str = "fact", speaker: str | None = None) -> int:
        with db_conn.cursor() as cur:
            cur.execute(
                "INSERT INTO claims (event_id, claim_text, claim_type, speaker, evidence_status, "
                "status_reason, claim_signature) VALUES (%s, %s, %s, %s, 'single_source', "
                "'{}', %s) RETURNING id",
                (event_id, text, claim_type, speaker, f"ekran-{event_id}-{text}"),
            )
            claim_id = cur.fetchone()["id"]
        db_conn.commit()
        made.claims.append(claim_id)
        return claim_id

    def relate(a: int, b: int, relation: str, status: str) -> None:
        with db_conn.cursor() as cur:
            cur.execute(
                "INSERT INTO event_relations (from_event_id, to_event_id, relation, similarity, "
                "status, created_by) VALUES (%s, %s, %s, 0.8, %s, 'system')",
                (a, b, relation, status),
            )
        db_conn.commit()

    made.event, made.claim, made.relate = event, claim, relate
    yield made
    db_conn.rollback()
    with db_conn.cursor() as cur:
        ids = made.events
        cur.execute("DELETE FROM scheduled_events WHERE id = ANY(%s)", (made.scheduled,))
        cur.execute(
            "DELETE FROM event_relations WHERE from_event_id = ANY(%s) OR to_event_id = ANY(%s)",
            (ids, ids),
        )
        cur.execute("DELETE FROM event_feedback WHERE event_id = ANY(%s)", (ids,))
        cur.execute("DELETE FROM claims WHERE event_id = ANY(%s)", (ids,))
        cur.execute("DELETE FROM articles WHERE source_id = %s", (made.source,))
        cur.execute("DELETE FROM events WHERE id = ANY(%s)", (ids,))
        for table in ("indicator_anomalies", "indicator_observations"):
            cur.execute(f"DELETE FROM {table} WHERE series_id = ANY(%s)", (made.series,))
        cur.execute("DELETE FROM indicator_series WHERE id = ANY(%s)", (made.series,))
        cur.execute("DELETE FROM sources WHERE id = %s", (made.source,))
    db_conn.commit()


# ----------------------------------------------------------- Türkçe arama
@pytest.mark.db
@pytest.mark.parametrize("text", ["İSTANBUL IŞIK", "Çığ düştü", "ŞİMŞEK", "TBMM %50_a"])
def test_sql_and_python_fold_the_same_way(db_conn, text: str) -> None:  # noqa: ANN001
    with db_conn.cursor() as cur:
        cur.execute("SELECT pd_fold(%s) AS f, pd_fold(%s) LIKE %s AS hit",
                    (text, f"ön {text} son", like_pattern(text)))
        row = cur.fetchone()
    assert row["f"] == fold_search(text)
    assert row["hit"]


@pytest.mark.db
def test_search_wildcards_are_literal(desk) -> None:  # noqa: ANN001
    desk.event("Yüzdesiz pytest başlığı")
    hit = desk.event("Oran %50 pytest başlığı")
    found = [r["id"] for r in repository.feed(1, query="%50 PYTEST BAŞLIĞI", limit=50)]
    assert found == [hit]


# ------------------------------------------------- 49: karşılaştırma ve atıf
def _entry(text: str, strength: str, day: str) -> MemoryEntry:
    return MemoryEntry(
        claim_id=1, event_id=1, event_title="Olay", claim_text=text, claim_type="attribution",
        speaker="Kişi", evidence_status="attribution_verified", first_reported_at=day,
        topic_tags=[], source_names=[], attribution_strength=strength,
    )


def test_comparison_gives_no_verdict_while_gate_is_closed(monkeypatch) -> None:  # noqa: ANN001
    memory = ActorMemory(actor_name="Kişi", total_claims=3)
    memory.attributions = [
        _entry("Faiz artışını kesinlikle destekliyoruz", "strong", "2023-01-01"),
        _entry("Faiz artışına karşıyız", "strong", "2026-01-01"),
        _entry("Faiz artışı reddediyoruz", "weak", "2026-02-01"),
    ]
    monkeypatch.setattr(
        "politikdesk.political_memory.comparison.get_actor_memory", lambda *_a, **_k: memory
    )
    monkeypatch.setattr(shift_store, "PUBLISH_GATE_OPEN", False)
    result = compare_actor_statements("Kişi", topic="faiz")
    assert not result.verdict_available
    assert not result.shift_detected
    assert result.consistency_score is None
    assert len(result.earlier_statements) == len(result.later_statements) == 1
    assert len(result.mentions) == 1, "sahibi belirsiz söz kişinin beyanı sayılmaz"


@pytest.mark.db
def test_tracked_actor_query_runs(desk) -> None:  # noqa: ANN001
    event = desk.event("Konuşma")
    desk.claim(event, "Söz", "attribution", "Pytest Konuşmacısı")
    assert "Pytest Konuşmacısı" in get_tracked_actors()


# ------------------------------------------------------- 50: vaat hükümleri
@pytest.mark.parametrize(
    ("relation", "status", "expected"),
    [
        ("fulfils", "verified", "fulfils"),
        ("fulfils", "supported", "possible"),
        ("fails", "inferred", "possible"),
        ("contradicts", "verified", "contradicts"),
        ("precedes", "verified", "pending"),
        (None, None, "pending"),
    ],
)
def test_promise_outcome_needs_a_verified_relation(relation, status, expected) -> None:  # noqa: ANN001
    promise = {"outcome_relation": relation, "relation_status": status}
    assert promises_view._outcome_key(promise) == expected
    badge = promises_view._outcome_badge(promise)
    assert ("doğrulanmadı" in badge) is (expected == "possible")


@pytest.mark.db
def test_actor_profile_counts_only_own_verified_promises(desk) -> None:  # noqa: ANN001
    actor = "Pytest Vekili"
    promise, law = desk.event(f"{actor} söz verdi", hours=48), desk.event("Kanun çıktı")
    desk.claim(promise, "Kanunu çıkaracağız", "promise", actor)
    desk.relate(promise, law, "fulfils", "supported")

    memory = memory_service.get_actor_memory(actor)
    assert [(p.relation_to_current, p.relation_status) for p in memory.promises] == [
        ("fulfils", "supported")
    ]
    page = client.get(f"/memory/{actor}").text
    assert "olası:" in page


# -------------------------------------------------- 51-52: takvim eşleştirme
def _schedule(db_conn, desk, title: str, institution: str | None, status: str, hours: int) -> int:  # noqa: ANN001
    with db_conn.cursor() as cur:
        cur.execute(
            "INSERT INTO scheduled_events (title, institution, expected_at, status, vertical) "
            "VALUES (%s, %s, %s, %s, 'macro_economy') RETURNING id",
            (title, institution, datetime.now(UTC) - timedelta(hours=hours), status),
        )
        desk.scheduled.append(cur.fetchone()["id"])
    db_conn.commit()
    return desk.scheduled[-1]


def _scheduled(db_conn, row_id: int) -> dict:  # noqa: ANN001
    with db_conn.cursor() as cur:
        cur.execute("SELECT status, linked_event_id FROM scheduled_events WHERE id = %s", (row_id,))
        row = cur.fetchone()
    db_conn.commit()
    return row


@pytest.mark.db
def test_schedule_links_only_the_matching_topic(db_conn, desk) -> None:  # noqa: ANN001
    desk.event("PYTESTKURUM bayram mesajı yayımladı")
    wrong = _schedule(db_conn, desk, "Konut Satış İstatistikleri", "PYTESTKURUM", "published", 1)
    match_pending()
    assert _scheduled(db_conn, wrong) == {"status": "published", "linked_event_id": None}

    right = desk.event("PYTESTKURUM konut satış istatistiklerini açıkladı")
    match_pending()
    assert _scheduled(db_conn, wrong) == {"status": "occurred", "linked_event_id": right}


@pytest.mark.db
def test_delayed_record_is_eventually_closed(db_conn, desk) -> None:  # noqa: ANN001
    row = _schedule(db_conn, desk, "Olmayan Pytest Bülteni", "PYTESTKURUM", "delayed", 60)
    match_pending()
    assert _scheduled(db_conn, row)["status"] == "cancelled"


@pytest.mark.db
def test_calendar_counts_real_statuses(db_conn, desk) -> None:  # noqa: ANN001
    _schedule(db_conn, desk, "Geciken Pytest Bülteni", "PYTESTKURUM", "delayed", 1)
    page = client.get("/admin/calendar").text
    assert "Geciken Pytest Bülteni" in page
    assert "PYTESTKURUM" in page
    assert re.search(r"Gecik", page)


# ------------------------------------------------------------- 53: anomali
def _alert(**kw) -> MacroAnomalyAlert:  # noqa: ANN003
    base = {
        "alert_id": "a", "series_key": "s", "series_label": "Seri", "current_value": 40.0,
        "previous_value": 37.0, "change_pct": 8.1, "severity": "high", "score": 3.4,
        "detected_at": "2026-12-30", "summary": "özet", "unit": "%", "method": "zscore",
    }
    return MacroAnomalyAlert(**{**base, **kw})


def test_anomaly_units_say_what_was_measured() -> None:
    assert _alert().change_text == "+3,00 puan", "oran serisinde fark puandır"
    assert _alert(unit="milyar").change_text == "%+8,10"
    assert _alert(previous_value=None).change_text == "—"
    assert deviation_text(3.4, "zscore") == "+3,40σ"
    assert "σ" not in deviation_text(10, "absolute_change")


@pytest.mark.db
def test_only_the_latest_period_is_an_open_anomaly(db_conn, desk) -> None:  # noqa: ANN001
    with db_conn.cursor() as cur:
        cur.execute(
            "SELECT column_name FROM information_schema.columns "
            "WHERE table_name = 'indicator_anomalies' AND is_nullable = 'NO' "
            "AND column_default IS NULL"
        )
        required = {r["column_name"] for r in cur.fetchall()}
        cur.execute(
            "INSERT INTO indicator_series (series_code, label, unit, metric, frequency, source_id) "
            "VALUES ('PYTEST.E', 'Pytest', '%%', 'pytest', 'monthly', %s) RETURNING id",
            (desk.source,),
        )
        series = cur.fetchone()["id"]
        desk.series.append(series)
        for period in ("2026-09", "2026-10"):
            cur.execute(
                "INSERT INTO indicator_observations (series_id, period, value) "
                "VALUES (%s, %s, 1) RETURNING id",
                (series, period),
            )
            observation = cur.fetchone()["id"]
            values = {
                "series_id": series, "period": period, "observed_value": 1, "expected_value": 0,
                "deviation": 1, "deviation_ratio": 4, "detection_method": "zscore",
                "threshold": 3, "baseline_size": 12, "baseline_window": "12",
                "signature": f"pytest-{period}", "severity": "high",
            }
            if "observation_id" in required:
                values["observation_id"] = observation
            cur.execute(
                f"INSERT INTO indicator_anomalies ({', '.join(values)}) "
                f"VALUES ({', '.join(['%s'] * len(values))})",
                list(values.values()),
            )
    db_conn.commit()
    found = [a["period"] for a in open_anomalies(200) if a["series_code"] == "PYTEST.E"]
    assert found == ["2026-10"]


# -------------------------------------------------- 57: okunamayan ≠ sıfır
def test_war_room_says_unreadable_instead_of_zero(monkeypatch) -> None:  # noqa: ANN001
    def _boom() -> None:
        raise RuntimeError("db")

    assert war_room._safe("x", _boom) is None
    assert war_room._count(None) == "—"
    assert war_room._count([]) == "0"
    assert "okunamadı" in war_room._claims_panel(None)


# --------------------------------------------------- 55-56: işlemler ve hata
@pytest.mark.db
def test_bad_input_is_a_client_error(db_conn) -> None:  # noqa: ANN001
    assert client.get("/api/feed/check-new?since=dun").status_code == 422
    body = {"feedback": "wrong_cluster", "note": "x"}
    response = client.post("/api/events/999999999/feedback", json=body)
    assert response.status_code in (404, 422)
    assert client.get("/api/accountability/search?limit=100000").status_code == 422


@pytest.mark.db
def test_review_decision_closes_the_users_flag(db_conn, desk) -> None:  # noqa: ANN001
    event = desk.event("İşaretlenen olay")
    with db_conn.cursor() as cur:
        cur.execute("INSERT INTO event_feedback (event_id, note) VALUES (%s, 'x')", (event,))
    db_conn.commit()
    resolve_review(event, "verified")
    with db_conn.cursor() as cur:
        cur.execute("SELECT resolved_at FROM event_feedback WHERE event_id = %s", (event,))
        assert cur.fetchone()["resolved_at"] is not None


def test_drain_reports_failed_stages(monkeypatch) -> None:  # noqa: ANN001
    def _drain(*, errors: list[str], **_kw: object) -> dict[str, int]:
        errors.append("Kümeleme")
        return {"embedded": 1}

    monkeypatch.setattr("scripts.drain_pipeline.drain_all", _drain)
    body = client.post("/admin/drain").json()
    assert body["status"] == "partial"
    assert body["errors"] == ["Kümeleme"]


ACTION_RE = re.compile(r'data-pd-(?:click|input|change)="([a-z0-9-]+)')
SCREENS = [
    "/feed", "/archive", "/promises", "/accountability", "/memory", "/graph", "/war-room",
    "/admin/", "/admin/calendar", "/admin/events", "/briefing", "/admin/metrics",
    "/admin/review", "/memory/compare", "/onboarding",
]


@pytest.mark.db
@pytest.mark.parametrize("path", SCREENS)
def test_every_action_button_has_a_handler(db_conn, path: str) -> None:  # noqa: ANN001
    """Düşen görev düğmeleri `data-action=` taşıyordu; hiçbir dinleyici onu okumaz."""
    response = client.get(path)
    assert response.status_code == 200
    html = response.text
    assert "data-action=" not in html
    for name in set(ACTION_RE.findall(html)):
        assert re.search(rf"pdAction\(\s*['\"]{re.escape(name)}['\"]", html), (path, name)


# ------------------------------------------------------------------ gündem
@pytest.mark.db
def test_feed_filters_react_to_change_not_click(db_conn) -> None:  # noqa: ANN001
    html = client.get("/feed").text
    for tag in re.findall(r"<select[^>]*>", html):
        assert "data-pd-click" not in tag, "açılır menüye dokunmak sayfayı götürmemeli"
    assert "'h3 a'" not in html, "kart başlığı `.h3` sınıfıdır"


@pytest.mark.db
def test_feed_filter_miss_is_not_an_empty_system(db_conn) -> None:  # noqa: ANN001
    html = client.get("/feed", params={"q": "zzz-pytest-yok"}).text
    assert "uyan olay yok" in html
    assert "zzz-pytest-yok" in html


@pytest.mark.db
def test_new_count_uses_arrival_time_not_publish_time(db_conn, desk) -> None:  # noqa: ANN001
    since = datetime.now(UTC).isoformat()
    desk.event("Üç saat önce yayımlanmış, şimdi toplanmış", hours=3)
    assert repository.count_new_events(since) == 1


# --------------------------------------------------------------------- graf
@pytest.mark.db
def test_graph_respects_the_publication_gate(monkeypatch, db_conn, desk) -> None:  # noqa: ANN001
    from politikdesk.web import graph_view

    a, b = desk.event("Graf önce", hours=5), desk.event("Graf sonra")
    desk.relate(a, b, "contradicts", "inferred")
    with db_conn.cursor() as cur:
        cur.execute(
            "SELECT count(*) AS n FROM information_schema.tables WHERE table_name='stance_shifts'"
        )
        assert cur.fetchone()["n"] == 1
    db_conn.commit()
    monkeypatch.setattr(shift_store, "PUBLISH_GATE_OPEN", False)
    data = graph_view.get_graph_data(limit_nodes=150)
    assert data["stats"]["shift_count"] == 0
    link = next(x for x in data["links"] if x["source"] == f"event:{a}")
    assert link["label"].endswith("(olası)")
    assert graph_view.get_graph_data(relation_type="reversal")["links"] == []


def test_graph_inspector_never_builds_markup_from_titles() -> None:
    from politikdesk.web.graph_view import _GRAPH_JS

    assert "innerHTML" not in _GRAPH_JS
