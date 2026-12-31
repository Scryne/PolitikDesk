"""Denetim 2026-12-30: işletim betikleri ölçmediği şeyi iddia etmez, arızayı yutmaz."""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from politikdesk.config import get_settings
from scripts import backup, watchdog
from scripts._rapor import verdict, write_report

ROOT = Path(__file__).resolve().parents[1]
REPORTS = sorted(
    [
        *(ROOT / "scripts").glob("generate_*.py"),
        ROOT / "scripts" / "db_forensic_audit.py",
        ROOT / "scripts" / "verify_all_101_sources_adapters.py",
    ]
)


@pytest.mark.parametrize("path", REPORTS, ids=lambda p: p.stem)
def test_report_verdicts_are_not_literals(path: Path) -> None:
    text = path.read_text(encoding="utf-8")
    assert not re.search(r"PASS|Mükemmel|Sıfır Hata|SATISFIED|CONFIRMED|%98\.4", text)
    assert "write_report(" in text, "rapor tarihli dosyaya yazılmalı"
    assert "arsiv" not in text, "arşivdeki tarihli kaydın üzerine yazılmaz"


def test_verdict_tells_unmeasured_apart() -> None:
    assert (verdict(True), verdict(False), verdict(None)) == ("geçti", "KALDI", "ölçülmedi")


def test_reports_do_not_overwrite(tmp_path, monkeypatch) -> None:  # noqa: ANN001
    monkeypatch.setattr("scripts._rapor.REPORT_DIR", tmp_path / "olcum")
    path = write_report("deneme", "içerik")
    assert re.fullmatch(r"deneme-\d{8}T\d{6}Z\.md", path.name)


def test_load_report_fails_when_requests_fail() -> None:
    from scripts.generate_phase26_load_soak_report import _tier_ok

    assert _tier_ok({"error_rate": 0.0, "p95": 5.0})
    assert not _tier_ok({"error_rate": 100.0, "p95": float("nan")})
    assert not _tier_ok({"error_rate": 0.0, "p95": float("nan")})


# ---------------------------------------------------------------- nöbetçi
@pytest.fixture
def _watch(tmp_path, monkeypatch):  # noqa: ANN001, ANN202
    log_file = tmp_path / "health.log"
    monkeypatch.setattr(watchdog, "log_path", lambda: log_file)
    monkeypatch.setattr(watchdog, "check_containers", lambda: ["pd-api: exited"])
    return log_file


def test_watchdog_prints_and_records_a_lost_alarm(_watch, monkeypatch, capsys) -> None:  # noqa: ANN001, PT019
    def _boom(**_kw: object) -> bool:
        raise RuntimeError("webhook yok")

    monkeypatch.setattr("politikdesk.sre_alerts.send_alert_notification", _boom)
    assert watchdog.run(quiet=True) == 1
    assert "pd-api: exited" in capsys.readouterr().out
    assert "Alarm gönderilemedi" in _watch.read_text(encoding="utf-8")


def test_watchdog_quiet_only_hides_good_news(_watch, monkeypatch, capsys) -> None:  # noqa: ANN001, PT019
    for name in ("check_containers", "check_api", "check_pipeline"):
        monkeypatch.setattr(watchdog, name, list)
    assert watchdog.run(quiet=True) == 0
    assert capsys.readouterr().out == ""
    assert watchdog.run(quiet=False) == 0
    assert "SAGLIKLI" in capsys.readouterr().out


# --------------------------------------------------------------- tatbikat
def test_drill_drops_its_database_when_restore_aborts(tmp_path, monkeypatch) -> None:  # noqa: ANN001
    dump = tmp_path / "x.dump"
    dump.write_bytes(b"x")
    sql: list[str] = []

    def _abort(*_a: object, **_k: object) -> bool:
        raise SystemExit("psql başarısız")

    monkeypatch.setattr(backup, "verify", lambda _p: True)
    monkeypatch.setattr(backup, "restore", _abort)
    monkeypatch.setattr(backup, "_psql", lambda q, **_k: sql.append(q))
    assert backup.drill(dump) is False
    assert any(q.startswith("DROP DATABASE") for q in sql)


# ------------------------------------------------------- iddia birleştirme
@pytest.mark.db
def test_two_duplicates_on_one_article_can_be_merged(db_conn) -> None:  # noqa: ANN001
    """Hayatta kalanın bağlı olmadığı makaleye iki mükerrer birden bağlıysa birleştirme düşerdi."""
    from scripts.backfill_claim_signatures import run

    with db_conn.cursor() as cur:
        cur.execute("SELECT id FROM sources ORDER BY id LIMIT 1")
        source = cur.fetchone()["id"]
        cur.execute(
            "INSERT INTO events (title, vertical, first_reported_at, last_update_at) "
            "VALUES ('Birleştirme denemesi', 'macro', now(), now()) RETURNING id"
        )
        event = cur.fetchone()["id"]
        cur.execute(
            "INSERT INTO articles (source_id, canonical_url, title, content_hash, event_id) "
            "VALUES (%s, 'https://ornek.test/b1', 'b1', 'b1', %s) "
            "RETURNING id",
            (source, event),
        )
        article = cur.fetchone()["id"]
        ids = []
        for _ in range(3):
            cur.execute(
                "INSERT INTO claims (event_id, claim_text, claim_type, evidence_status, status_reason) "
                "VALUES (%s, 'Politika faizi yüzde 40 oldu.', 'fact', 'unverified', '{}') RETURNING id",
                (event,),
            )
            ids.append(cur.fetchone()["id"])
        for claim in ids[1:]:
            cur.execute(
                "INSERT INTO evidence (claim_id, article_id, stance, extracted_by) "
                "VALUES (%s, %s, 'supports', 'test')",
                (claim, article),
            )
    db_conn.commit()
    try:
        assert run(apply=True)["merged_away"] == 2
        with db_conn.cursor() as cur:
            cur.execute("SELECT claim_id FROM evidence WHERE article_id = %s", (article,))
            assert [r["claim_id"] for r in cur.fetchall()] == [ids[0]]
    finally:
        with db_conn.cursor() as cur:
            cur.execute("DELETE FROM claims WHERE event_id = %s", (event,))
            cur.execute("DELETE FROM articles WHERE id = %s", (article,))
            cur.execute("DELETE FROM events WHERE id = %s", (event,))
        db_conn.commit()


def test_settings_timezone_reaches_the_pool() -> None:
    assert get_settings().timezone in (ROOT / ".env.example").read_text(encoding="utf-8")
