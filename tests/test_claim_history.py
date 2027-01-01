"""Gün çizgisinin dayanağı: iddia durumunun zaman içindeki seyri.

Pazarlıksız iki davranış sınanır: seyri kanıt motorunun kendisi hesaplar (ikinci kural
yok) ve geçmiş kurulamıyorsa uydurulmaz, "bilinmiyor" denir.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from politikdesk.evidence import history, rules
from politikdesk.evidence.history import (
    UNKNOWN_EVIDENCE,
    UNKNOWN_VERSION,
    DatedEvidence,
    changes_since,
    claim_history,
    event_spans,
    event_tone,
)
from politikdesk.evidence.independence import EvidenceArticle
from politikdesk.evidence.rules import Claim, Evidence, compute_status

DAY = datetime(2027, 1, 12, 6, 0, tzinfo=UTC)


def _ev(n: int, hour: float, *, stance: str = "supports", tier: int = 3, recorded: float | None = None):  # noqa: ANN202
    article = EvidenceArticle(
        article_id=n, source_slug=f"yayin-{n}", tier=tier, kind="official" if tier == 1 else "media"
    )
    return DatedEvidence(
        evidence=Evidence(article, stance, "alıntı"),  # type: ignore[arg-type]
        published_at=DAY + timedelta(hours=hour),
        recorded_at=DAY + timedelta(hours=hour if recorded is None else recorded),
    )


def _history(evidence, *, status=None, reason=None, claim_type="fact"):  # noqa: ANN001, ANN202
    claim = Claim(1, "iddia", claim_type)
    now = compute_status(claim, [e.evidence for e in evidence])
    return claim_history(
        claim,
        evidence,
        event_id=9,
        created_at=DAY,
        stored_status=status or now.status,
        stored_reason=now.reason if reason is None else reason,
    )


def test_replay_uses_the_engine_at_every_moment() -> None:
    evidence = [_ev(1, 1), _ev(2, 2), _ev(3, 3, stance="contradicts"), _ev(4, 5, tier=1)]
    h = _history(evidence)
    assert h.known
    for hour in (1, 2, 3, 5):
        moment = DAY + timedelta(hours=hour)
        expected = compute_status(
            Claim(1, "iddia", "fact"), [e.evidence for e in evidence if e.published_at <= moment]
        )
        got = h.at(moment)
        assert got is not None and got.status == expected.status
    assert h.at(DAY) is None, "ilk kanıttan önce durum yoktur"


def test_rule_change_is_not_rewritten_as_history(monkeypatch) -> None:  # noqa: ANN001
    h = _history([_ev(1, 1)], reason={"engine_version": "evidence-engine@0.9", "rule": "R5"})
    assert h.unknown == UNKNOWN_VERSION
    assert h.spans == () and h.at(DAY + timedelta(hours=9)) is None


def test_missing_evidence_makes_the_past_unknown() -> None:
    """Kayıtlı durum iki yayıncı diyor, elde biri kaldıysa geçmiş kurulamaz."""
    both = [_ev(1, 1), _ev(2, 2)]
    reason = compute_status(Claim(1, "iddia", "fact"), [e.evidence for e in both]).reason
    h = claim_history(
        Claim(1, "iddia", "fact"),
        both[:1],
        event_id=9,
        created_at=DAY,
        stored_status="partially_corroborated",
        stored_reason=reason,
    )
    assert h.unknown == UNKNOWN_EVIDENCE
    # Durum tutsa bile sayım tutmuyorsa yine bilinmiyor.
    three = [*both, _ev(3, 3)]
    reason3 = compute_status(Claim(1, "iddia", "fact"), [e.evidence for e in three]).reason
    h2 = _history(both, status="partially_corroborated", reason=reason3)
    assert h2.unknown == UNKNOWN_EVIDENCE


def test_prediction_never_gains_status_over_time() -> None:
    h = _history([_ev(1, 1, tier=1), _ev(2, 2)], claim_type="prediction")
    assert {s.status for s in h.spans} == {"unverified"}


def test_last_visit_compares_what_the_screen_showed() -> None:
    """Dün yayımlanıp bugün toplanan kanıt dün ekranda yoktu."""
    h = _history([_ev(1, 1), _ev(2, 2, recorded=8)])
    visit = DAY + timedelta(hours=4)
    assert h.at(visit).status == "partially_corroborated"  # type: ignore[union-attr]
    assert h.shown_at(visit).status == "single_source"  # type: ignore[union-attr]
    changed, unknown = changes_since([h], visit)
    assert [(c.before, c.after) for c in changed] == [("single_source", "partially_corroborated")]
    assert unknown == 0


def test_unknown_claims_are_counted_not_silenced() -> None:
    h = _history([_ev(1, 1)], reason={"engine_version": "eski"})
    assert changes_since([h], DAY + timedelta(hours=4)) == ([], 1)
    assert event_spans([h, _history([_ev(2, 1)])]) is None


def test_event_tone_never_overstates() -> None:
    assert event_tone([]) == "unverified"
    assert event_tone(["strongly_corroborated", "contradicted"]) == "contradicted"
    assert event_tone(["strongly_corroborated", "partially_corroborated"]) == "partially_corroborated"
    assert event_tone(["strongly_corroborated"] * 2) == "strongly_corroborated"
    assert event_tone(["single_source", "unverified"]) == "single_source"


def test_history_owns_no_rule_of_its_own() -> None:
    assert history.compute_status is rules.compute_status


def test_olay_sayfasi_durumun_seyrini_yazar() -> None:
    from politikdesk.web.event import _status_path

    changed = _history([_ev(1, 1), _ev(2, 2)])
    row = _status_path(changed)
    assert "Durumun seyri" in row and " → " in row
    assert _status_path(_history([_ev(1, 1)])) == ""
    assert _status_path(None) == ""
