"""Denetim 2026-12-30: tarayıcı turunda bulunan işlev hataları."""

from __future__ import annotations

from collections.abc import Iterator

import pytest

pytestmark = pytest.mark.db


@pytest.fixture
def _chain(db_conn) -> Iterator[list[int]]:  # noqa: ANN001
    """İki kez birleştirilmiş olay (a → b → c) ve reddedilmiş bir olay."""
    ids: list[int] = []
    with db_conn.cursor() as cur:
        for title in ("a", "b", "c", "red"):
            cur.execute(
                "INSERT INTO events (title, vertical, first_reported_at, last_update_at) "
                "VALUES (%s, 'macro_economy', now(), now()) RETURNING id",
                (f"Yönlendirme {title}",),
            )
            ids.append(cur.fetchone()["id"])
        cur.execute("UPDATE events SET merged_into_id = %s WHERE id = %s", (ids[1], ids[0]))
        cur.execute("UPDATE events SET merged_into_id = %s WHERE id = %s", (ids[2], ids[1]))
        cur.execute("UPDATE events SET review_flag = 'rejected' WHERE id = %s", (ids[3],))
    db_conn.commit()
    yield ids
    with db_conn.cursor() as cur:
        for event_id in ids:
            cur.execute("DELETE FROM events WHERE id = %s", (event_id,))
    db_conn.commit()


def _get(path: str):  # noqa: ANN202
    from fastapi.testclient import TestClient

    from politikdesk.api.main import app

    return TestClient(app).get(path, headers={"Accept": "text/html"}, follow_redirects=False)


def test_old_link_of_a_merged_event_leads_to_the_survivor(_chain) -> None:  # noqa: ANN001, PT019
    response = _get(f"/event/{_chain[0]}")
    assert response.status_code == 307
    assert response.headers["location"] == f"/event/{_chain[2]}"


def test_rejected_event_page_says_why(_chain) -> None:  # noqa: ANN001, PT019
    response = _get(f"/event/{_chain[3]}")
    assert response.status_code == 404
    assert "kümeleme denetiminde reddedildi" in response.text
    assert response.text.count("<h1") == 1


def test_in_app_briefing_preview_does_not_count_as_an_open() -> None:
    from politikdesk.web.briefing import _without_open_pixel

    body = '<p>Metin</p><img src="http://x/briefing/open/abc.gif" width="1"><img src="/logo.png">'
    assert _without_open_pixel(body) == '<p>Metin</p><img src="/logo.png">'
