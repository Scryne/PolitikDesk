"""Beklenen gelişmeler takvimi — admin ekranı (F2-18).

DoD: TÜİK veri takvimi ve TCMB PPK tarihleri (12 ay) girilmiş.

Takvim iki yoldan dolar: Ulusal Veri Yayımlama Takvimi (günlük
`politikdesk.sync_official_calendar` görevi, migration 0016) otomatik,
kurum takvimi dışındaki kayıtlar `POST /admin/calendar` ile elle.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from fastapi import APIRouter, HTTPException
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, Field

from politikdesk.context.scheduler_match import (
    add_scheduled,
    list_scheduled,
    match_pending,
)
from politikdesk.observability import get_logger

log = get_logger(__name__)

router = APIRouter(prefix="/admin", tags=["admin", "calendar"])


class ScheduledEventIn(BaseModel):
    title: str = Field(min_length=3, max_length=300)
    expected_at: datetime
    source_slug: str | None = None
    vertical: str = "macro_economy"


@router.get("/calendar")
def calendar_list(upcoming_only: bool = False) -> list[dict[str, Any]]:
    return list_scheduled(upcoming_only=upcoming_only)


@router.post("/calendar")
def calendar_add(payload: ScheduledEventIn) -> dict[str, int]:
    try:
        scheduled_id = add_scheduled(
            title=payload.title,
            expected_at=payload.expected_at,
            source_slug=payload.source_slug,
            vertical=payload.vertical,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {"id": scheduled_id}


@router.post("/calendar/match")
def calendar_match() -> dict[str, int]:
    """Beklenen gelişmeleri gerçekleşen olaylarla eşleştir (F2-19)."""
    return match_pending()


# Durum -> (token, etiket). Ham anahtar gösterilmez (“Language” sistem dili).
# Anahtarlar `scheduled_events.status` kısıtının beş değeridir (migration 0016).
_STATUS = {
    "pending": ("neutral", "bekliyor"),
    "delayed": ("partial", "gecikti"),
    "published": ("single", "yayımlandı, bizde olay yok"),
    "occurred": ("strong", "gerçekleşti"),
    "cancelled": ("unverified", "karşılığı görülmedi"),
}


@router.get("/calendar/", response_class=HTMLResponse)
def calendar_dashboard() -> str:
    """Beklenen gelişmeler ekranı (F2-18/F2-19).

    Bu sayfanın tek işi (BRIEF): *"Sırada ne var ve gerçekleşen olayla
    eşleşti mi?"* — bu yüzden **bekleyenler üstte** durur ve geçmiş
    kayıtlar altta. Tabloyu tarihe göre tek blokta dizmek, kullanıcıyı
    "bugün nerede" diye aramaya zorlardı.
    """
    from datetime import datetime

    from politikdesk.web.ui import (
        button,
        card,
        cell,
        empty_state,
        error_state,
        esc,
        kpi,
        page,
        page_head,
        relative_time,
        table,
    )
    from politikdesk.web.ui import (
        format as fmt,
    )

    try:
        items = list_scheduled(limit=200)
    except Exception as exc:
        log.warning("calendar_read_failed", error=str(exc))
        return page(
            "Beklenen gelişmeler",
            page_head("Beklenen gelişmeler")
            + card(
                error_state(
                    "Takvim okunamadı",
                    "Veritabanı yanıt vermedi. Biraz sonra yenile; sürerse boru hattı "
                    "ekranından bağlantıyı denetle.",
                    retry=button("Boru hattını gör", href="/admin/"),
                )
            ),
            active="/admin/calendar/",
            crumbs=(("Denetim", None), ("Beklenen gelişmeler", None)),
        )
    now = datetime.now(UTC)

    def is_upcoming(row: dict[str, Any]) -> bool:
        expected = row.get("expected_at")
        if not isinstance(expected, datetime):
            return row.get("status") == "pending"
        reference = now if expected.tzinfo else now.replace(tzinfo=None)
        # Geciken yayın hâlâ beklenendir: saati geçti diye geçmişe düşmez.
        return row.get("status") == "delayed" or (
            expected >= reference and row.get("status") == "pending"
        )

    upcoming = [r for r in items if is_upcoming(r)]
    past = [r for r in items if not is_upcoming(r)][::-1]
    matched = sum(1 for r in items if r.get("status") == "occurred")
    delayed = sum(1 for r in items if r.get("status") == "delayed")

    def build_rows(rows: list[dict[str, Any]]) -> list[str]:
        out = []
        for r in rows:
            token, label = _STATUS.get(r["status"], ("neutral", r["status"]))
            event_id = r.get("linked_event_id")
            linked = (
                f'<a href="/event/{event_id}">'
                f'{esc(fmt.shorten(r.get("linked_event_title") or "Olay", 60))}</a>'
                if event_id
                else '<span class="subtle">—</span>'
            )
            out.append(
                "<tr>"
                + cell(
                    f"{esc(fmt.date_time(r['expected_at']))}"
                    # Gelecek için göreli ifade yok (`fmt.relative`), aynı tarih iki kez yazılırdı.
                    + (
                        f'<div class="cell-sub">{relative_time(r["expected_at"])}</div>'
                        if fmt.relative(r["expected_at"]) != fmt.date_time(r["expected_at"])
                        else ""
                    ),
                    label="Beklenen zaman",
                )
                + cell(
                    f'<span title="{esc(r["title"])}">{esc(fmt.shorten(r["title"], 110))}</span>',
                    label="Başlık",
                )
                + cell(
                    f'<span class="subtle">'
                    f'{esc(r.get("institution") or r["source_slug"] or fmt.EMPTY)}</span>',
                    label="Kurum",
                )
                + cell(f'<span class="badge {token}">{esc(label)}</span>', label="Durum")
                + cell(linked, label="Bağlanan olay")
                + "</tr>"
            )
        return out

    headers = (
        ("Beklenen zaman", ""),
        ("Başlık", ""),
        ("Kurum", ""),
        ("Durum", ""),
        ("Bağlanan olay", ""),
    )

    if items:
        upcoming_card = card(
            table(headers, build_rows(upcoming))
            if upcoming
            else empty_state(
                "Sırada bekleyen yok",
                "Ulusal Veri Yayımlama Takvimi günde bir kez kendiliğinden eşitlenir; "
                "yeni dönem ilan edildiğinde yayınlar burada sıralanır.",

                icon_name="calendar",
            ),
            title=f"Sırada · {len(upcoming)}",
        )
        past_card = (
            card(table(headers, build_rows(past)), title=f"Geçmiş · {len(past)}") if past else ""
        )
    else:
        upcoming_card = card(
            empty_state(
                "Takvim boş",
                "Ulusal Veri Yayımlama Takvimi işçi çalışırken günde bir kez eşitlenir. "
                "İlk eşitlemeyi beklemeden doldurmak için boru hattı ekranından "
                "zamanlanmış görevleri denetle.",

                action=button("Boru hattına dön", href="/admin/", variant="primary"),
                icon_name="calendar",
            )
        )
        past_card = ""

    body = f"""
{
        page_head(
            "Beklenen gelişmeler",
            lede="Kurumların ilan ettiği yayınlar ve onlara bağlanan olaylar.",
            actions=button("Eşleştirmeyi çalıştır", icon_name="refresh", action="match"),
        )
    }
<div class="stack">
  <div class="kpis">
    {kpi("Sırada", fmt.number(len(upcoming)), unit="kayıt", icon_name="calendar")}
    {kpi("Geciken", fmt.number(delayed), unit="kayıt", icon_name="warning")}
    {kpi("Gerçekleşti", fmt.number(matched), unit="kayıt", icon_name="check")}
  </div>
  <p class="subtle" style="margin:0;font-size:var(--text-xs)">Sayılar bugüne en yakın
    {esc(fmt.plural_count(len(items), "takvim kaydını"))} kapsar.</p>
  {upcoming_card}
  {past_card}
</div>
"""
    js = """
async function pdMatch(){
  try {
    var r = await fetch('/admin/calendar/match', {method:'POST'});
    if (!r.ok) throw new Error(r.status);
    window.pdToast('Eşleştirme tamamlandı.');
    setTimeout(function(){ location.reload(); }, 500);
  } catch (e) {
    window.pdToast('Eşleştirme çalıştırılamadı. Veritabanına ulaşılamıyor olabilir.');
  }
}
window.pdAction('match', pdMatch);
"""
    return page(
        "Beklenen gelişmeler",
        body,
        active="/admin/calendar/",
        crumbs=(("Denetim", None), ("Beklenen gelişmeler", None)),
        extra_js=js,
    )

