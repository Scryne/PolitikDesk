"""Stil dosyası. Renk ve ölçü `tokens.py`'den gelir, burada ham renk yazılmaz.

Bütün sayfalar bu tek dosyayı kullanır. Ekranın iskeleti üç parçadır: solda
menü, ortada iş, sağda (yalnız gündemde) seçili haberin ayrıntısı.

Tema: `<html data-theme="dark">` varsayılandır. Kullanıcı "açık" derse değer
`light`, "sistem" derse öznitelik kalkar ve işletim sistemi karar verir.

Kurallar:
  * Büyük harfe çeviren CSS dönüşümü yok: Türkçede `i` harfini `I` yapar.
  * Durum hiçbir yerde yalnız renkle anlatılmaz; yanında metin ve şekil durur.
  * Kart içinde kart yok; iç gruplar boşluk ve ince çizgiyle ayrılır.
"""

from __future__ import annotations

from politikdesk.web.ui.tokens import (
    CATEGORY_KEYS,
    DARK,
    FONT,
    LAYOUT,
    LIGHT,
    MOTION,
    RADIUS,
    SHADOW,
    SPACE,
    TEXT,
    WEIGHT,
)

# Alt küme aralıkları. Türkçe için `latin-ext` şart: Ğ, Ş, İ ve ₺ orada.
_RANGE_LATIN = (
    "U+0000-00FF,U+0131,U+0152-0153,U+02BB-02BC,U+02C6,U+02DA,U+02DC,"
    "U+0304,U+0308,U+0329,U+2000-206F,U+20AC,U+2122,U+2191,U+2193,"
    "U+2212,U+2215,U+FEFF,U+FFFD"
)
_RANGE_LATIN_EXT = (
    "U+0100-0130,U+0132-0151,U+0154-02BA,U+02BD-02C5,U+02C7-02CC,U+02CE-02D7,"
    "U+02DD-02FF,U+0304,U+0308,U+0329,U+1D00-1DBF,U+1E00-1E9F,U+1EF2-1EFF,"
    "U+2020,U+20A0-20AB,U+20AD-20C0,U+2113,U+2C60-2C7F,U+A720-A7FF"
)

# (aile adı, dosya öneki, ağırlık bildirimi)
_FACES = (
    ("Schibsted Grotesk", "schibsted-grotesk", "400 900"),
    ("IBM Plex Mono", "ibm-plex-mono", "400"),
)


def _font_faces(base: str) -> str:
    """Kendi barındırdığımız woff2'ler; dış adresten yazı tipi çekilmez."""
    return "".join(
        f"@font-face{{font-family:'{family}';font-style:normal;"
        f"font-weight:{weight};font-display:swap;"
        f"src:url({base}/fonts/{slug}-{subset}.woff2) format('woff2');"
        f"unicode-range:{unicode_range}}}"
        for family, slug, weight in _FACES
        for subset, unicode_range in (("latin", _RANGE_LATIN), ("latin-ext", _RANGE_LATIN_EXT))
    )


def _vars(palette: dict[str, str]) -> str:
    return "".join(f"--{name}:{value};" for name, value in palette.items())


def _static_vars() -> str:
    """Temaya göre değişmeyen değerler."""
    parts = [_vars(t) for t in (SPACE, RADIUS, SHADOW, FONT, WEIGHT, LAYOUT, MOTION)]
    parts += [
        f"--{name}:{size};--{name}-lh:{line};--{name}-ls:{tracking};"
        for name, (size, line, tracking) in TEXT.items()
    ]
    return "".join(parts)


def _category_rules() -> str:
    """Haber konusunun rengi: `.cat-enerji` gibi sınıflar `--cat` değerini kurar."""
    return "".join(f".cat-{key}{{--cat:var(--color-cat-{key})}}" for key in CATEGORY_KEYS)


def stylesheet(static_base: str = "/static") -> str:
    """Tam stil dosyası. Sayfa kabuğu (`shell.page`) bunu satır içi basar."""
    return (
        _font_faces(static_base)
        + f":root{{{_vars(LIGHT)}{_static_vars()}color-scheme:light}}"
        + "@media (prefers-color-scheme:dark){"
        + f':root:not([data-theme="light"]){{{_vars(DARK)}color-scheme:dark}}}}'
        + f'[data-theme="dark"]{{{_vars(DARK)}color-scheme:dark}}'
        + _category_rules()
        + _CSS
    )


_CSS = """
/* ═══ temel */
*,*::before,*::after{box-sizing:border-box}
html{-webkit-text-size-adjust:100%}
body{margin:0;background:var(--color-bg);color:var(--color-fg);font-family:var(--font-body);
  font-size:var(--text-base);line-height:var(--text-base-lh);font-weight:450;
  -webkit-font-smoothing:antialiased;text-rendering:optimizeLegibility}
::selection{background:var(--color-accent-subtle);color:var(--color-fg)}
:focus-visible{outline:2px solid var(--color-accent);outline-offset:2px;border-radius:4px}
button,a,summary,label{touch-action:manipulation;-webkit-tap-highlight-color:transparent}
a{color:var(--color-accent);text-decoration-color:color-mix(in srgb,currentColor 35%,transparent);text-underline-offset:3px}
a:hover{text-decoration-color:currentColor}
a.plain{color:inherit;text-decoration:none}
a.plain:hover{text-decoration:underline;text-decoration-color:currentColor}
h1,h2,h3,h4{margin:0;font-weight:var(--weight-semibold);text-wrap:balance}
h1,.h1{font-size:var(--text-2xl);line-height:var(--text-2xl-lh);letter-spacing:var(--text-2xl-ls);font-weight:var(--weight-bold)}
h2,.h2{font-size:var(--text-xl);line-height:var(--text-xl-lh);letter-spacing:var(--text-xl-ls)}
h3,.h3{font-size:var(--text-lg);line-height:var(--text-lg-lh);letter-spacing:var(--text-lg-ls)}
.eyebrow{margin:0;font-size:var(--text-sm);line-height:var(--text-sm-lh);font-weight:var(--weight-semibold);color:var(--color-fg)}
.muted{color:var(--color-fg-muted)}
.subtle{color:var(--color-fg-subtle)}
.mono{font-size:var(--text-sm)}
code,pre{font-family:var(--font-mono);font-size:var(--text-sm)}
p code,td code{padding:1px 6px;border-radius:5px;background:var(--color-selected);color:var(--color-fg)}
.prose{max-width:var(--prose-max)}
.sr{position:absolute;width:1px;height:1px;padding:0;margin:-1px;overflow:hidden;clip:rect(0 0 0 0);white-space:nowrap;border:0}
.sr:focus,.sr:focus-visible{position:fixed;left:var(--space-4);top:var(--space-4);z-index:1000;
  width:auto;height:auto;padding:var(--space-2) var(--space-4);margin:0;overflow:visible;clip:auto;clip-path:none;
  white-space:normal;background:var(--color-overlay);color:var(--color-fg);border-radius:var(--radius-md);
  box-shadow:var(--shadow-md);font-weight:var(--weight-semibold);text-decoration:none}

/* ═══ kabuk */
.app{display:grid;grid-template-columns:var(--sidebar-w) minmax(0,1fr);min-height:100vh;min-height:100dvh}
.app.has-detail{grid-template-columns:var(--sidebar-w) minmax(0,1fr) var(--detail-w)}
.side{position:sticky;top:0;height:100vh;height:100dvh;display:flex;flex-direction:column;
  border-right:1px solid var(--color-border);background:var(--color-bg)}
.side-head{padding:18px 20px var(--space-4)}
.brand{display:flex;align-items:center;gap:10px;text-decoration:none;color:var(--color-fg)}
.brand-mark{width:26px;height:26px;flex:none;display:grid;place-items:center;color:var(--color-fg)}
.brand-mark svg{width:100%;height:100%;display:block}
.brand-name{font-size:17px;line-height:1.2;font-weight:750;letter-spacing:-.02em}
.side-nav{flex:1;overflow-y:auto;padding:0 var(--space-3) var(--space-3);display:flex;flex-direction:column;gap:var(--space-4);scrollbar-width:thin}
.nav-group{display:flex;flex-direction:column}
.nav-group>.eyebrow{padding:0 10px 4px;font-size:var(--text-xs);font-weight:var(--weight-normal);color:var(--color-fg-subtle)}
.nav-item{display:flex;align-items:center;gap:9px;min-height:var(--nav-item-h);padding:0 10px;border-radius:var(--radius-md);
  text-decoration:none;color:var(--color-fg-muted);font-size:14px;font-weight:520;white-space:nowrap}
.nav-item:hover{color:var(--color-fg)}
.nav-item[aria-current="page"]{background:var(--color-selected);color:var(--color-fg)}
.nav-item .ic{flex:none}
.nav-count{margin-left:auto;font-size:var(--text-xs);font-weight:var(--weight-medium);color:inherit}
.side-foot{padding:var(--space-3) 22px var(--space-4);display:grid;gap:var(--space-3);font-size:13.5px;color:var(--color-fg-subtle)}
.side-foot:empty{display:none}
.side-health{display:grid;gap:5px;color:inherit;text-decoration:none}
.side-health[hidden]{display:none}
.side-health b{color:var(--color-fg)}
.side-health:hover b,.side-logout:hover{color:var(--color-accent)}
.side-health small{font-size:var(--text-xs)}
.side-logout{color:inherit;text-decoration:none}
meter{width:100%;height:5px;border:0;border-radius:3px;overflow:hidden;background:var(--color-selected)}
meter::-webkit-meter-bar{height:5px;border:0;border-radius:3px;background:var(--color-selected)}
meter::-webkit-meter-optimum-value{background:var(--color-strong)}
meter::-moz-meter-bar{background:var(--color-strong)}
.main{min-width:0;display:flex;flex-direction:column;overflow-x:clip}
.content>*{min-width:0}
.topbar{position:sticky;top:0;z-index:20;height:var(--topbar-h);flex:none;display:flex;align-items:center;gap:var(--space-4);
  padding:0 var(--content-pad-x);background:var(--color-bg);border-bottom:1px solid var(--color-border)}
.topbar-search{display:flex;align-items:center;gap:10px;flex:0 1 460px;min-width:0;height:38px;padding:0 12px;
  border:0;border-radius:10px;background:var(--color-surface);box-shadow:inset 0 0 0 1px var(--color-border);
  color:var(--color-fg-subtle);font:inherit;text-align:left;cursor:pointer}
.topbar-search span{flex:1;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.topbar-search:hover{color:var(--color-fg);box-shadow:inset 0 0 0 1px var(--color-border-strong)}
.topbar-search .ic{flex:none}
.content{width:100%;max-width:var(--content-max);padding:20px var(--content-pad-x) var(--space-12)}
.topbar-clock{margin-left:auto;font-weight:var(--weight-semibold);color:var(--color-fg-muted);white-space:nowrap}
.topbar-palette{white-space:nowrap}
.topbar>.search-wrap{flex:0 1 460px;max-width:none;min-width:0}
main:focus{outline:0}
.crumbs{display:flex;align-items:center;gap:var(--space-2);min-width:0;margin-bottom:10px;font-size:var(--text-sm);color:var(--color-fg-subtle)}
.crumbs>*{white-space:nowrap}
.crumbs a{color:inherit;text-decoration:none}
.crumbs a:hover{color:var(--color-fg);text-decoration:underline}
.crumbs .here{color:var(--color-fg-muted);overflow:hidden;text-overflow:ellipsis}
.page-head{display:flex;align-items:flex-start;gap:var(--space-4);margin-bottom:20px}
.page-head>div:first-child{min-width:0}
.page-head .lede{margin:4px 0 0;color:var(--color-fg-muted);max-width:var(--prose-max)}
.page-head .actions{margin-left:auto;display:flex;gap:var(--space-2);flex:none;align-items:center;flex-wrap:wrap}

/* ═══ yerleşim */
.card{background:var(--color-surface);border-radius:var(--radius-lg);padding:var(--card-pad);box-shadow:var(--shadow-card)}
.card.flush{padding:0;overflow:hidden}
.card-head{display:flex;align-items:baseline;gap:var(--space-3);margin-bottom:var(--space-3)}
.card-head h3,.card-head .h3{min-width:0}
.card-head .actions{margin-left:auto;display:flex;gap:var(--space-2);align-items:center;flex:none;text-align:right}
.stack{display:flex;flex-direction:column;gap:14px}
.stack>*{min-width:0}
.stack-sm{display:flex;flex-direction:column;gap:var(--space-2)}
.row{display:flex;align-items:center;gap:var(--space-2);flex-wrap:wrap}
.row.tight{gap:6px}
.spacer{margin-left:auto}
.split{display:grid;grid-template-columns:minmax(0,2fr) minmax(300px,1fr);gap:14px;align-items:start}
.halves{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:14px;align-items:stretch}
.halves>*{height:100%}
.grid{display:grid;gap:14px}
.grid-auto{display:grid;grid-template-columns:repeat(auto-fill,minmax(280px,1fr));gap:14px}

/* Özet sayılar: tek yüzey, ince çizgiyle bölünür. */
.kpis{display:grid;grid-template-columns:repeat(auto-fit,minmax(200px,1fr));gap:1px;overflow:hidden;
  border-radius:var(--radius-lg);background:var(--color-border);box-shadow:var(--shadow-card)}
.kpis:has(> :nth-child(4):last-child){grid-template-columns:repeat(4,minmax(0,1fr))}
.kpis>*{background:var(--color-surface)}
.kpis .card{border-radius:0;box-shadow:none}
.kpis>a:hover .kpi-value{color:var(--color-accent)}
.kpi{display:flex;flex-direction:column;gap:2px;height:100%;padding:14px 18px}
.kpi-label{display:flex;align-items:center;gap:var(--space-2);font-size:var(--text-sm);color:var(--color-fg-muted)}
.kpi-label .ic{display:none}
.kpi-value{font-size:var(--text-3xl);line-height:var(--text-3xl-lh);letter-spacing:var(--text-3xl-ls);font-weight:var(--weight-bold);
  display:flex;align-items:baseline;gap:6px}
.kpi-unit{font-size:var(--text-sm);letter-spacing:0;color:var(--color-fg-subtle);font-weight:var(--weight-normal)}
.kpi-delta{display:flex;align-items:center;gap:6px;font-size:var(--text-xs);color:var(--color-fg-subtle)}
.kpi-delta b{font-weight:var(--weight-semibold)}
.kpi-delta.up b,.kpi-delta.up .ic{color:var(--color-strong)}
.kpi-delta.down b,.kpi-delta.down .ic{color:var(--color-contra)}
.card.metric{display:flex;flex-direction:column}
.card.metric>.chart,.card.metric>p:last-child{margin-top:auto}

/* ═══ etiketler: şekil + metin, dolgu yok */
.badge{display:inline-flex;align-items:center;gap:6px;font-size:var(--text-sm);line-height:20px;font-weight:var(--weight-semibold);
  white-space:nowrap;flex:none;color:var(--color-fg-muted)}
.badge .ic{flex:none}
.badge.strong,.badge.ok{color:var(--color-strong)}
.badge.partial,.badge.warn{color:var(--color-partial)}
.badge.single{color:var(--color-single)}
.badge.contra,.badge.bad{color:var(--color-contra)}
.badge.unverified{color:var(--color-unverified)}
.badge.accent{color:var(--color-accent)}
.badge.event::before,.badge.ok::before,.badge.warn::before,.badge.bad::before{content:"";width:8px;height:8px;flex:none;border-radius:50%;background:currentColor}
.badge.event.contra::before,.badge.bad::before{border-radius:1px;transform:rotate(45deg)}
.badge.sm{font-size:var(--text-xs)}
.badge-new{font-size:var(--text-xs);font-weight:var(--weight-bold);color:var(--color-strong)}
.badge-category{display:inline-flex;align-items:center;gap:7px;font-size:var(--text-sm);font-weight:var(--weight-semibold);color:var(--cat,var(--color-fg-muted))}
.badge-category::before{content:"";width:8px;height:8px;flex:none;border-radius:2px;background:currentColor}
.badge-region{font-size:var(--text-sm);color:var(--color-fg-subtle)}
.tier{font-size:var(--text-xs);color:var(--color-fg-subtle);font-weight:var(--weight-semibold);flex:none}
.source-pill{display:inline-flex;align-items:center;gap:6px;font-size:var(--text-sm);color:inherit}
.count{font-size:var(--text-sm);font-weight:var(--weight-medium);color:var(--color-fg-muted)}
.count.attention{color:var(--color-contra)}
/* Yayının baş harfleri. Renk adından türetilir; kaynağın duruşu hakkında bir şey söylemez. */
.logo{display:inline-grid;place-items:center;width:24px;height:24px;flex:none;border-radius:6px;
  font-size:10.5px;line-height:1;font-weight:750;font-style:normal;color:var(--color-logo-fg);background:var(--color-logo-0)}
.logo.l1{background:var(--color-logo-1)}.logo.l2{background:var(--color-logo-2)}.logo.l3{background:var(--color-logo-3)}
.logo.l4{background:var(--color-logo-4)}.logo.l5{background:var(--color-logo-5)}.logo.l6{background:var(--color-logo-6)}.logo.l7{background:var(--color-logo-7)}
.logos{display:flex;gap:3px;align-items:center}

/* Kanıt satırı: durum simgesi solda, metin kanıt zayıfladıkça soluklaşır. */
.ruled{position:relative;padding-left:20px}
.ruled::before{content:"";position:absolute;left:0;top:7px;width:9px;height:9px;border-radius:50%;background:var(--color-unverified)}
.ruled.strong::before{background:var(--color-strong)}
.ruled.accent::before{background:var(--color-accent)}
.ruled.partial::before{background:linear-gradient(90deg,var(--color-partial) 50%,transparent 50%);box-shadow:inset 0 0 0 1.5px var(--color-partial)}
.ruled.single::before{background:none;box-shadow:inset 0 0 0 2px var(--color-single)}
.ruled.contra::before{background:var(--color-contra);border-radius:1px;transform:rotate(45deg)}
.ruled.unverified::before{background:none;border:1.5px dashed var(--color-unverified)}
.ruled+.ruled{padding-top:var(--space-3);border-top:1px solid var(--color-border)}
.ruled+.ruled::before{top:19px}
.ruled.unverified>.claim-text,.ruled.single>.claim-text{color:var(--color-fg-muted)}
.claim-text{font-weight:var(--weight-medium)}

.fine{font-size:var(--text-xs);line-height:1.45}
p.fine{margin:10px 0 0}

/* ═══ düğmeler */
.btn{display:inline-flex;align-items:center;justify-content:center;gap:7px;min-height:var(--control-h);padding:0 15px;
  border:0;border-radius:10px;background:var(--color-selected);color:var(--color-fg);font:inherit;font-weight:620;cursor:pointer;
  text-decoration:none;white-space:nowrap;transition:transform var(--dur-press) var(--ease-out),background var(--dur-hover) var(--ease-out)}
.btn:hover:not(:disabled){background:color-mix(in srgb,var(--color-fg) 9%,var(--color-selected))}
.btn:active:not(:disabled){transform:scale(.98)}
.btn.primary{background:var(--color-fg);color:var(--color-bg)}
.btn.primary:hover:not(:disabled){background:color-mix(in srgb,var(--color-fg) 88%,var(--color-bg))}
.btn.ghost{background:transparent;color:var(--color-fg-muted)}
.btn.ghost:hover:not(:disabled){background:var(--color-selected);color:var(--color-fg)}
.btn.danger{background:var(--color-contra);color:var(--color-fg-on-accent)}
.btn.sm{min-height:32px;padding:0 11px;font-size:var(--text-sm);border-radius:8px}
.btn.icon{width:var(--control-h);padding:0;flex:none}
.btn.icon.sm{width:34px;min-height:34px}
.btn:disabled{opacity:.45;cursor:not-allowed}
.btn-row{display:flex;gap:var(--space-2);flex-wrap:wrap;align-items:center}
.segment{display:flex;gap:4px;max-width:100%;overflow-x:auto;scrollbar-width:none}
.segment::-webkit-scrollbar{display:none}
.segment a,.segment button{flex:none;display:inline-flex;align-items:center;min-height:34px;padding:0 12px;border:0;border-radius:8px;
  background:none;color:var(--color-fg-muted);font:inherit;font-weight:var(--weight-semibold);text-decoration:none;white-space:nowrap;cursor:pointer}
.segment a:hover,.segment button:hover{color:var(--color-fg)}
.segment a[aria-current],.segment button[aria-current]{background:var(--color-selected);color:var(--color-fg)}
.chip{display:inline-flex;align-items:center;gap:6px;min-height:32px;padding:0 11px;border:0;border-radius:8px;background:var(--color-selected);
  color:var(--color-fg-muted);font-size:var(--text-sm);text-decoration:none}
.chip:hover{color:var(--color-fg)}
.chip[aria-pressed="true"]{background:var(--color-fg);color:var(--color-bg)}

/* ═══ tablo */
.table-wrap{overflow-x:auto;overscroll-behavior-x:contain}
table{width:100%;border-collapse:collapse;font-size:var(--text-sm);line-height:1.45}
thead th{text-align:left;font-size:var(--text-sm);font-weight:var(--weight-normal);color:var(--color-fg-subtle);padding:8px 12px;
  border-bottom:1px solid var(--color-border);white-space:nowrap}
tbody td{padding:12px;border-bottom:1px solid var(--color-border);vertical-align:top}
tbody tr:last-child td{border-bottom:0}
tr>:first-child{padding-left:0}tr>:last-child{padding-right:0}
.card.flush tr>:first-child{padding-left:20px}.card.flush tr>:last-child{padding-right:20px}
tbody td a{display:inline-flex;align-items:center;min-height:24px}
tbody td .when{white-space:nowrap}
th.num,td.num{text-align:right;font-variant-numeric:lining-nums}
td .cell-sub{margin-top:2px;font-size:var(--text-xs);color:var(--color-fg-subtle)}

/* ═══ açılır panel, uyarı */
details.panel{overflow:hidden}
details.panel+details.panel{border-top:1px solid var(--color-border)}
details.panel>summary{display:flex;align-items:center;gap:var(--space-2);padding:11px 0;cursor:pointer;list-style:none;font-size:var(--text-sm)}
details.panel>summary::-webkit-details-marker{display:none}
details.panel>summary>.ic:last-child{margin-left:auto;flex:none;color:var(--color-fg-subtle);transition:transform var(--dur-pop) var(--ease-spring)}
details.panel[open]>summary>.ic:last-child{transform:rotate(90deg)}
details.panel>summary:hover{color:var(--color-accent)}
details.panel.quiet>summary{padding:6px 0;color:var(--color-fg-muted)}
.panel-body{padding:2px 0 14px}
.notice{display:flex;gap:11px;padding:13px 16px;border-radius:12px;background:var(--color-surface-sunken);font-size:var(--text-sm);line-height:1.5}
.notice .ic{flex:none;margin-top:2px;color:var(--color-fg-subtle)}
.notice.warn{background:var(--color-partial-subtle)}.notice.warn .ic{color:var(--color-partial)}
.notice.bad{background:var(--color-contra-subtle)}.notice.bad .ic{color:var(--color-contra)}
.notice.ok{background:var(--color-strong-subtle)}.notice.ok .ic{color:var(--color-strong)}
.notice p{margin:0}.notice p+p{margin-top:6px}

/* ═══ form */
.field{display:flex;flex-direction:column;gap:6px;max-width:480px}
.field[hidden]{display:none}
.field>label,.label,.form-label{font-size:var(--text-sm);font-weight:var(--weight-semibold)}
.field .hint{font-size:var(--text-xs);color:var(--color-fg-subtle)}
input[type=text],input[type=number],input[type=search],input[type=password],input[type=url],select,textarea{width:100%;font:inherit;padding:0 12px;
  height:var(--control-h);border:0;border-radius:10px;background:var(--color-surface-sunken);color:var(--color-fg);
  box-shadow:inset 0 0 0 1px var(--color-border-strong)}
textarea{height:auto;min-height:180px;padding:12px 14px;line-height:1.6;resize:vertical}
input:focus,select:focus,textarea:focus{outline:none;box-shadow:inset 0 0 0 2px var(--color-accent)}
input::placeholder,textarea::placeholder{color:var(--color-fg-subtle);opacity:1}
input:disabled,textarea:disabled,select:disabled{opacity:.55;cursor:not-allowed}
fieldset{border:0;border-radius:var(--radius-lg);margin:0;padding:var(--card-pad);background:var(--color-surface);box-shadow:var(--shadow-card)}
legend{float:left;width:100%;padding:0;margin-bottom:var(--space-3);font-size:var(--text-lg);font-weight:var(--weight-semibold)}
legend+*{clear:both}
.form-row{align-items:flex-end;gap:10px}
.form-row .field{flex:0 1 150px;min-width:0}
.form-row .field:has([type=url]){flex:1 1 320px;max-width:none}
.statement{padding:12px 14px;margin-top:10px;border-radius:var(--radius-md);background:var(--color-surface-sunken)}
.statement p{margin:4px 0 8px;font-weight:500}
.pick-list{max-height:340px;overflow:auto;margin:10px 0;border-block:1px solid var(--color-border)}
.pick-list small{display:block;color:var(--color-fg-subtle)}
.sources-table select{min-width:150px}
.source-tools{margin-bottom:12px}
.source-tools .search-wrap{max-width:280px}
.opt{display:flex;align-items:center;gap:10px;padding:6px 0;cursor:pointer}
.opt.inline{display:inline-flex;margin-right:var(--space-4)}
input[type=checkbox],input[type=radio]{width:17px;height:17px;margin:0;flex:none;accent-color:var(--color-accent);cursor:pointer}
.search-wrap{position:relative;display:flex;align-items:center;width:100%;max-width:340px}
.search-wrap .ic{position:absolute;left:12px;color:var(--color-fg-subtle);pointer-events:none}
.search-wrap input{padding-left:36px;box-shadow:inset 0 0 0 1px var(--color-border);background:var(--color-surface)}
.search-wrap input:focus{box-shadow:inset 0 0 0 2px var(--color-accent)}

/* ═══ çizelge, dağılım, grafik */
.timeline{list-style:none;margin:0;padding:0}
.timeline li{position:relative;padding:0 0 var(--space-4) var(--space-6);margin-left:4px;border-left:1px solid var(--color-border)}
.timeline li:last-child{padding-bottom:0;border-left-color:transparent}
.timeline li::before{content:"";position:absolute;left:-4px;top:7px;width:7px;height:7px;border-radius:50%;background:var(--color-fg-subtle)}
.timeline .when{font-size:var(--text-xs);color:var(--color-fg-subtle)}
.dist{display:flex;flex-direction:column;gap:10px}
.dist-row{display:grid;grid-template-columns:minmax(0,35%) 1fr auto;align-items:center;gap:var(--space-3);font-size:var(--text-sm)}
.dist-row .name{overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.track{height:6px;border-radius:3px;background:var(--color-selected);overflow:hidden}
.track>span{display:block;height:100%;border-radius:3px;background:var(--color-chart-1)}
.dist-row .val{font-weight:var(--weight-semibold)}
.chart{display:block;max-width:100%;overflow:visible}
.chart .grid{stroke:var(--color-border);stroke-width:1}
.chart .axis{fill:var(--color-fg-subtle);font-size:12px}
.chart .line{fill:none;stroke:var(--color-chart-1);stroke-width:2;stroke-linecap:round;stroke-linejoin:round}
.chart .area{fill:url(#pd-area)}.chart .bar{fill:var(--color-chart-1)}.chart .bar-track{fill:var(--color-selected)}
.spark{display:block}
.empty{display:flex;flex-direction:column;align-items:center;text-align:center;gap:var(--space-3);padding:var(--space-12) var(--space-6)}
.empty .ic{color:var(--color-fg-subtle)}
.empty p{margin:0;max-width:46ch;color:var(--color-fg-muted)}
.skeleton{background:var(--color-selected);border-radius:var(--radius-sm);animation:pulse 1.5s ease-in-out infinite}
@keyframes pulse{0%,100%{opacity:1}50%{opacity:.55}}
.pulse-dot{width:7px;height:7px;flex:none;border-radius:50%;background:var(--color-strong);display:inline-block}
.pulse-dot.flash{background:var(--color-accent)}
.signal-row{padding:11px 0;border-bottom:1px solid var(--color-border)}
.signal-row:first-of-type{padding-top:0}
.signal-row:last-of-type{border-bottom:0;padding-bottom:0}
.signal-row .row{flex-wrap:nowrap}
.signal-row .row>:first-child{min-width:0;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.signal-row .row>:last-child{flex:none}

/* Resmî göstergeler: tek şerit, hücreler çizgiyle ayrılır. */
.indicator-strip{display:grid;grid-template-columns:repeat(6,minmax(0,1fr));gap:1px;overflow:hidden;border-radius:var(--radius-lg);
  background:var(--color-border);box-shadow:var(--shadow-card)}
.indicator-strip:has(> :nth-child(5):last-child){grid-template-columns:repeat(5,minmax(0,1fr))}
.indicator-strip:has(> :nth-child(4):last-child){grid-template-columns:repeat(4,minmax(0,1fr))}
.indicator-strip:has(> :nth-child(3):last-child){grid-template-columns:repeat(3,minmax(0,1fr))}
.indicator-strip:has(> :nth-child(2):last-child){grid-template-columns:repeat(2,minmax(0,1fr))}
.indicator-strip:has(> :only-child){grid-template-columns:1fr}
.card.indicator-card{display:flex;flex-direction:column;min-width:0;padding:13px 15px 12px;border-radius:0;box-shadow:none}
.ind-name,.ind-value,.ind-note{margin:0}
.ind-name{display:flex;gap:6px;font-size:var(--text-sm);line-height:1.35;color:var(--color-fg-muted)}
.ind-name>span:first-child{overflow:hidden;display:-webkit-box;-webkit-line-clamp:2;-webkit-box-orient:vertical}
.ind-value{font-size:24px;line-height:1.3;font-weight:var(--weight-bold);letter-spacing:-.03em;white-space:nowrap;margin-top:2px}
.ind-value small{margin-left:4px;font-size:var(--text-xs);font-weight:var(--weight-normal);letter-spacing:0;color:var(--color-fg-subtle)}
.ind-note{margin-top:4px;font-size:var(--text-xs);line-height:1.4;color:var(--color-fg-subtle)}
.indicator-card .sparkline{align-self:flex-start;max-width:100%}

/* ═══ gündem */
.has-detail .content{max-width:1600px}
.feed-layout{display:grid;grid-template-columns:minmax(0,1fr);gap:20px}
.feed-layout>*{min-width:0}
.feed-toolbar{display:flex;flex-direction:column;gap:10px}
.feed-toolbar-row{display:flex;align-items:center;justify-content:space-between;gap:var(--space-3);min-width:0}
.feed-toolbar-row>.segment{min-width:0}
.feed-filters{border-radius:var(--radius-lg);background:var(--color-surface);box-shadow:var(--shadow-card);padding:16px 20px;margin-top:10px;display:grid;gap:14px}
.feed-filters[hidden]{display:none}
.feed-sort-group{display:inline-flex;gap:2px;flex-wrap:wrap}
.feed-sort-btn{display:inline-flex;align-items:center;gap:6px;min-height:32px;padding:0 10px;border-radius:8px;color:var(--color-fg-muted);
  font-size:var(--text-sm);font-weight:var(--weight-semibold);text-decoration:none}
.feed-sort-btn:hover{color:var(--color-fg)}
.feed-sort-btn[aria-current="true"]{background:var(--color-selected);color:var(--color-fg)}
.feed-mode-tagline{display:flex;align-items:center;gap:6px;font-size:var(--text-sm);color:var(--color-fg-subtle)}
.feed-mode-tagline .ic{display:none}
.feed-discovery-bar{display:grid;gap:10px}
.feed-discovery-section,.feed-filter-line{display:grid;grid-template-columns:84px minmax(0,1fr);gap:var(--space-2);align-items:baseline}
.feed-discovery-label{font-size:var(--text-sm);color:var(--color-fg-subtle)}
.feed-discovery-label .ic{display:none}
.feed-chip-group{display:flex;align-items:center;gap:4px;flex-wrap:wrap}
.feed-chip{display:inline-flex;align-items:center;min-height:30px;padding:0 10px;border-radius:8px;color:var(--color-fg-muted);
  font-size:var(--text-sm);font-weight:var(--weight-medium);white-space:nowrap;text-decoration:none}
.feed-chip:hover{color:var(--color-fg);background:var(--color-selected)}
.feed-chip[aria-current="true"],.feed-chip.active{background:var(--color-fg);color:var(--color-bg)}
.feed-filter-bar{display:flex;align-items:center;gap:var(--space-2);flex-wrap:wrap;min-width:0;max-width:100%}
.feed-select{width:auto;min-width:11rem;max-width:100%;height:36px;cursor:pointer}
.feed-active-tray{display:flex;align-items:center;gap:6px 14px;flex-wrap:wrap;font-size:var(--text-sm)}
.feed-active-tray-label{color:var(--color-fg-subtle)}
.feed-active-tray-label .ic{display:none}
.feed-active-pill{display:inline-flex;align-items:center;gap:4px}
.feed-active-pill b{font-weight:var(--weight-semibold)}
.feed-active-pill-remove{display:inline-grid;place-items:center;width:24px;height:24px;border-radius:6px;color:var(--color-fg-subtle)}
.feed-active-pill-remove:hover{color:var(--color-contra);background:var(--color-selected)}
.feed-new-banner{display:none;align-items:center;justify-content:center;gap:var(--space-2);width:100%;min-height:40px;border:0;border-radius:10px;
  background:var(--color-accent);color:var(--color-fg-on-accent);font:inherit;font-weight:620;cursor:pointer}
.feed-new-banner .pulse-dot{background:currentColor}
.page-head:has(+.feed-facts){margin-bottom:2px;align-items:center}
.feed-facts{display:flex;flex-wrap:wrap;gap:2px 16px;margin-bottom:18px;color:var(--color-fg-muted)}
.feed-facts a{color:inherit;text-decoration:none}
.feed-facts a:hover{color:var(--color-fg);text-decoration:underline}
.feed-facts b{color:var(--color-fg);font-weight:var(--weight-semibold)}

#cards{display:block;border-radius:var(--radius-lg);background:var(--color-surface);box-shadow:var(--shadow-card);overflow:hidden}
[data-event-id]+[data-event-id]{border-top:1px solid var(--color-border)}
.card.feed-card{position:relative;display:grid;grid-template-columns:minmax(0,1fr) auto;gap:3px 24px;padding:14px 22px;border-radius:0;box-shadow:none;background:none}
.feed-main{min-width:0}
.feed-meta{display:flex;align-items:center;flex-wrap:wrap;gap:2px 12px;font-size:var(--text-sm);color:var(--color-fg-subtle)}
.feed-card .h3{margin:2px 0;overflow-wrap:anywhere;font-size:17px;line-height:1.32;font-weight:650;letter-spacing:-.012em}
/* Bütün satır tıklanır; bağlantı başlıkta kalır. */
.feed-card .h3 a::after{content:"";position:absolute;inset:0}
.feed-card .h3 a:hover{text-decoration:none}
.feed-card .h3 a:focus-visible{outline:0}
.feed-card:has(.h3 a:focus-visible){outline:2px solid var(--color-accent);outline-offset:-2px}
.feed-card .claim-text{margin:0;font-weight:var(--weight-normal);font-size:14.5px;line-height:1.45;color:var(--color-fg-muted)}
.feed-aside{display:grid;justify-items:end;align-content:space-between;gap:6px;min-width:158px;font-size:var(--text-sm);color:var(--color-fg-subtle)}
.feed-card.is-selected{background:var(--color-selected)}
.feed-card .feed-graph{display:none}
[data-event-id]:first-child .feed-card{padding:20px 22px 18px}
[data-event-id]:first-child .feed-card .h3{margin:5px 0 6px;font-size:27px;line-height:1.16;letter-spacing:-.03em;font-weight:720}
[data-event-id]:first-child .feed-card .claim-text{font-size:16px}
[data-event-id]:first-child .feed-card .feed-graph{display:block;grid-column:1/-1;margin-top:12px}
.feed-compact .feed-card .claim-text,.feed-compact .feed-card .logos,.feed-compact .feed-card .feed-graph{display:none!important}
.feed-compact .feed-card,.feed-compact [data-event-id]:first-child .feed-card{padding:8px 22px}
.feed-compact .feed-card .h3,.feed-compact [data-event-id]:first-child .feed-card .h3{margin:0;font-size:var(--text-base);letter-spacing:0;line-height:1.4}
.card-new-highlight{animation:newCard 1.8s var(--ease-out)}
@keyframes newCard{0%,40%{background:var(--color-accent-subtle)}100%{background:transparent}}
.feed-more{display:flex;flex-direction:column;align-items:center;gap:var(--space-3);padding:var(--space-6) 0 0}
.feed-more p{margin:0;font-size:var(--text-sm)}

/* Haberin saat saat yayılması ve konu yoğunluğu: aynı çubuk. */
.bars{display:flex;align-items:flex-end;gap:5px;height:104px;margin:0 0 22px;padding:0;list-style:none}
.bars li{position:relative;flex:1;min-width:0;height:100%;display:flex;flex-direction:column;justify-content:flex-end;align-items:center;gap:2px}
.bars b{font-size:12.5px;line-height:1.3;font-weight:var(--weight-medium);color:var(--color-fg-subtle)}
.bars i{display:block;width:100%;min-height:2px;border-radius:2px;background:var(--cat,var(--color-accent))}
.bars em{position:absolute;top:calc(100% + 3px);font-style:normal;font-size:12.5px;line-height:1.3;color:var(--color-fg-subtle);white-space:nowrap}
.bars-title{margin:0 0 4px;font-size:var(--text-sm);color:var(--color-fg-subtle)}
.keys{display:flex;flex-wrap:wrap;gap:3px 14px;margin:0;padding:0;list-style:none;font-size:var(--text-sm);color:var(--color-fg-subtle)}
.keys li{display:flex;align-items:center;gap:6px}
.keys li::before{content:"";width:8px;height:8px;border-radius:2px;background:var(--cat)}

.feed-more-panels{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:14px}
.rise{display:grid;gap:11px;margin:0;padding:0;list-style:none}
.rise a{display:grid;grid-template-columns:minmax(0,1fr) auto;color:inherit;text-decoration:none;font-weight:var(--weight-medium)}
.rise a:hover span{color:var(--color-accent)}
.rise small{margin-left:8px;font-size:var(--text-xs);font-weight:var(--weight-normal);color:var(--color-fg-subtle)}
.rise i{position:relative;grid-column:1/-1;height:6px;margin-top:4px;border-radius:3px;background:linear-gradient(90deg,var(--color-chart-1) calc(var(--now)*100%),transparent 0)}
.rise i::after{content:"";position:absolute;left:calc(var(--before)*100%);top:-3px;width:2px;height:12px;background:var(--color-fg);box-shadow:0 0 0 2px var(--color-surface)}
.agenda{display:grid;gap:13px;margin:0;padding:0;list-style:none}
.agenda li{display:grid;grid-template-columns:54px minmax(0,1fr);gap:12px}
.agenda time{font-weight:650}
.agenda .late time{color:var(--color-contra)}
.agenda b{display:block;font-weight:var(--weight-semibold);line-height:1.35}
.agenda span{font-size:var(--text-sm);color:var(--color-fg-subtle)}
.pledges{display:grid;gap:12px;margin:0;padding:0;list-style:none}
.pledges p{margin:0;font-weight:var(--weight-medium);line-height:1.4}
.pledges div{display:flex;flex-wrap:wrap;justify-content:space-between;gap:0 10px;font-size:var(--text-sm);color:var(--color-fg-subtle)}

/* ═══ sağdaki ayrıntı */
.detail{position:sticky;top:0;height:100vh;height:100dvh;overflow-y:auto;overscroll-behavior:contain;scrollbar-width:thin;
  background:var(--color-surface);border-left:1px solid var(--color-border);padding:22px 24px 40px}
.detail h2.detail-title{margin:10px 0 7px;font-size:24px;line-height:1.2;letter-spacing:-.025em;font-weight:var(--weight-bold)}
.detail-title a{color:inherit;text-decoration:none}.detail-title a:hover{text-decoration:underline}
.detail-close{display:none}
.detail-top{display:flex;align-items:center;justify-content:space-between;gap:10px}
.detail-sum{margin:0;color:var(--color-fg-muted)}
.detail-facts{display:flex;justify-content:space-between;gap:10px;margin:16px 0 18px}
.detail-facts dt{font-size:var(--text-sm);color:var(--color-fg-subtle)}
.detail-facts dd{margin:0;font-size:18px;font-weight:680}
.detail-tabs{display:grid;grid-template-columns:repeat(3,1fr);padding:3px;border-radius:10px;background:var(--color-bg)}
.detail-tabs button{min-height:36px;border:0;border-radius:8px;background:none;color:var(--color-fg-muted);font:inherit;font-weight:620;cursor:pointer}
.detail-tabs button:hover{color:var(--color-fg)}
.detail-tabs [aria-selected="true"]{background:var(--color-selected);color:var(--color-fg)}
.detail h3{margin:20px 0 4px;font-size:var(--text-sm);line-height:1.5;letter-spacing:0;display:flex;justify-content:space-between;gap:10px}
.detail h3 small{font-weight:var(--weight-normal);color:var(--color-fg-subtle);font-size:var(--text-xs)}
.detail-open{width:100%;margin-top:20px}
.facts{margin:0;padding:0;list-style:none}
.facts>li+li{border-top:1px solid var(--color-border)}
.facts summary{display:grid;grid-template-columns:16px minmax(0,1fr);gap:11px;padding:11px 0;cursor:pointer;list-style:none;font-weight:var(--weight-medium);line-height:1.4}
.facts summary::-webkit-details-marker{display:none}
.facts summary:hover{color:var(--color-accent)}
.facts summary .ic{margin-top:2px}
.facts summary small{display:block;font-size:var(--text-sm);font-weight:var(--weight-normal);color:var(--color-fg-subtle)}
.facts .strong .ic{color:var(--color-strong)}.facts .accent .ic{color:var(--color-accent)}.facts .partial .ic{color:var(--color-partial)}
.facts .single .ic{color:var(--color-single)}.facts .contra .ic{color:var(--color-contra)}.facts .unverified .ic{color:var(--color-unverified)}
.facts .why{padding:0 0 14px 27px;font-size:var(--text-sm);color:var(--color-fg-muted)}
.facts .why p{margin:0 0 6px}
.outlets{margin:0;padding:0;list-style:none}
.outlets li{display:grid;grid-template-columns:24px minmax(0,1fr);gap:11px;padding:9px 0;font-size:14px;line-height:1.45;color:var(--color-fg-muted)}
.outlets b{color:var(--color-fg);font-weight:620;margin-right:8px}
.outlets a{color:inherit;text-decoration:none}.outlets a:hover{color:var(--color-fg);text-decoration:underline}
.outlets small{margin-left:8px;font-size:var(--text-xs);color:var(--color-fg-subtle)}
.detail[aria-busy]{opacity:.6;transition:opacity 120ms 150ms}
.detail .bars{margin-top:6px}
.detail [role=tabpanel]{padding-top:14px}
.detail [role=tabpanel][hidden]{display:none}
.detail [role=tabpanel]>.fine:first-child{margin:0}
.outlets time{color:var(--color-fg-subtle)}

.feed-tweet-box{margin-top:16px}
.tweet-paper{padding:14px 16px;border-radius:12px;background:var(--color-surface-sunken);box-shadow:inset 0 0 0 1px var(--color-border)}
.feed-tweet-textarea{display:block;width:100%;min-height:150px;height:auto;padding:0;border:0;border-radius:0;box-shadow:none!important;background:none;
  font-size:16.5px;line-height:1.5;resize:none;field-sizing:content}
.tweet-foot{display:flex;justify-content:space-between;gap:10px;margin-top:8px;font-size:var(--text-sm);color:var(--color-fg-subtle)}
.tweet-state{display:flex;justify-content:space-between;gap:10px;margin:0 0 8px}
.tweet-foot,.tweet-links{margin:8px 0 0}
.tweet-foot span:last-child{flex:none}
.tweet-links{display:flex;gap:18px;font-size:var(--text-sm)}
.feed-tweet-box .btn-row{margin-top:12px}
.feed-tweet-box .btn-row .btn{flex:1}
.angles{display:grid;grid-template-columns:1fr 1fr;gap:8px;margin-top:12px}

/* ═══ graf */
.graph-frame{border-radius:var(--radius-lg);overflow:hidden;background:var(--color-surface);box-shadow:var(--shadow-card)}
.graph-frame canvas{display:block;width:100%;height:340px;cursor:grab;touch-action:pan-y}
.graph-tools{display:flex;justify-content:space-between;align-items:center;gap:var(--space-3);padding:10px 14px;border-bottom:1px solid var(--color-border)}
.graph-tools select{width:auto;max-width:240px}
.graph-empty{padding:var(--space-12) var(--space-6);text-align:center}
.graph-empty p{margin:0 auto var(--space-2);max-width:52ch}
.inspector-title{margin:var(--space-3) 0;font-size:var(--text-base)}
.inspector-links{margin:0 0 var(--space-4);padding-left:18px;font-size:var(--text-sm);color:var(--color-fg-muted)}
.legend{margin:0;padding:0;list-style:none;display:grid;gap:var(--space-2);font-size:var(--text-sm);color:var(--color-fg-muted)}
.legend li{display:flex;align-items:center;gap:var(--space-2)}
.legend-dot{width:10px;height:10px;border-radius:50%;flex:none}.legend-line{width:16px;height:2px;flex:none}
.graph-node{cursor:pointer}
.graph-node:hover circle{stroke:var(--color-accent)}
.graph-links line:hover{stroke:var(--color-accent);stroke-width:2.5;opacity:1}
.diff-del{color:var(--color-contra);text-decoration:line-through}
.diff-ins{color:var(--color-strong);text-decoration:underline;text-decoration-thickness:1px}

/* ═══ pencereler, bildirim, arama */
.toast{position:fixed;left:50%;bottom:28px;z-index:2500;max-width:min(540px,calc(100vw - 32px));padding:12px 18px;border-radius:10px;
  background:var(--color-fg);color:var(--color-bg);font-weight:var(--weight-medium);opacity:0;visibility:hidden;transform:translate(-50%,12px);
  transition:transform var(--dur-pop) var(--ease-spring),opacity var(--dur-pop),visibility var(--dur-pop)}
.toast.show{opacity:1;visibility:visible;transform:translate(-50%,0)}
.ask{border:0;border-radius:var(--radius-xl);background:var(--color-overlay);color:var(--color-fg);padding:var(--space-6);width:min(440px,calc(100vw - 32px));box-shadow:var(--shadow-lg)}
.ask::backdrop,.shortcuts-backdrop,.cmd-backdrop,.side-backdrop{background:rgb(0 0 0/.55)}
.ask h2{margin:0 0 var(--space-2)}.ask p{margin:0 0 var(--space-4)}.ask textarea{min-height:88px}
.ask .btn-row{justify-content:flex-end;margin-top:var(--space-6)}
.shortcuts-backdrop,.cmd-backdrop{position:fixed;inset:0;z-index:2000;display:none;justify-content:center;padding:var(--space-4)}
.shortcuts-backdrop{align-items:center}
.cmd-backdrop{align-items:flex-start;padding-top:min(12vh,96px)}
.shortcuts-backdrop.open,.cmd-backdrop.open{display:flex}
.shortcuts-modal{width:100%;max-width:460px;padding:var(--space-6);border-radius:var(--radius-xl);background:var(--color-overlay);box-shadow:var(--shadow-lg)}
.shortcut-row{display:flex;justify-content:space-between;align-items:center;gap:12px;padding:7px 0}
.shortcut-key{padding:1px 7px;border-radius:5px;background:var(--color-selected);font-family:var(--font-body);font-size:12.5px;font-weight:var(--weight-semibold);white-space:nowrap}
.cmd-box{display:flex;flex-direction:column;width:100%;max-width:600px;overflow:hidden;border-radius:var(--radius-xl);background:var(--color-overlay);box-shadow:var(--shadow-lg)}
.cmd-header{display:flex;align-items:center;gap:12px;padding:14px 18px;border-bottom:1px solid var(--color-border)}
.cmd-header .ic{flex:none;color:var(--color-fg-subtle)}
input[type=text].cmd-input{flex:1;height:28px;padding:0;border-radius:0;background:none;box-shadow:none;font-size:17px}
.cmd-body{max-height:min(420px,60vh);overflow-y:auto;padding:var(--space-2)}
.cmd-group-label{padding:10px 12px 4px;font-size:var(--text-xs);color:var(--color-fg-subtle)}
.cmd-item{display:flex;align-items:center;justify-content:space-between;gap:12px;min-height:38px;padding:0 12px;border-radius:var(--radius-md);color:var(--color-fg);text-decoration:none;font-weight:var(--weight-medium)}
.cmd-item:hover,.cmd-item.selected{background:var(--color-selected)}
.cmd-item-left{min-width:0;display:flex}
.cmd-item-left span{overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.cmd-item-hint{flex:none;max-width:45%;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;font-size:var(--text-sm);font-weight:var(--weight-normal);color:var(--color-fg-subtle)}
.cmd-empty{padding:var(--space-6) var(--space-4);text-align:center;color:var(--color-fg-subtle)}
.cmd-footer{display:flex;justify-content:space-between;padding:10px 18px;border-top:1px solid var(--color-border);font-size:var(--text-xs);color:var(--color-fg-subtle)}
.mobile-menu-btn,.side-backdrop{display:none}
.responsive-table{display:block;width:100%;overflow-x:auto;-webkit-overflow-scrolling:touch}

/* ═══ giriş */
.login-wrap{min-height:100vh;min-height:100dvh;display:grid;place-items:center;padding:var(--space-4)}
.login-card{width:100%;max-width:400px}
.login-brand{display:flex;align-items:center;gap:12px;margin-bottom:var(--space-2)}
.login-title{font-size:28px}
.login-sub{margin-bottom:var(--space-8);color:var(--color-fg-muted)}
.login-alert{display:flex;align-items:center;gap:10px;margin-bottom:var(--space-4);padding:12px 14px;border-radius:10px;background:var(--color-contra-subtle);color:var(--color-contra);font-weight:var(--weight-medium)}
.login-alert-icon{display:flex}
.login-field{margin-bottom:var(--space-4)}
.login-label{display:block;margin-bottom:var(--space-2);font-weight:var(--weight-semibold)}
.login-hint{margin:8px 0 0;font-size:var(--text-sm);color:var(--color-fg-subtle)}
.login-input{height:46px!important}
.login-btn{width:100%;min-height:46px;border:0;border-radius:10px;background:var(--color-fg);color:var(--color-bg);font:inherit;font-weight:650;cursor:pointer}
.login-foot{display:flex;justify-content:space-between;margin-top:var(--space-6);font-size:var(--text-sm);color:var(--color-fg-subtle)}

/* ═══ ekran genişlikleri */
@media (min-width:1760px){
  :root{--detail-w:460px}
  .feed-layout{grid-template-columns:minmax(0,1fr) 340px;align-items:start}
  .feed-layout>.feed-wide{grid-column:1/-1}
  .feed-more-panels{grid-template-columns:minmax(0,1fr)}
}
@media (max-width:1380px){
  :root{--detail-w:360px}
  .has-detail .indicator-strip:has(> :nth-child(5)){grid-template-columns:repeat(3,minmax(0,1fr))}
  .has-detail .card.feed-card{grid-template-columns:minmax(0,1fr)}
  .has-detail .feed-aside{display:flex;align-items:center;flex-wrap:wrap;gap:6px 12px;margin-top:5px;min-width:0}
}
@media (max-width:1100px){
  .app,.app.has-detail{grid-template-columns:minmax(0,1fr)}
  .side{position:fixed;left:0;top:0;bottom:0;width:272px;z-index:1500;visibility:hidden;transform:translateX(-100%);
    transition:transform var(--dur-pop) var(--ease-out),visibility 0s var(--dur-pop)}
  .side.open{visibility:visible;transform:none;transition:transform var(--dur-pop) var(--ease-out);box-shadow:var(--shadow-lg)}
  .side-backdrop{position:fixed;inset:0;z-index:1400;display:block;opacity:0;pointer-events:none;transition:opacity var(--dur-pop) var(--ease-out)}
  .side-backdrop.open{opacity:1;pointer-events:auto}
  .mobile-menu-btn{display:inline-flex}
  .detail{display:none}
  .detail.open{display:block;position:fixed;inset:0;z-index:1200;border:0}
  .detail-close{display:inline-flex;margin:-6px 0 10px -11px}
  body.detail-lock{overflow:hidden}
  .split{grid-template-columns:minmax(0,1fr)}
  .split>*{position:static!important}
}
@media (max-width:768px){
  :root{--content-pad-x:16px;--card-pad:16px}
  .halves,.feed-more-panels{grid-template-columns:minmax(0,1fr)}
  .page-head,.page-head:has(+.feed-facts){flex-direction:column;align-items:flex-start;gap:var(--space-3)}
  .feed-toolbar-row>.segment{flex:1 1 0}
  .feed-toolbar-row>.btn{flex:none}
  .feed-toolbar-row:has(>.btn)>.segment{mask-image:linear-gradient(90deg,black calc(100% - 28px),transparent)}
  .feed-toolbar-row:has(.feed-mode-tagline){flex-wrap:wrap;gap:4px var(--space-3)}
  .feed-toolbar-row:has(.feed-mode-tagline)>.segment{flex:0 1 auto}
  .source-tools{flex-wrap:wrap}
  .source-tools>.segment{flex:1 1 100%}
  .source-tools .search-wrap{max-width:none}
  .page-head .actions{margin-left:0;width:100%}
  .topbar{gap:var(--space-2)}
  .topbar-search,.topbar>.search-wrap{flex:1}
  .topbar kbd,.topbar-clock,.topbar-palette{display:none}
  .kpis,.kpis:has(> :nth-child(4):last-child){grid-template-columns:repeat(2,minmax(0,1fr))}
  .indicator-strip,.has-detail .indicator-strip:has(> :nth-child(5)),.indicator-strip:has(> :nth-child(n+2):last-child){display:flex;overflow-x:auto;
    scroll-snap-type:x proximity;scrollbar-width:none}
  .indicator-strip>*{flex:1 0 156px;scroll-snap-align:start}
  .card.feed-card{grid-template-columns:minmax(0,1fr);padding:14px 16px}
  .feed-aside{display:flex;align-items:center;flex-wrap:wrap;gap:6px 12px;margin-top:5px;min-width:0}
  .table-cards thead{display:none}
  .table-cards tbody td{position:relative;display:block;text-align:left}
  .table-cards tbody td[data-label]:not([data-label=""]){padding-left:36%!important}
  .table-cards tbody td::before{content:attr(data-label);position:absolute;left:0;width:33%;color:var(--color-fg-subtle)}
  .table-cards tbody td[data-label=""]::before{display:none}
}
@media (max-width:640px){
  .grid{grid-template-columns:minmax(0,1fr)!important}
  .btn{min-height:44px;min-width:44px}
  .btn.sm{min-height:38px}
  .segment a,.segment button{min-height:40px}
  input[type=text],input[type=number],input[type=search],input[type=password],input[type=url],select,textarea{font-size:16px}
  .table-cards tbody{display:flex;flex-direction:column}
  .table-cards tr{display:flex;flex-direction:column;padding:12px 0;border-bottom:1px solid var(--color-border)}
  .card.flush .table-cards tr{padding-inline:16px}
  .table-cards tr:last-child{border-bottom:0}
  .table-cards td{padding:3px 0!important;border:0!important}
  .feed-discovery-section,.feed-filter-line{grid-template-columns:minmax(0,1fr)}
  [data-event-id]:first-child .feed-card .h3{font-size:24px}
  .bars{gap:3px}
}
@media (prefers-reduced-motion:reduce){
  *,*::before,*::after{animation-duration:.01ms!important;animation-iteration-count:1!important;transition-duration:.01ms!important;scroll-behavior:auto!important}
}
@media print{
  .side,.topbar,.detail,.btn,.actions,.search-wrap,#pd-theme{display:none!important}
  .app,.main{display:block!important}
  .content{padding:0!important;max-width:none!important}
  .card{box-shadow:none!important;border:1px solid var(--color-border)!important}
}
"""
