"""Taslak ekranı: pre-publish check, düzenleme, yayın köprüsü.

F3-13 (UI), F3-14, F3-15 · Spec §14.4

### Bu sayfanın tek işi (BRIEF `birincil_is`)

> "Bu metni yayımlamama engel olan bir şey var mı?"

Bu yüzden **kapı önce gelir, metin sonra.** Alışılmış sıra tersidir (önce
taslak, altta uyarılar) ve o sıra kullanıcıyı metni okumaya, sonra
engellemeyi keşfetmeye zorlar. Burada ekranın ilk ekranında cevap var:
grounding temiz mi, yayın öncesi kontrolde engelleyici var mı.

Üç bölge ve sırası anlamlıdır:

  1. **Kapı** — grounding (F3-12) + Spec §14.4'ün altı kontrolü.
     Engelleyici durum varsa onay kutusu görünür.
  2. **Taslak metni** — düzenlenebilir. Kaydedilen her düzenleme
     `edit_distance` üretir (Spec §13.3).
  3. **Yayın köprüsü** — panoya kopyala + X Web Intent.

⛔ **Otomatik yayın kod yolu yoktur** (Spec §15 madde 6, P5, G3 #9). Bu
dosyada X'e giden hiçbir `POST` bulunmaz; üretilen tek şey kullanıcının
yeni sekmede açtığı bir `intent/tweet` ADRESİDİR ve gönder tuşuna
kullanıcı basar.
"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException
from fastapi.responses import HTMLResponse

from politikdesk.editorial import repository as editorial_repo
from politikdesk.editorial.checker import SEVERITY_MARK
from politikdesk.editorial.generator import ANGLES
from politikdesk.editorial.service import effective_review
from politikdesk.web.ui import (
    action_attrs,
    button,
    card,
    esc,
    icon,
    notice,
    page,
    page_head,
    ruled,
)
from politikdesk.web.ui import format as fmt
from politikdesk.web.ui.format import shorten

router = APIRouter(tags=["web"])

_ACTION_LABELS = {
    "accepted": "Kabul edildi",
    "edited": "Düzenlendi",
    "regenerated": "Yeniden üretildi",
    "rejected": "Reddedildi",
}

# Spec §14.4 kontrol satırlarının şiddetini kanıt token'ına eşler; böylece
# kontrol listesi de kanıt cetveliyle aynı görsel dili konuşur.
#
# İşaretler `checker.SEVERITY_MARK`'tan OKUNUR, buraya kopyalanmaz: checker
# işaretini değiştirirse burası sessizce eşleşmeyi kaybeder ve her satır
# nötr cetvelle çizilirdi — görünür bir hata değil, sinsi bir renk kaybı.
_MARK_TONE = {
    SEVERITY_MARK["ok"]: "strongly_corroborated",
    SEVERITY_MARK["warn"]: "single_source",
    SEVERITY_MARK["error"]: "contradicted",
    SEVERITY_MARK["info"]: "unverified",
}


def _gate_summary(draft: dict[str, Any], review: dict[str, Any]) -> str:
    """Ekranın ilk cevabı: yayımlanabilir mi?

    Tek satırda ve en üstte; detay aşağıdaki iki panelde. Kullanıcı bu
    satırı okuyup sayfayı kapatabilmeli. Cevap, YAYINA GİDECEK metne
    aittir: düzenlenmiş metnin kendi denetimi okunur.
    """
    problems = review["grounding_result"].get("problems") or []

    if not review["is_grounded"]:
        reason = (
            "Taslak hiçbir geçerli iddiaya dayanmıyor."
            if problems and not review["grounding_result"].get("issues")
            else "Metinde kanıt setinde bulunmayan bir sayı, tarih veya alıntı var."
        )
        return notice(
            f"<p><b>Bu metin yayımlanamaz.</b> {reason} Aşağıda elle düzeltip "
            "kaydedersen yeniden denetlenir; ya da yeniden üret.</p>",
            tone="bad",
        )
    if review["check_result"].get("is_blocking") and not draft.get("override_at"):
        return notice(
            "<p><b>Yayın engelleyici var.</b> Kanıta bağlanamayan sayısal "
            "iddia bulunuyor; devam etmek için aşağıdaki kutuyu işaretlemen "
            "gerekiyor.</p>",
            tone="warn",
        )
    if draft.get("user_action") in ("rejected", "regenerated"):
        return notice(
            "<p><b>Bu taslak reddedildi.</b> Yayımlamak istersen önce kabul et.</p>",
            tone="warn",
        )
    return notice(
        "<p><b>Yayımlanabilir.</b> Metindeki sayı, tarih ve alıntılar kanıtta "
        "bulundu; yayın öncesi kontrolde engelleyici yok.</p>",
        tone="ok",
    )


def _grounding_panel(grounding: dict[str, Any] | None, is_grounded: bool) -> str:
    """F3-12 sonucunun ekranı — sert kapının (G3 #2) görünen yüzü."""
    grounding = grounding or {}
    checked = (
        f"{fmt.plural_count(grounding.get('numbers_checked', 0), 'sayı')} · "
        f"{fmt.plural_count(grounding.get('dates_checked', 0), 'tarih')} · "
        f"{fmt.plural_count(grounding.get('quotes_checked', 0), 'alıntı')}"
    )
    if is_grounded:
        return card(
            f'<p style="margin:0">{icon("check", 14)} Metindeki her sayı, tarih '
            f"ve alıntı kanıt setinde bulundu.</p>"
            f'<p class="subtle" style="margin:8px 0 0;font-size:var(--text-xs)">'
            f"Denetlenen: {esc(checked)}</p>",
            title="Kanıt eşleşmesi",
        )

    issues = "".join(
        ruled(
            "contradicted",
            f'<div class="mono">{esc(i["token"])}</div>'
            f'<div class="subtle" style="font-size:var(--text-xs)">'
            f"kanıt setinde yok · {esc(i['kind'])}</div>",
        )
        for i in grounding.get("issues", [])
    )
    problem_rows = "".join(
        ruled("contradicted", f'<div style="font-size:var(--text-sm)">{esc(p)}</div>')
        for p in grounding.get("problems") or []
    )
    return card(
        f'<p style="margin:0 0 var(--space-4)">Kanıtta olmayan öğeler '
        f"({esc(checked)} denetlendi):</p>"
        f'<div class="stack-sm">{issues}{problem_rows}</div>'
        f'<p class="subtle" style="margin:var(--space-4) 0 0;'
        f'font-size:var(--text-xs)">Kayıt silinmedi: kapı G3 koşul 2 bir '
        f"ORANDIR ve düşen taslakları saymazsa anlamını yitirir.</p>",
        title="Kanıt eşleşmesi: bulunamayan var",
    )


def _check_panel(check: dict[str, Any] | None, *, overridden: bool = False) -> str:
    """Spec §14.4'ün ekran karşılığı."""
    if not check:
        return card(
            '<p class="subtle" style="margin:0">Kontrol çıktısı kaydedilmemiş.</p>',
            title="Yayın öncesi kontrol",
        )

    rows = "".join(
        ruled(
            _MARK_TONE.get(item["mark"], "unverified"),
            f'<div style="font-size:var(--text-sm)"><b>{esc(item["label"])}</b> '
            f'<span class="subtle">{esc(item["detail"])}</span></div>'
            + "".join(
                f'<div class="subtle" style="font-size:var(--text-xs);'
                f'margin-top:2px">{esc(x)}</div>'
                for x in item["items"]
            ),
        )
        for item in check["items"]
    )

    blocking = ""
    if check.get("is_blocking") and overridden:
        blocking = (
            '<p class="subtle" style="margin:var(--space-4) 0 0;font-size:var(--text-xs)">'
            "Engelleyiciye rağmen devam onayı verildi ve denetim izine yazıldı.</p>"
        )
    elif check.get("is_blocking"):
        blocking = f"""
<div style="margin-top:var(--space-4)">
{
            notice(
                "<p><b>Engelleyici:</b> kanıta bağlanamayan sayısal iddia var. Devam "
                "etmek için aşağıdaki kutuyu işaretlemen gerekir — bu, TCK m. 217/A "
                "riskinin arayüz karşılığıdır.</p>",
                tone="bad",
            )
        }
</div>
<label class="opt" style="margin-top:var(--space-3)">
  <input type="checkbox" id="override"{action_attrs("override-toggle", event="change")}>
  <span>Kanıtla eşleşmeyen sayısal iddiaya rağmen devam etmek istiyorum.</span>
</label>"""

    return card(
        f'<div class="stack-sm">{rows}</div>{blocking}',
        title="Yayın öncesi kontrol",
        actions=f'<span class="subtle" style="font-size:var(--text-xs)">'
        f"{fmt.plural_count(len(check['items']), 'kontrol')}</span>",
    )


@router.get("/draft/{draft_id}", response_class=HTMLResponse)
def draft_page(draft_id: int) -> str:
    draft = editorial_repo.get_draft(draft_id)
    if draft is None:
        raise HTTPException(status_code=404, detail=f"Taslak yok: {draft_id}")

    angle_label = ANGLES.get(draft["angle"], (draft["angle"], ""))[0]
    body_text = draft.get("final_body") or draft["body"]
    review = effective_review(draft)
    is_grounded = review["is_grounded"]
    needs_override = bool(
        is_grounded
        and review["check_result"].get("is_blocking")
        and not draft.get("override_at")
    )

    action = draft.get("user_action")
    action_note = ""
    if action:
        distance = (
            f' · düzenleme mesafesi <span class="num">'
            f"{fmt.number(float(draft['edit_distance']), 3)}</span>"
            if draft.get("edit_distance") is not None
            else ""
        )
        action_note = (
            f'<span class="badge accent">{esc(_ACTION_LABELS.get(action, action))}'
            f"</span>"
            f'<span class="subtle">{esc(fmt.relative(draft.get("action_at")))}'
            f"{distance}</span>"
        )

    cited = ", ".join(str(i) for i in (draft["cited_claim_ids"] or [])) or "—"
    body = f"""
{
        page_head(
            f"{angle_label} taslağı",
            lede=esc(draft["event_title"]),
            actions=button("Olaya dön", href=f"/event/{draft['event_id']}", icon_name="arrow-left"),
        )
    }
<div class="row subtle" style="font-size:var(--text-xs);
     margin:-16px 0 var(--space-6)">
  {action_note}
  <span>Üretildi {esc(fmt.date_time(draft["created_at"]))}</span>
  <span>· model <span class="mono">{esc(draft["model"] or "—")}</span></span>
  <span>· prompt <span class="mono">{esc(draft["prompt_version"] or "—")}</span></span>
  <span>· atıf yapılan iddialar <span class="mono">{esc(cited)}</span></span>
</div>

<div class="stack">
  {_gate_summary(draft, review)}

  <div class="split"><div class="stack">
  {
        card(
            f'<textarea id="body" maxlength="4000"'
            f' aria-label="Taslak metni">{esc(body_text)}</textarea>'
            f'<div class="row" style="margin-top:12px;justify-content:space-between;align-items:center">'
            f'<span class="subtle" style="font-size:var(--text-xs)">'
            f'<span id="len" class="num" style="font-weight:var(--weight-semibold)">{len(body_text)}</span> karakter · '
            f'<span id="words" class="num">{len(body_text.split())}</span> kelime · '
            f'<span id="x-limit" class="subtle"></span></span>'
            f'<span id="edit-indicator" class="subtle" style="font-size:var(--text-xs)"></span></div>'
            f'<div class="btn-row" style="margin-top:var(--space-4)">'
            + button(
                "Kabul et",
                variant="primary",
                icon_name="check",
                action="act",
                action_args=("accepted",),
                disabled=not is_grounded or needs_override,
                id_="go",
            )
            + button(
                "Düzenlemeyi kaydet",
                action="act",
                action_args=("edited",),
            )
            + button(
                "Yeniden üret", icon_name="refresh", action="act", action_args=("regenerated",)
            )
            + button("Reddet", action="act", action_args=("rejected",))
            + "</div>",
            title="Taslak",
        )
    }

  {
        card(
            '<div class="btn-row">'
            + button("Panoya kopyala", icon_name="copy", action="copy-draft")
            + button("X'te aç", href="#", icon_name="external", id_="intent")
            + "</div>"
            '<p class="subtle" style="margin:12px 0 0;font-size:var(--text-xs)">'
            "Yeni sekmede X açılır ve metin hazır gelir; <b>gönder tuşuna sen "
            "basarsın.</b> Ürün otomatik yayın yapmaz ve böyle bir kod yolu "
            "bulunmaz.</p>",
            title="Yayın köprüsü",
        )
    }
  </div><div class="stack">
    {_check_panel(review["check_result"], overridden=bool(draft.get("override_at")))}
    {_grounding_panel(review["grounding_result"], is_grounded)}
  </div></div>
</div>
"""

    js = f"""
var DRAFT_ID = {draft_id};
var EVENT_ID = {draft["event_id"]};
var INITIAL_BODY = document.getElementById('body') ? document.getElementById('body').value : '';

function pdBody(){{ return document.getElementById('body').value; }}

function updateCounters(){{
  var val = pdBody();
  var l = val.length;
  var w = val.trim() ? val.trim().split(/\\s+/).length : 0;
  var lenEl = document.getElementById('len');
  var wordsEl = document.getElementById('words');
  var xEl = document.getElementById('x-limit');
  var editEl = document.getElementById('edit-indicator');

  if (lenEl) lenEl.textContent = l;
  if (wordsEl) wordsEl.textContent = w;
  if (xEl) {{
    if (l <= 280) {{
      xEl.innerHTML = '<span class="badge strong" style="font-size:var(--text-xs)">X (280) Uygun</span>';
    }} else {{
      xEl.innerHTML = '<span class="badge neutral" style="font-size:var(--text-xs)">Uzun, zincir (' + Math.ceil(l/280) + ' tweet)</span>';
    }}
  }}
  if (editEl) {{
    if (val !== INITIAL_BODY) {{
      editEl.innerHTML = '<span class="badge partial" style="font-size:var(--text-xs)">Düzenlendi</span>';
    }} else {{
      editEl.innerHTML = '';
    }}
  }}
}}

var bodyEl = document.getElementById('body');
if (bodyEl) {{
  bodyEl.addEventListener('input', updateCounters);
  updateCounters();
}}

function pdOverride(){{
  var box = document.getElementById('override');
  return !!(box && box.checked);
}}

function pdBlockIntent(reason){{
  var link = document.getElementById('intent');
  if (!link) return;
  link.removeAttribute('href');
  link.removeAttribute('target');
  link.setAttribute('aria-disabled', 'true');
  link.title = reason;
}}

async function pdRefreshIntent(){{
  var link = document.getElementById('intent');
  if (!link) return;
  // Bağlantı KAYDEDİLMİŞ metni taşır. Ekrandaki metin değişmişse eski
  // metni göndermek yerine kapanır.
  if (pdBody() !== INITIAL_BODY) {{ pdBlockIntent('Önce düzenlemeyi kaydet'); return; }}
  try {{
    var r = await fetch('/api/drafts/' + DRAFT_ID + '/publish' + (pdOverride() ? '?override=true' : ''));
    if (!r.ok) {{ pdBlockIntent(await pdReason(r, 'Yayın adresi alınamadı. Sayfayı yenile.')); return; }}
    link.href = (await r.json()).web_intent_url;
    link.target = '_blank';
    link.rel = 'noopener noreferrer';
    link.removeAttribute('aria-disabled');
    link.title = "Yeni sekmede X'te aç";
  }} catch (e) {{
    pdBlockIntent('Yayın adresi alınamadı. Bağlantını kontrol edip sayfayı yenile.');
  }}
}}
pdRefreshIntent();
if (bodyEl) bodyEl.addEventListener('change', pdRefreshIntent);
if (bodyEl) bodyEl.addEventListener('input', function(){{
  if (pdBody() !== INITIAL_BODY) pdBlockIntent('Önce düzenlemeyi kaydet');
}});

function pdCopyDraft(){{
  window.pdCopy(pdBody(), 'Taslak metni');
}}

var pdBusy = false;
async function pdAct(action){{
  if (pdBusy) return;
  var payload = {{action: action, override: pdOverride()}};
  if (action === 'accepted' || action === 'edited') payload.final_body = pdBody();
  if (action === 'edited' && !pdBody().trim()) {{
    window.pdToast('Metin boş. Kaydetmek için bir metin yaz.');
    return;
  }}
  pdBusy = true;
  try {{
    var r = await fetch('/api/drafts/' + DRAFT_ID + '/action', {{
      method:'POST', headers:{{'Content-Type':'application/json'}},
      body: JSON.stringify(payload)
    }});
    if (!r.ok) {{
      window.pdToast(await pdReason(r, 'Kaydedilemedi. Biraz sonra tekrar dene.'));
      return;
    }}
    var data = await r.json();
    if (action === 'regenerated') {{ location.href = '/event/' + EVENT_ID; return; }}
    if (action === 'rejected') window.pdToast('Taslak reddedildi.');
    else window.pdToast(data.is_grounded === false
      ? 'Kaydedildi ama metin denetimden geçmedi. Ayrıntı Grounding panelinde.'
      : 'Kaydedildi.');
    setTimeout(function(){{ location.reload(); }}, 900);
  }} catch (e) {{
    window.pdToast('Kaydedilemedi. Bağlantını kontrol edip tekrar dene.');
  }} finally {{
    pdBusy = false;
  }}
}}

window.pdAction('act', pdAct);
window.pdAction('copy-draft', pdCopyDraft);
// Faz 7: eskiden `onchange` ozniteligindeki tek satirlik ifadeydi.
window.pdAction('override-toggle', function(el){{
  var go = document.getElementById('go');
  if (go) go.disabled = !el.checked;
  pdRefreshIntent();
}});
"""
    return page(
        f"{angle_label} taslağı",
        body,
        active="/feed",
        crumbs=(
            ("Gündem", "/feed"),
            (shorten(draft["event_title"], 40), f"/event/{draft['event_id']}"),
            (angle_label, None),
        ),
        extra_js=js,
    )

