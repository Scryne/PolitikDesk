"""Denetim 2026-12-30: kanıt, iddia ve kümeleme hatalarını yakalayan testler."""

from __future__ import annotations

import json

import pytest

from politikdesk.clustering.merger import merge_events, split_event, undo_merge, undo_split
from politikdesk.clustering.numeric_guard import extract_numbers, find_conflicts
from politikdesk.evidence.blindspot import analyze_event_coverage
from politikdesk.evidence.explain import explain
from politikdesk.evidence.independence import EvidenceArticle, independent_count
from politikdesk.evidence.rules import Claim, Evidence, compute_status
from politikdesk.nlp.claims import ExtractedClaim, canonical_quantity, claim_signature
from politikdesk.nlp.cross_source_matcher import are_claims_equivalent


def _number(value: object, unit: str = "%", metric: str = "tufe_annual") -> ExtractedClaim:
    return ExtractedClaim(
        "x", "number", "x", {"metric": metric, "value": value, "unit": unit, "period": "2026-07"}
    )


def _fact(text: str, kind: str = "fact") -> ExtractedClaim:
    return ExtractedClaim(text, kind, text)


# ------------------------------------------------------------ 21: imza
def test_signature_ignores_number_formatting() -> None:
    assert claim_signature(_number(37)) == claim_signature(_number(37.0))
    assert canonical_quantity(1.78, "yüzde") == canonical_quantity("1.780", "%")
    assert canonical_quantity(5, "milyar TL") == canonical_quantity(5000, "milyon Türk Lirası")


def test_signature_separates_units() -> None:
    assert claim_signature(_number(37, "%")) != claim_signature(_number(37, "TL"))
    assert not are_claims_equivalent(_number(37, "%"), _number(37, "TL"))
    assert canonical_quantity(5, "TL") != canonical_quantity(5, "USD")


# ------------------------------------------------------- 59: eşleştirici
def test_matcher_sees_negation_in_real_turkish() -> None:
    assert not are_claims_equivalent(
        _fact("İhracat temmuz ayında arttı."), _fact("İhracat temmuz ayında artmadı.")
    )


def test_matcher_never_merges_different_numbers_or_speakers() -> None:
    assert not are_claims_equivalent(
        _fact("Asgari ücret 28.000 TL oldu."), _fact("Asgari ücret 30.000 TL oldu.")
    )
    assert not are_claims_equivalent(
        _fact("Mehmet Şimşek enflasyonun düşeceğini söyledi.", "attribution"),
        _fact("Fatih Karahan enflasyonun düşeceğini söyledi.", "attribution"),
    )


def test_matcher_resolves_institution_alias_with_accents() -> None:
    assert are_claims_equivalent(
        _fact("TCMB politika faizini yüzde 37 seviyesinde sabit tuttu."),
        _fact("Merkez Bankası politika faizini yüzde 37 düzeyinde sabit bıraktı."),
    )


# ---------------------------------------------------- 23: bağımsız sayım
_TEXTS = "birinci ikinci üçüncü dördüncü beşinci altıncı yedinci sekizinci dokuzuncu onuncu on bir"


def _article(aid: int, slug: str, **kw: object) -> EvidenceArticle:
    base: dict[str, object] = {"tier": 3, "kind": "media", "text": _TEXTS * 3}
    return EvidenceArticle(article_id=aid, source_slug=slug, **{**base, **kw})  # type: ignore[arg-type]


def test_copy_chain_counts_once(monkeypatch: pytest.MonkeyPatch) -> None:
    """A≈B ve B≈C iken A≉C olsa da üçü tek sestir."""
    from politikdesk.evidence import independence

    pairs = {frozenset((1, 2)), frozenset((2, 3))}
    monkeypatch.setattr(
        independence, "is_copy_paste", lambda a, b: frozenset((a.article_id, b.article_id)) in pairs
    )
    assert independent_count([_article(1, "a"), _article(2, "b"), _article(3, "c")]) == 1
    # Kopyanın özgünü bir yayın grubundaysa kopya o gruba yazılır.
    grouped = [_article(1, "a", independence_group="media-a"), _article(2, "b")]
    assert independent_count(grouped) == 1
    # İki ayrı yayın grubu, metin benzese de birbirine katılmaz (Spec §8.2 k.1).
    owned = [_article(i, s, independence_group=f"g{i}") for i, s in ((1, "a"), (2, "b"))]
    assert independent_count(owned) == 2


# ------------------------------------------------------ 24: açıklama
def test_r4_explanation_does_not_deny_an_existing_primary_source() -> None:
    evidence = [
        Evidence(_article(1, "tcmb", tier=1, kind="official"), "supports"),
        Evidence(_article(2, "dunya"), "supports"),
    ]
    result = compute_status(Claim(1, "x", "fact"), evidence)
    assert result.rule == "R4"
    assert result.reason["corroborating_count"] == 2
    sentence = explain(result.status, result.reason)["sentence"]
    assert "birincil kaynak yok" not in sentence
    assert "Birincil kaynak dahil 2" in sentence


# -------------------------------------------------------- 25: kapsam
def _src(slug: str, tier: int, group: str) -> dict[str, object]:
    return {"slug": slug, "source_slug": slug, "tier": tier, "independence_group": group}


REGISTRY = [
    _src("tcmb", 1, "official-tcmb"),
    _src("hazine", 1, "official-hazine"),
    _src("aa-ekonomi", 2, "wire-aa"),
    _src("aa-politika", 2, "wire-aa"),
    _src("t24-politika", 3, "media-t24"),
    _src("diken-siyaset", 3, "media-diken"),
]


def test_coverage_uses_registered_tiers_and_groups() -> None:
    report = analyze_event_coverage(1, [REGISTRY[4], REGISTRY[5]], REGISTRY)
    assert report.tier_breakdown.tier3_independent == 2  # eskiden hepsi T2 sayılıyordu
    assert report.severity == "independent_only"
    assert report.total_sources_count == 5  # iki AA akışı tek grup

    same_group = analyze_event_coverage(1, [REGISTRY[2], REGISTRY[3]], REGISTRY)
    assert same_group.severity == "single_source"


def test_official_only_is_reachable_and_nothing_claims_verification() -> None:
    assert analyze_event_coverage(1, REGISTRY[:2], REGISTRY).severity == "official_only"
    for rows in (REGISTRY[:1], REGISTRY[:2], REGISTRY[2:5], REGISTRY[4:], REGISTRY):
        assert "doğrula" not in analyze_event_coverage(1, rows, REGISTRY).description


# -------------------------------------------------------- 28: yüzde
def test_dot_decimal_percent_is_read_whole() -> None:
    (mention,) = extract_numbers("yıllık enflasyon %44.38 oldu")
    assert mention.value == pytest.approx(44.38)
    assert not find_conflicts("yıllık enflasyon %44.38 oldu", "yıllık enflasyon yüzde 44,38 oldu")
    assert extract_numbers("yıllık enflasyon yüzde 37.")[0].value == 37


# ---------------------------------------------- 22: birleştir / böl
@pytest.fixture()
def two_events(db_conn):  # noqa: ANN001, ANN201
    ids: dict[str, list[int]] = {"events": [], "articles": [], "claims": []}
    with db_conn.cursor() as cur:
        cur.execute(
            "INSERT INTO sources (name, slug, tier, kind, access_method, tos_status) "
            "VALUES ('P', 'pytest-kanit', 3, 'media', 'official_feed', 'allowed') RETURNING id"
        )
        source = cur.fetchone()["id"]
        for n in range(2):
            cur.execute(
                "INSERT INTO events (title, vertical, first_reported_at, last_update_at) "
                "VALUES (%s, 'macro_economy', now(), now()) RETURNING id",
                (f"kanit {n}",),
            )
            ids["events"].append(cur.fetchone()["id"])
        for n in range(4):
            cur.execute(
                "INSERT INTO articles (source_id, canonical_url, title, content_hash, event_id, "
                "published_at) VALUES (%s, %s, 't', %s, %s, now()) RETURNING id",
                (source, f"https://pytest.test/k/{n}", f"k-{n}", ids["events"][n // 2]),
            )
            ids["articles"].append(cur.fetchone()["id"])
    db_conn.commit()
    yield ids
    db_conn.rollback()
    with db_conn.cursor() as cur:
        cur.execute("SELECT DISTINCT event_id FROM articles WHERE source_id = %s", (source,))
        events = {r["event_id"] for r in cur.fetchall()} | set(ids["events"])
        cur.execute(
            "DELETE FROM evidence WHERE article_id IN "
            "(SELECT id FROM articles WHERE source_id = %s)",
            (source,),
        )
        cur.execute("DELETE FROM articles WHERE source_id = %s", (source,))
        cur.execute(
            "UPDATE events SET merged_into_id = NULL WHERE merged_into_id = ANY(%s)",
            (list(events),),
        )
        cur.execute("DELETE FROM events WHERE id = ANY(%s) OR title = 't'", (list(events),))
        cur.execute("DELETE FROM sources WHERE id = %s", (source,))
    db_conn.commit()


def _claim(cur, event_id: int, value: float, articles: list[int]) -> int:  # noqa: ANN001
    claim = _number(value)
    cur.execute(
        "INSERT INTO claims (event_id, claim_text, claim_type, normalized_value, evidence_status, "
        "status_reason, claim_signature) VALUES (%s, 'x', 'number', %s, 'single_source', "
        "'{\"engine_version\": \"e\"}', %s) RETURNING id",
        (event_id, json.dumps(claim.normalized_value), claim_signature(claim)),
    )
    claim_id = cur.fetchone()["id"]
    for article in articles:
        cur.execute(
            "INSERT INTO evidence (claim_id, article_id, stance, extracted_by) "
            "VALUES (%s, %s, 'supports', 'p')",
            (claim_id, article),
        )
    return claim_id


def _links(conn) -> dict[tuple[int, int], set[int]]:  # noqa: ANN001
    """(olay, iddia) -> makaleler"""
    out: dict[tuple[int, int], set[int]] = {}
    with conn.cursor() as cur:
        cur.execute(
            "SELECT c.event_id, c.id, ev.article_id FROM claims c "
            "JOIN evidence ev ON ev.claim_id = c.id JOIN articles a ON a.id = ev.article_id "
            "JOIN sources s ON s.id = a.source_id WHERE s.slug = 'pytest-kanit'"
        )
        for r in cur.fetchall():
            out.setdefault((r["event_id"], r["id"]), set()).add(r["article_id"])
    conn.commit()
    return out


@pytest.mark.db
def test_merge_with_shared_claim_pools_evidence_and_undoes_cleanly(two_events, db_conn) -> None:  # noqa: ANN001
    e1, e2 = two_events["events"]
    a = two_events["articles"]
    with db_conn.cursor() as cur:
        c1 = _claim(cur, e1, 37, [a[0]])
        c2 = _claim(cur, e2, 37.0, [a[2]])
        c3 = _claim(cur, e2, 12, [a[3]])
    db_conn.commit()
    before = _links(db_conn)

    result = merge_events(e2, e1)
    assert result.duplicate_claim_ids == (c2,)
    assert result.moved_claim_ids == (c3,)
    merged = _links(db_conn)
    assert merged[(e1, c1)] == {a[0], a[2]}
    assert merged[(e1, c3)] == {a[3]}

    undo_merge(e2)
    assert _links(db_conn) == before
    with db_conn.cursor() as cur:
        cur.execute("SELECT status_reason->>'engine_version' AS v FROM claims WHERE id = %s", (c1,))
        assert cur.fetchone()["v"] == "stale"  # kanıtı eksildi, yeniden puanlanacak


@pytest.mark.db
def test_split_carries_claims_and_evidence(two_events, db_conn) -> None:  # noqa: ANN001
    e1, e2 = two_events["events"]
    a = two_events["articles"]
    with db_conn.cursor() as cur:
        only_moved = _claim(cur, e1, 1, [a[1]])
        shared = _claim(cur, e1, 2, [a[0], a[1]])
        stays = _claim(cur, e1, 3, [a[0]])
    db_conn.commit()
    before = _links(db_conn)

    result = split_event(e1, [a[1]])
    new = result.new_event_id
    after = _links(db_conn)
    assert after[(new, only_moved)] == {a[1]}
    assert after[(e1, shared)] == {a[0]}
    assert after[(e1, stays)] == {a[0]}
    ((source_claim, clone),) = result.cloned_claims
    assert source_claim == shared
    assert after[(new, clone)] == {a[1]}

    undo_split(new)
    restored = {k: v for k, v in _links(db_conn).items() if k[0] == e1}
    assert restored == before
