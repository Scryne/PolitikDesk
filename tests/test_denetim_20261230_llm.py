"""Denetim 2026-12-30: taslak yolu, gerçek HTTP ile sahte OpenAI uyumlu uca karşı."""

from __future__ import annotations

import json
import re
import threading
from collections.abc import Iterator
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any

import pytest

from politikdesk.editorial.generator import ANGLES
from politikdesk.llm import errors
from politikdesk.nlp.claims import CLAIM_TYPES

pytestmark = pytest.mark.db


def _allowed(cur: Any, name: str) -> set[str]:
    cur.execute("SELECT pg_get_constraintdef(oid) AS d FROM pg_constraint WHERE conname = %s", (name,))
    return set(re.findall(r"'([a-z_]+)'", cur.fetchone()["d"]))


def test_database_accepts_every_value_the_code_writes(db_conn) -> None:  # noqa: ANN001
    """"Hesap Sor" taslağı, model ücreti yazıldıktan sonra kısıta takılıp 500 veriyordu."""
    with db_conn.cursor() as cur:
        assert set(ANGLES) <= _allowed(cur, "drafts_angle_check")
        assert set(CLAIM_TYPES) <= _allowed(cur, "claims_claim_type_check")


class _FakeLLM(BaseHTTPRequestHandler):
    mode = "normal"
    calls = 0

    def log_message(self, *_a: object) -> None:
        """Test çıktısını kirletmesin."""

    def do_POST(self) -> None:  # noqa: N802
        type(self).calls += 1
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        prompt = body["messages"][1]["content"]
        claim_id = int(re.findall(r"\[C(\d+)\]", prompt)[0])
        text = re.findall(r"  İddia: (.+)", prompt)[0]
        if self.mode == "invented":
            text += " Oran yüzde 99,7 oldu."
        content = json.dumps({"body": text, "cited_claim_ids": [claim_id]})
        if self.mode == "garbage":
            content = "JSON veremem"
        status = 401 if self.mode == "denied" else 200
        answer = {
            "choices": [{"finish_reason": "stop", "message": {"content": content}}],
            "usage": {"prompt_tokens": 10, "completion_tokens": 5},
        }
        self.send_response(status)
        self.end_headers()
        self.wfile.write(json.dumps(answer).encode())


@pytest.fixture
def _event(db_conn) -> Iterator[int]:  # noqa: ANN001
    with db_conn.cursor() as cur:
        cur.execute("INSERT INTO users (email) VALUES ('llm@ornek.test') "
                    "ON CONFLICT (email) DO UPDATE SET email = EXCLUDED.email RETURNING id")
        cur.execute("SELECT id FROM sources ORDER BY id LIMIT 1")
        source = cur.fetchone()["id"]
        cur.execute(
            "INSERT INTO events (title, vertical, first_reported_at, last_update_at) "
            "VALUES ('Taslak denemesi', 'macro_economy', now(), now()) RETURNING id"
        )
        event = cur.fetchone()["id"]
        cur.execute(
            "INSERT INTO articles (source_id, canonical_url, title, content_hash, event_id) "
            "VALUES (%s, 'https://ornek.test/llm', 'llm', 'llm-test', %s) RETURNING id",
            (source, event),
        )
        article = cur.fetchone()["id"]
        cur.execute(
            "INSERT INTO claims (event_id, claim_text, claim_type, evidence_status, status_reason) "
            "VALUES (%s, 'Politika faizi yüzde 38 olarak açıklandı.', 'fact', "
            "'strongly_corroborated', '{\"rule\": \"R3\"}') RETURNING id",
            (event,),
        )
        claim = cur.fetchone()["id"]
        cur.execute(
            "INSERT INTO evidence (claim_id, article_id, stance, extracted_by, quote_span) "
            "VALUES (%s, %s, 'supports', 'test', 'Politika faizi yüzde 38 olarak açıklandı.')",
            (claim, article),
        )
    db_conn.commit()
    yield event
    with db_conn.cursor() as cur:
        cur.execute("DELETE FROM drafts WHERE event_id = %s", (event,))
        cur.execute("DELETE FROM claims WHERE event_id = %s", (event,))
        cur.execute("DELETE FROM articles WHERE event_id = %s", (event,))
        cur.execute("DELETE FROM events WHERE id = %s", (event,))
    db_conn.commit()


@pytest.fixture
def _llm(monkeypatch) -> Iterator[type[_FakeLLM]]:  # noqa: ANN001
    from politikdesk.config import get_settings

    server = ThreadingHTTPServer(("127.0.0.1", 0), _FakeLLM)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    monkeypatch.setenv("SAHTE_KEY", "sahte")
    for name, value in {
        "PROVIDER": "openai_compat",
        "BASE_URL": f"http://127.0.0.1:{server.server_port}/v1",
        "API_KEY_ENV": "SAHTE_KEY",
        "MODEL_GENERATION": "nvidia/nemotron-3-ultra-550b-a55b",
        "MODEL_EXTRACTION": "nvidia/nemotron-3-ultra-550b-a55b",
        "FALLBACK_ENABLED": "false",
    }.items():
        monkeypatch.setenv(f"PD_LLM_{name}", value)
    get_settings.cache_clear()
    _FakeLLM.mode, _FakeLLM.calls = "normal", 0
    yield _FakeLLM
    server.shutdown()
    get_settings.cache_clear()


def _post(event: int, angle: str = "inform") -> Any:
    from fastapi.testclient import TestClient

    from politikdesk.api.main import app

    client = TestClient(app, headers={"Origin": "http://testserver"})
    return client.post(f"/api/events/{event}/drafts", json={"angle": angle})


@pytest.mark.parametrize("angle", sorted(ANGLES))
def test_every_angle_reaches_the_database(_event, _llm, angle: str) -> None:  # noqa: ANN001, PT019
    response = _post(_event, angle)
    assert response.status_code == 201, response.text
    assert response.json()["grounding"]["ok"] is True


def test_invented_number_is_flagged_not_hidden(_event, _llm) -> None:  # noqa: ANN001, PT019
    _llm.mode = "invented"
    grounding = _post(_event).json()["grounding"]
    assert grounding["ok"] is False
    assert any("99,7" in json.dumps(i, ensure_ascii=False) for i in grounding["issues"])


@pytest.mark.parametrize(("mode", "hint"), [("garbage", "Yeniden dene"), ("denied", "Anahtarı")])
def test_provider_failures_are_readable(_event, _llm, mode: str, hint: str) -> None:  # noqa: ANN001, PT019
    _llm.mode = mode
    response = _post(_event)
    assert response.status_code == 502
    message = response.json()["detail"]["message"]
    assert hint in message
    assert "Error" not in message


def test_user_message_never_carries_the_provider_body() -> None:
    assert "gizli" not in errors.user_message(errors.LLMHTTPError(500, "gizli gövde"))
