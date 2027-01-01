"""İddia durumunun zaman içindeki seyri: motorun KENDİSİYLE yeniden hesap.

Veritabanında iddia durum geçmişi tutulmaz; yalnız son hesap yazılıdır. Gün çizgisi
("saat 09.15'te bu iddia ne durumdaydı?") bu yüzden kanıtların zamanından türetilir:
o ana kadar yayımlanmış kanıt alt kümesi `rules.compute_status`'a verilir. Burada ikinci
bir kural YOKTUR; kural değişirse seyir de onunla değişir.

### Ne zaman "bilinmiyor" denir

Geçmiş, bugünkü kanıt kümesinden geriye doğru kurulur. Küme eksikse (silinen ya da
birleştirmeyle taşınan kanıt) ya da kayıtlı durum başka bir kural sürümüyle yazıldıysa
geriye dönük hesap uydurma olur. Denetim şudur: bütün kanıtla yeniden hesap, KAYITLI
durumu ve sayımı vermiyorsa o iddianın geçmişi bilinmiyordur. Arayüz bunu söyler,
boşluğu tahminle doldurmaz.

### İki ayrı zaman

* `published_at`: kanıtın yayım anı. Gün çizgisi ve "saati geri al" bunu kullanır.
* `recorded_at`: kanıtın bu masaya işlendiği an. "Son bakışından beri ne değişti"
  sorusu bunu kullanır; dün yayımlanıp bugün toplanan kanıt, dün ekranda yoktu.

⛔ Bu modül `politikdesk.llm` import EDEMEZ (Spec §11.2).
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Final

from politikdesk.evidence.rules import Claim, Evidence, compute_status, engine_version

UNKNOWN_VERSION: Final = "rule_version_changed"
UNKNOWN_EVIDENCE: Final = "evidence_changed"

UNKNOWN_LABELS: Final[dict[str, str]] = {
    UNKNOWN_VERSION: "durum başka bir kural sürümüyle yazılmış",
    UNKNOWN_EVIDENCE: "eldeki kanıt, kayıtlı durumu yeniden vermiyor",
}


@dataclass(frozen=True)
class DatedEvidence:
    evidence: Evidence
    published_at: datetime
    recorded_at: datetime
    official_value: dict[str, Any] | None = None


@dataclass(frozen=True)
class Span:
    """Bir durumun başladığı an. Sonraki `Span`'a (ya da şimdiye) kadar sürer."""

    start: datetime
    status: str
    rule: str
    supporting: int
    contradicting: int


@dataclass(frozen=True)
class ClaimHistory:
    claim_id: int
    event_id: int
    current_status: str
    created_at: datetime
    spans: tuple[Span, ...] = ()
    recorded: tuple[Span, ...] = ()
    unknown: str | None = None

    @property
    def known(self) -> bool:
        return self.unknown is None

    def at(self, moment: datetime) -> Span | None:
        """O ana kadar yayımlanan kanıtla durum; kanıt yoksa ya da bilinmiyorsa `None`."""
        return _last_before(self.spans, moment)

    def shown_at(self, moment: datetime) -> Span | None:
        """O ana kadar masaya işlenmiş kanıtla durum (ekranın o an gösterdiği)."""
        return _last_before(self.recorded, moment)


def _last_before(spans: Sequence[Span], moment: datetime) -> Span | None:
    found = None
    for span in spans:
        if span.start > moment:
            break
        found = span
    return found


def _replay(
    claim: Claim,
    evidence: Sequence[DatedEvidence],
    when: Callable[[DatedEvidence], datetime],
    verified: Callable[[dict[str, Any] | None, list[dict[str, Any]]], bool],
) -> tuple[Span, ...]:
    spans: list[Span] = []
    for moment in sorted({when(e) for e in evidence}):
        upto = [e for e in evidence if when(e) <= moment]
        result = _status_of(claim, upto, verified)
        span = Span(
            start=moment,
            status=result.status,
            rule=result.rule,
            supporting=int(result.reason.get("independent_count") or 0),
            contradicting=int(result.reason.get("contradictions") or 0),
        )
        last = spans[-1] if spans else None
        if last is None or _facts(last) != _facts(span):
            spans.append(span)
    return tuple(spans)


def _facts(span: Span) -> tuple[str, int, int]:
    return span.status, span.supporting, span.contradicting


def _status_of(
    claim: Claim,
    evidence: Iterable[DatedEvidence],
    verified: Callable[[dict[str, Any] | None, list[dict[str, Any]]], bool],
) -> Any:
    items = list(evidence)
    officials = [
        e.official_value for e in items if e.evidence.stance == "supports" and e.official_value
    ]
    subject = Claim(
        claim_id=claim.claim_id,
        claim_text=claim.claim_text,
        claim_type=claim.claim_type,
        normalized_value=claim.normalized_value,
        value_verified_against_source=verified(claim.normalized_value, officials),
    )
    return compute_status(subject, [e.evidence for e in items])


def claim_history(
    claim: Claim,
    evidence: Sequence[DatedEvidence],
    *,
    event_id: int,
    created_at: datetime,
    stored_status: str,
    stored_reason: dict[str, Any] | None,
) -> ClaimHistory:
    """Bir iddianın seyrini kurar; kurulamıyorsa nedenini söyler."""
    from politikdesk.evidence.pipeline import official_match

    reason = stored_reason or {}
    unknown: str | None = None
    if reason.get("engine_version") != engine_version():
        unknown = UNKNOWN_VERSION
    else:
        full = _status_of(claim, evidence, official_match)
        same_count = "independent_count" not in reason or int(
            reason["independent_count"] or 0
        ) == int(full.reason.get("independent_count") or 0)
        if full.status != stored_status or not same_count:
            unknown = UNKNOWN_EVIDENCE

    return ClaimHistory(
        claim_id=claim.claim_id,
        event_id=event_id,
        current_status=stored_status,
        created_at=created_at,
        spans=() if unknown else _replay(claim, evidence, lambda e: e.published_at, official_match),
        recorded=()
        if unknown
        else _replay(claim, evidence, lambda e: e.recorded_at, official_match),
        unknown=unknown,
    )


WEAK_STATUSES: Final = frozenset({"unverified", "single_source", "contradicted"})


def event_tone(statuses: Sequence[str]) -> str:
    """Olayın tek bakışta okunan durumu: iddialarının en zayıf halkasına göre.

    Yeni bir kanıt kuralı değildir, iddia durumlarını özetler. "Güçlü teyitli" yalnız
    BÜTÜN iddialar güçlüyse söylenir; biri çelişkiliyse olay çelişkilidir.
    """
    if not statuses:
        return "unverified"
    if "contradicted" in statuses:
        return "contradicted"
    weak = sum(1 for s in statuses if s in WEAK_STATUSES)
    if weak == 0:
        strong = all(s == "strongly_corroborated" for s in statuses)
        return "strongly_corroborated" if strong else "partially_corroborated"
    if weak < len(statuses):
        return "partially_corroborated"
    return "single_source" if "single_source" in statuses else "unverified"


def event_spans(histories: Sequence[ClaimHistory]) -> tuple[Span, ...] | None:
    """Olay bandı: her an için o sırada var olan iddiaların özeti.

    Bir iddianın bile geçmişi bilinmiyorsa `None` döner: eksik iddiayla çizilen bant,
    olayı olduğundan sağlam gösterebilirdi.
    """
    if any(not h.known for h in histories):
        return None
    spans: list[Span] = []
    for moment in sorted({s.start for h in histories for s in h.spans}):
        now = [s for h in histories if (s := h.at(moment))]
        span = Span(
            start=moment,
            status=event_tone([s.status for s in now]),
            rule="",
            supporting=max((s.supporting for s in now), default=0),
            contradicting=max((s.contradicting for s in now), default=0),
        )
        if not spans or _facts(spans[-1]) != _facts(span):
            spans.append(span)
    return tuple(spans)


# ─────────────────────────────────────────────────────────────── okuma
_CACHE: dict[tuple[Any, ...], ClaimHistory] = {}
_CACHE_MAX: Final = 6000


def load_histories(event_ids: Sequence[int]) -> dict[int, list[ClaimHistory]]:
    """Olayların iddia seyirleri, olay başına ek sorgu YOK (üç sorgu toplam).

    Sonuç süreç içinde saklanır; anahtar kanıt kümesini ve kayıtlı hesabı içerdiği için
    yeni kanıt ya da yeniden puanlama kendiliğinden yeni hesap demektir.
    """
    from politikdesk.db import connection
    from politikdesk.evidence.pipeline import _parse_vector, evidence_from_row

    ids = [int(i) for i in event_ids]
    if not ids:
        return {}
    version = engine_version()
    with connection() as conn, conn.cursor() as cur:
        cur.execute(
            """
            SELECT id, event_id, claim_text, claim_type, normalized_value,
                   evidence_status, status_reason, computed_at, created_at
            FROM claims WHERE event_id = ANY(%s) ORDER BY event_id, id
            """,
            (ids,),
        )
        claims = [dict(r) for r in cur.fetchall()]
        cur.execute(
            """
            SELECT ev.id AS evidence_id, ev.claim_id, ev.stance, ev.quote_span, ev.created_at,
                   a.id AS article_id, a.simhash, a.title, a.excerpt, a.official_value,
                   LEAST(COALESCE(a.published_at, a.first_seen_at), a.first_seen_at) AS at,
                   s.slug AS source_slug, s.tier, s.kind, s.independence_group
            FROM evidence ev
            JOIN claims c ON c.id = ev.claim_id
            JOIN articles a ON a.id = ev.article_id
            JOIN sources s ON s.id = a.source_id
            WHERE c.event_id = ANY(%s)
            ORDER BY ev.id
            """,
            (ids,),
        )
        rows_by_claim: dict[int, list[dict[str, Any]]] = {}
        for r in cur.fetchall():
            rows_by_claim.setdefault(r["claim_id"], []).append(dict(r))

        pending: list[tuple[tuple[Any, ...], dict[str, Any], list[dict[str, Any]]]] = []
        out: dict[int, list[ClaimHistory]] = {i: [] for i in ids}
        order: list[tuple[int, tuple[Any, ...]]] = []
        found: dict[tuple[Any, ...], ClaimHistory] = {}
        for c in claims:
            rows = rows_by_claim.get(c["id"], [])
            key = (
                c["id"],
                c["evidence_status"],
                c["computed_at"],
                version,
                tuple((r["evidence_id"], r["stance"], r["at"]) for r in rows),
            )
            order.append((c["event_id"], key))
            # Bulunan kayıt burada tutulur: başka bir istek önbelleği boşaltabilir.
            if (cached := _CACHE.get(key)) is not None:
                found[key] = cached
            else:
                pending.append((key, c, rows))

        # Gövde vektörü yalnız yeniden hesaplanacak iddialar için okunur: satır başına
        # 1024 sayı, önbellekteki seyir için gereksiz taşınırdı.
        vectors: dict[int, list[float]] = {}
        article_ids = sorted({r["article_id"] for _, _, rows in pending for r in rows})
        if article_ids:
            cur.execute(
                "SELECT id, embedding::text AS embedding FROM articles "
                "WHERE id = ANY(%s) AND embedding IS NOT NULL",
                (article_ids,),
            )
            vectors = {r["id"]: _parse_vector(r["embedding"]) for r in cur.fetchall()}

    if len(_CACHE) > _CACHE_MAX:
        _CACHE.clear()

    for key, c, rows in pending:
        dated = [
            DatedEvidence(
                evidence=evidence_from_row(r, vectors.get(r["article_id"], [])),
                published_at=r["at"],
                recorded_at=r["created_at"],
                official_value=r["official_value"],
            )
            for r in rows
        ]
        found[key] = _CACHE[key] = claim_history(
            Claim(
                claim_id=c["id"],
                claim_text=c["claim_text"],
                claim_type=c["claim_type"],
                normalized_value=c["normalized_value"],
            ),
            dated,
            event_id=c["event_id"],
            created_at=c["created_at"],
            stored_status=c["evidence_status"],
            stored_reason=c["status_reason"],
        )
    for event_id, key in order:
        out[event_id].append(found[key])
    return out


@dataclass(frozen=True)
class StatusChange:
    claim_id: int
    event_id: int
    before: str
    after: str


def changes_since(
    histories: Iterable[ClaimHistory], moment: datetime
) -> tuple[list[StatusChange], int]:
    """`moment`'te ekranda görünen durumla bugünkü durumun farkı.

    Dönen sayı, geçmişi bilinmediği için karşılaştırılamayan iddialardır; değişmemiş
    sayılmazlar. `moment`'ten sonra doğan iddia "değişti" değil, yenidir ve listede yoktur.
    """
    changed: list[StatusChange] = []
    unknown = 0
    for h in histories:
        if h.created_at > moment:
            continue
        if not h.known:
            unknown += 1
            continue
        before = h.shown_at(moment)
        if before is not None and before.status != h.current_status:
            changed.append(StatusChange(h.claim_id, h.event_id, before.status, h.current_status))
    return changed, unknown
