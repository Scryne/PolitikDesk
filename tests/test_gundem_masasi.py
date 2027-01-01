"""Gündem masası: sağdaki ayrıntı, alttaki kutular, menü özeti."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient

from politikdesk.api.main import app
from politikdesk.sre_metrics import _crontab_text
from politikdesk.web import feed_detail, feed_side, repository

client = TestClient(app)
START = datetime(2027, 1, 1, 9, 0, tzinfo=UTC)


def _row(**over: object) -> dict[str, object]:
    return {
        "id": 7,
        "title": "Başlık <b>",
        "summary": None,
        "status": "developing",
        "category": "ekonomi",
        "region": "turkiye",
        "global_salience": 50,
        "personal_salience": 4,
        "displayed_salience": 54,
        "salience_breakdown": {"components": {"velocity": 3}},
        "first_reported_at": START,
        "claim_count": 1,
        "evidence_count": 1,
        **over,
    }


def _claim(status: str, **over: object) -> dict[str, object]:
    return {"id": 1, "claim_text": f"iddia {status}", "evidence_status": status, **over}


def test_detail_separates_known_from_open_and_disputed() -> None:
    html = feed_detail.detail_body(
        _row(),
        {
            "claims": [
                _claim("strongly_corroborated"),
                _claim("single_source"),
                _claim("contradicted"),
            ],
            "articles": [],
        },
    )
    disputed = html.index("Kaynaklar burada ayrılıyor")
    known = html.index("Teyitli bilgiler")
    still_open = html.index("Henüz kesin değil")
    assert disputed < html.index("iddia contradicted") < known
    assert known < html.index("iddia strongly_corroborated") < still_open
    assert still_open < html.index("iddia single_source")
    assert "Başlık &lt;b&gt;" in html and "Başlık <b>" not in html
    assert "doğruluk skoru değildir" in html


def test_detail_without_evidence_offers_no_draft() -> None:
    html = feed_detail.detail_body(
        _row(claim_count=0, evidence_count=0), {"claims": [], "articles": []}
    )
    assert "quick-draft" not in html
    assert "Yeterli kanıt oluşmadan" in html


def test_spread_needs_a_real_course() -> None:
    """Birkaç dakikada gelen haberlerden grafik çıkmaz; sayılar toplamı tutar."""
    assert feed_detail.spread([START + timedelta(minutes=i) for i in range(6)]) == ""
    assert feed_detail.spread([START, START + timedelta(hours=5)]) == ""
    html = feed_detail.spread([START + timedelta(hours=i) for i in range(6)])
    assert html.count("<b>1</b>") == 6


def test_unreadable_box_says_so(monkeypatch: pytest.MonkeyPatch) -> None:
    def down(**_: object) -> list[dict[str, object]]:
        raise RuntimeError("yok")

    monkeypatch.setattr(repository, "article_volume", down)
    monkeypatch.setattr(repository, "topic_counts", lambda **_: [])
    html = feed_side.side_panels()
    assert html.count("Bu kutu okunamadı") >= 1
    assert "haber toplanmadı" not in html
    assert "konu etiketi alan haber yok" in html


def test_unknown_event_detail_is_404() -> None:
    assert client.get("/feed/detail/999999999").status_code == 404


def test_nav_summary_counts() -> None:
    body = client.get("/api/nav-summary").json()
    assert set(body["counts"]) == {"review", "expected"}
    assert body["sources"]["working"] <= body["sources"]["total"]


def test_schedule_reads_as_a_clock() -> None:
    from celery.schedules import crontab

    assert _crontab_text(crontab(hour="6,21", minute=10)) == "her gün 06:10 ve 21:10"
    assert _crontab_text(crontab(minute=40)) == "her saat, 40. dakikada"
    assert "crontab" in _crontab_text(crontab(hour=3, minute=0, day_of_week=1))


def test_ruled_accepts_tone_names() -> None:
    """Kanıta bağlı arşiv kaydı "doğrulanmamış" işaretiyle çiziliyordu."""
    from politikdesk.web.ui import ruled

    assert 'class="ruled strong ' in ruled("strong", "x")
    assert 'class="ruled strong ' in ruled("strongly_corroborated", "x")
    assert 'class="ruled unverified ' in ruled("bilinmeyen", "x")


def test_karsilastirma_secim_kutularinin_etiketi_bagli() -> None:
    """Etiket kutuya `for` ile bağlı değilse ekran okuyucu kutuyu adsız okur."""
    from pathlib import Path

    from politikdesk.web import comparison_view

    source = Path(comparison_view.__file__).read_text(encoding="utf-8")
    for name in ("actor", "topic", "year"):
        assert f'for="compare-{name}"' in source
        assert f'id="compare-{name}" name="{name}"' in source
