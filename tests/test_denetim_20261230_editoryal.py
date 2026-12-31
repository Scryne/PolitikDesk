"""Denetim 2026-12-30: taslak, grounding, arşiv, maliyet ve sesli brifing."""

from __future__ import annotations

import json
from datetime import UTC, date, datetime
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from politikdesk.api.main import app
from politikdesk.briefing.audio_compiler import compile_audio_script
from politikdesk.briefing.generator import BriefingContent, BriefingEvent
from politikdesk.editorial import service
from politikdesk.editorial.checker import run_checks
from politikdesk.editorial.generator import GeneratedDraft, _fit
from politikdesk.editorial.grounding_check import check_draft
from politikdesk.editorial.guards import CheckBlocked, ClaimForGeneration, GroundingBlocked
from politikdesk.llm.client import LLMClient, _is_self_hosted
from politikdesk.llm.errors import LLMModelUnpriced
from politikdesk.llm.pricing import UnknownModelError, estimate_cost_usd
from politikdesk.web.ui import format as fmt


def _ok(draft: str, *claims: str, **kw: object) -> bool:
    return check_draft(draft, claim_texts=claims, **kw).ok  # type: ignore[arg-type]


# --------------------------------------------------------- 27: grounding
def test_magnitude_is_part_of_the_number() -> None:
    assert not _ok("Borç 5 milyar TL.", "Listede 5 banka var.")
    assert not _ok("Listede 5 banka var.", "Borç 5 milyar TL.")
    assert _ok("Borç 3,5 milyar TL.", "Borç 3.500.000.000 TL oldu.")
    value = {"metric": "x", "value": 14992.5, "unit": "milyar TL", "period": "2026-07"}
    assert _ok("Borç 14.992,5 milyar TL.", "Borç açıklandı.", normalized_values=[value])


def test_yearless_day_must_match_the_day() -> None:
    assert not _ok("Karar 12 ağustosta açıklandı.", "Karar 20 Ağustos 2026'da açıklandı.")
    assert _ok("Karar 20 ağustosta açıklandı.", "Karar 20 Ağustos 2026'da açıklandı.")
    assert _ok("Görüşme 12 ağustosta başladı.", "Görüşmeler 12-14 Ağustos 2026'da yapıldı.")


def test_number_inside_a_grounded_date_does_not_excuse_other_numbers() -> None:
    """"1", "12 Ağustos 2026" metninin alt dizesidir; bu onu kanıtlamaz."""
    assert not _ok("12 Ağustos 2026'da 1 kişi istifa etti.", "Karar 12 Ağustos 2026'da alındı.")


def test_quotes_are_checked_at_any_length_and_on_word_boundaries() -> None:
    long_quote = "uydurma söz " * 40
    assert not _ok(f"Bakan “{long_quote}” dedi.", "Bakan konuştu.")
    claims = ("Kurul faiz artışını durdurdu", "Enflasyon geriledi")
    assert not _ok("Kurul “faiz artışını durdurdu Enflasyon” dedi.", *claims)
    assert not _ok("Kurul “Kurul faiz artışını dur” dedi.", *claims)
    assert _ok("Metinde “faiz artışını durdurdu.” yazıyor.", *claims)


def test_body_is_never_cut_inside_a_number() -> None:
    fitted = _fit("Borç stoku toplam 14.992 milyar", 24)
    assert len(fitted) <= 24
    assert fitted == "Borç stoku toplam…"


# ----------------------------------------------------------- 26: kontrol
def _draft(body: str, cited: tuple[int, ...] = (1,)) -> GeneratedDraft:
    return GeneratedDraft("inform", body, cited, (), (), check_draft(body, claim_texts=()), "m", "p")


def _claim(text: str = "Şirket hakkında rapor yayımlandı.") -> ClaimForGeneration:
    link = {"canonical_url": "https://x.test/a", "source_name": "X", "quote_span": text}
    return ClaimForGeneration(1, text, "fact", "partially_corroborated", evidence=(link,))


def _item(report, key: str):  # noqa: ANN001, ANN202
    return next(i for i in report.items if i.key == key)


def test_imputation_check_fires_on_real_turkish() -> None:
    direct = run_checks(_draft("Yönetici rüşvet aldı ve kamuyu zarara uğrattı."), [_claim()])
    assert _item(direct, "imputation_language").severity == "warn"
    hedged = run_checks(_draft("Yöneticinin rüşvet aldığı öne sürüldü."), [_claim()])
    assert _item(hedged, "imputation_language").severity == "ok"


def test_uncited_draft_is_not_reported_as_sourced() -> None:
    report = run_checks(_draft("Rapor yayımlandı.", cited=()), [_claim()])
    assert _item(report, "source_link").severity == "error"
    assert _item(report, "single_source").severity == "error"


# ------------------------------------------- 40, 41, 42, 60: uçtan uca
class FakeLLM:
    def __init__(self, body: str, cited: list[int]) -> None:
        self.data = {"body": body, "cited_claim_ids": cited}

    def complete_json(self, **_: object) -> SimpleNamespace:
        return SimpleNamespace(data=self.data, model="sahte")


@pytest.fixture()
def event(db_conn):  # noqa: ANN001, ANN201
    with db_conn.cursor() as cur:
        cur.execute(
            "INSERT INTO sources (name, slug, tier, kind, access_method, tos_status) "
            "VALUES ('TCMB', 'pytest-edit', 1, 'official', 'official_feed', 'allowed') RETURNING id"
        )
        source = cur.fetchone()["id"]
        cur.execute(
            "INSERT INTO events (title, vertical, first_reported_at, last_update_at) "
            "VALUES ('Politika faizi', 'macro_economy', now(), now()) RETURNING id"
        )
        event_id = cur.fetchone()["id"]
        cur.execute(
            "INSERT INTO articles (source_id, canonical_url, title, content_hash, event_id) "
            "VALUES (%s, 'https://pytest.test/e', 't', 'e', %s) RETURNING id",
            (source, event_id),
        )
        article = cur.fetchone()["id"]
        cur.execute(
            "INSERT INTO claims (event_id, claim_text, claim_type, evidence_status, status_reason) "
            "VALUES (%s, 'Merkez Bankası politika faizini yüzde 37 seviyesinde sabit tuttu.', "
            "'fact', 'partially_corroborated', '{}') RETURNING id",
            (event_id,),
        )
        claim = cur.fetchone()["id"]
        cur.execute(
            "INSERT INTO evidence (claim_id, article_id, stance, quote_span, extracted_by) "
            "VALUES (%s, %s, 'supports', 'politika faizini yüzde 37', 'p')",
            (claim, article),
        )
    db_conn.commit()
    yield SimpleNamespace(id=event_id, claim=claim, conn=db_conn)
    db_conn.rollback()
    with db_conn.cursor() as cur:
        cur.execute("DELETE FROM drafts WHERE event_id = %s", (event_id,))
        cur.execute("DELETE FROM claims WHERE event_id = %s", (event_id,))
        cur.execute("DELETE FROM articles WHERE source_id = %s", (source,))
        cur.execute("DELETE FROM events WHERE id = %s", (event_id,))
        cur.execute("DELETE FROM sources WHERE id = %s", (source,))
    db_conn.commit()


GOOD = "Merkez Bankası politika faizini yüzde 37 seviyesinde sabit tuttu."


def _generate(event, body: str = GOOD, cited: list[int] | None = None) -> dict:  # noqa: ANN001
    return service.generate_for_event(
        event_id=event.id,
        angle="inform",
        user_id=1,
        client=FakeLLM(body, cited if cited is not None else [event.claim]),
    )


@pytest.mark.db
def test_edited_text_is_checked_again_before_it_can_be_published(event) -> None:  # noqa: ANN001
    payload = _generate(event)
    draft_id = payload["draft_id"]
    assert payload["is_grounded"] is True  # bildirim bu anahtarı okuyor

    # Kabul düğmesiyle uydurma sayı sokulamaz.
    with pytest.raises(GroundingBlocked, match="45"):
        service.apply_action(
            draft_id=draft_id, action="accepted", final_body=GOOD.replace("37", "45")
        )
    # Düzenleme kaydedilir ama yayın köprüsüne çıkmaz.
    saved = service.apply_action(
        draft_id=draft_id, action="edited", final_body=GOOD.replace("37", "45")
    )
    assert saved["is_grounded"] is False
    with pytest.raises(GroundingBlocked):
        service.publish_payload(draft_id)
    page = TestClient(app).get(f"/draft/{draft_id}").text
    assert "Bu metin yayımlanamaz" in page
    assert '<textarea id="body" maxlength' in page  # düzeltme alanı açık

    # Elle düzeltilince yol açılır; üretimin kendi kaydı değişmez.
    service.apply_action(
        draft_id=draft_id, action="edited", final_body=GOOD.replace("tuttu", "bıraktı")
    )
    assert "b%C4%B1rakt%C4%B1" in service.publish_payload(draft_id)["web_intent_url"]
    with event.conn.cursor() as cur:
        cur.execute("SELECT is_grounded, final_is_grounded FROM drafts WHERE id = %s", (draft_id,))
        assert dict(cur.fetchone()) == {"is_grounded": True, "final_is_grounded": True}


@pytest.mark.db
def test_ungrounded_draft_can_be_repaired_by_hand(event) -> None:  # noqa: ANN001
    draft_id = _generate(event, GOOD.replace("37", "45"))["draft_id"]
    with pytest.raises(GroundingBlocked):
        service.apply_action(draft_id=draft_id, action="accepted")
    service.apply_action(draft_id=draft_id, action="accepted", final_body=GOOD)
    assert service.publish_payload(draft_id)["text"] == GOOD


@pytest.mark.db
def test_blocking_check_needs_explicit_override(event) -> None:  # noqa: ANN001
    body = f"{GOOD} Kentte ulaşım tarifesi gelecek haftadan itibaren 37 lira."
    draft_id = _generate(event, body)["draft_id"]
    with pytest.raises(CheckBlocked):
        service.apply_action(draft_id=draft_id, action="accepted")
    client = TestClient(app)
    blocked = client.get(f"/api/drafts/{draft_id}/publish")
    assert blocked.status_code == 409
    assert blocked.json()["detail"]["reason"] == "check_blocking"
    accept = {"action": "accepted", "override": True}
    assert client.post(f"/api/drafts/{draft_id}/action", json=accept).status_code == 200
    assert client.get(f"/api/drafts/{draft_id}/publish").status_code == 200


@pytest.mark.db
def test_invented_claim_id_makes_the_draft_unusable(event) -> None:  # noqa: ANN001
    payload = _generate(event, cited=[987654321])
    assert payload["is_grounded"] is False
    with pytest.raises(GroundingBlocked):
        service.publish_payload(payload["draft_id"])


@pytest.mark.db
def test_accepting_writes_the_evidence_archive(event) -> None:  # noqa: ANN001
    draft_id = _generate(event)["draft_id"]
    client = TestClient(app)
    assert draft_id not in {r["draft_id"] for r in client.get("/api/archive").json()}
    service.apply_action(draft_id=draft_id, action="accepted")
    with event.conn.cursor() as cur:
        cur.execute(
            "SELECT payload FROM audit_log WHERE action = 'draft_archived' AND target = %s",
            (f"drafts/{draft_id}",),
        )
        payload = cur.fetchone()["payload"]
    assert payload["evidence_trail"][0]["article_url"] == "https://pytest.test/e"
    assert payload["metadata"]["model"] == "sahte"
    assert draft_id in {r["draft_id"] for r in client.get("/api/archive").json()}


# ----------------------------------------------------------- 44: maliyet
def test_paid_api_models_are_never_free_by_name() -> None:
    for model in ("deepseek-chat", "mistral-large-latest", "qwen-max", "x/llama-9-instruct"):
        with pytest.raises(UnknownModelError):
            estimate_cost_usd(model, input_tokens=1)
        assert estimate_cost_usd(model, input_tokens=1, self_hosted=True) == 0.0
    assert estimate_cost_usd("qwen2.5:32b", input_tokens=1) == 0.0


def test_self_hosted_is_decided_by_host() -> None:
    assert _is_self_hosted("http://127.0.0.1:11434/v1")
    assert _is_self_hosted("http://192.168.1.5:8000/v1")
    assert not _is_self_hosted("https://localhost.evil.example/v1")
    assert not _is_self_hosted("https://api.deepseek.com/v1")


def test_unpriced_model_stops_before_the_call() -> None:
    calls: list[int] = []
    backend = SimpleNamespace(complete_json=lambda **_: calls.append(1))
    guard = SimpleNamespace(check=lambda: None, record=lambda _: None)
    with pytest.raises(LLMModelUnpriced, match="pricing.py"):
        LLMClient(backend=backend, guard=guard).complete_json(  # type: ignore[arg-type]
            purpose="t", system="s", user="u", schema={}, model="deepseek-chat"
        )
    assert calls == []


# ------------------------------------------------------ 43: sesli brifing
def _narration(status: str) -> str:
    event = BriefingEvent(1, "Bütçe", 50, "developing", 3, 2, 2, False, "İddia.", status)
    return compile_audio_script(
        BriefingContent(date(2026, 8, 25), "morning", [event])
    ).full_narration


def test_audio_script_is_turkish_and_honest() -> None:
    text = _narration("contradicted")
    assert "25 Ağustos 2026" in text
    assert "GİRİŞ VE SELAMLAMA" in text
    assert "çelişiyor" in text
    assert "tek kaynağa" in _narration("single_source")
    assert "teyit edildi" not in _narration("unverified")


# ------------------------------------------------------ 61: saat dilimi
def test_ui_times_are_in_the_users_timezone() -> None:
    moment = datetime(2026, 8, 25, 22, 30, tzinfo=UTC)
    assert fmt.date_time(moment) == "26 Ağu 01:30"
    assert fmt.full_date(moment.isoformat()) == "26 Ağu 2026"
    assert fmt.date_time(datetime(2026, 8, 25, 22, 30)) == "25 Ağu 22:30"
    assert json.dumps(fmt.precise(moment))


@pytest.mark.db
def test_rejected_draft_has_no_publish_link_until_it_is_accepted(event) -> None:  # noqa: ANN001
    draft_id = _generate(event)["draft_id"]
    service.apply_action(draft_id=draft_id, action="rejected")
    with pytest.raises(GroundingBlocked, match="reddedildi"):
        service.publish_payload(draft_id)
    page = TestClient(app).get(f"/draft/{draft_id}").text
    assert "Bu taslak reddedildi" in page
    assert "<b>Yayımlanabilir.</b>" not in page
    service.apply_action(draft_id=draft_id, action="accepted")
    assert service.publish_payload(draft_id)["text"] == GOOD
