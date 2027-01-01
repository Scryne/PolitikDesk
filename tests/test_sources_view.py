"""Kaynak bakımı ekranı ve paylaşım kartının dürüstlüğü."""

from __future__ import annotations

from datetime import UTC, datetime

import psycopg
import pytest

from politikdesk.ingestion import repository
from politikdesk.web import sources_view
from politikdesk.web.api import render_evidence_card_svg

NOW = datetime(2027, 1, 2, 0, 20, tzinfo=UTC)


def _source(slug: str, status: str, **over: object) -> dict[str, object]:
    return {
        "slug": slug,
        "name": slug.title(),
        "tier": 3,
        "tos_status": "allowed",
        "is_active": True,
        "last_success_at": NOW,
        "hours_since_success": 1.0,
        "last_error": None,
        "articles_24h": 4,
        "status": status,
        **over,
    }


def _render(monkeypatch: pytest.MonkeyPatch, rows: list[dict[str, object]]) -> str:
    monkeypatch.setattr(repository, "health_report", lambda: rows)
    monkeypatch.setattr(repository, "list_sources", lambda **_: [])
    monkeypatch.setattr("politikdesk.admin.router._source_quality_card", lambda: "")
    return sources_view.sources_page()


def test_trouble_comes_first_and_is_counted(monkeypatch: pytest.MonkeyPatch) -> None:
    html = _render(
        monkeypatch,
        [_source("akan", "green"), _source("duran", "red", last_error="HTTP 503 <b>")],
    )
    assert "2 kaynaktan 1 tanesi akıyor." in html
    assert html.index("<b>Duran</b>") < html.index("<b>Akan</b>")
    assert "HTTP 503 &lt;b&gt;" in html


def test_every_permission_the_database_allows_is_offered(monkeypatch: pytest.MonkeyPatch) -> None:
    html = _render(monkeypatch, [_source("a", "blocked", tos_status="pending_review")])
    for value in ("allowed", "restricted", "forbidden", "pending_review"):
        assert f'<option value="{value}"' in html
    assert html.count(" selected>") == 1
    assert 'selected>Onay bekliyor' in html


def test_changes_ask_first(monkeypatch: pytest.MonkeyPatch) -> None:
    html = _render(monkeypatch, [_source("a", "green")])
    assert "window.pdAsk(ask) === null" in html
    assert "onclick=" not in html


def test_screen_never_grades_journalism(monkeypatch: pytest.MonkeyPatch) -> None:
    """Spec §8.5: katman yapısaldır; "güvenilirlik" sütunu açılamaz."""
    html = _render(monkeypatch, [_source("a", "green")]).lower()
    assert "güvenilir" not in html


def test_database_outage_is_not_an_empty_list(monkeypatch: pytest.MonkeyPatch) -> None:
    def down() -> list[dict[str, object]]:
        raise psycopg.OperationalError("yok")

    monkeypatch.setattr(repository, "health_report", down)
    with pytest.raises(psycopg.OperationalError):
        sources_view.sources_page()


def test_evidence_card_reports_what_it_leaves_out() -> None:
    claims = [{"claim_text": f"i{n}", "evidence_status": "single_source"} for n in range(6)]
    claims[5]["evidence_status"] = "contradicted"
    svg = render_evidence_card_svg({"id": 1, "title": "Olay"}, claims, [])
    assert "Burada olmayan 3 iddia var, 1 tanesi çelişkili" in svg
