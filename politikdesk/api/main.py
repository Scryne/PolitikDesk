"""FastAPI uygulaması (F0-12).

Faz 0'da yalnızca sağlık uçları var — `docker compose up` ile tüm
servislerin ayağa kalktığı G0 koşulunu doğrulanabilir kılmak için.
"""

from __future__ import annotations

from contextlib import asynccontextmanager
from functools import lru_cache
from pathlib import Path
from typing import Any
from urllib.parse import quote, urlsplit

import psycopg
from fastapi import FastAPI, Request, Response
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.middleware.base import BaseHTTPMiddleware

from politikdesk import __version__
from politikdesk.admin.calendar import router as admin_calendar_router
from politikdesk.admin.events import router as admin_events_router
from politikdesk.admin.router import router as admin_router
from politikdesk.api.ingest import router as ingest_router
from politikdesk.config import get_settings
from politikdesk.observability import configure_logging, configure_sentry, get_logger
from politikdesk.web.accountability_view import router as accountability_router
from politikdesk.web.api import router as web_api_router
from politikdesk.web.archive_view import router as archive_router
from politikdesk.web.auth_view import router as auth_router
from politikdesk.web.briefing import router as briefing_router
from politikdesk.web.comparison_view import router as comparison_router
from politikdesk.web.draft import router as draft_router
from politikdesk.web.event import router as event_router
from politikdesk.web.feed import router as feed_router
from politikdesk.web.graph_view import router as graph_router
from politikdesk.web.memory_view import router as memory_router
from politikdesk.web.metrics_dashboard import router as metrics_router
from politikdesk.web.onboarding import router as onboarding_router
from politikdesk.web.promises_view import router as promises_router
from politikdesk.web.security import (
    SESSION_COOKIE,
    set_session_cookie,
    strip_token,
    tokens_match,
)
from politikdesk.web.sources_view import router as sources_view_router
from politikdesk.web.ui.nonce import new_nonce, reset_nonce, set_nonce
from politikdesk.web.war_room import router as war_room_router

log = get_logger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):  # noqa: ANN201, ARG001
    settings = get_settings()
    configure_logging(settings)
    sentry_on = configure_sentry(settings)
    log.info("api_started", env=settings.env, version=__version__, sentry=sentry_on)
    yield
    log.info("api_stopped")


app = FastAPI(
    title="PolitikDesk API",
    version=__version__,
    description="Makro ekonomi gündemi için kanıt temelli editoryal çalışma masası.",
    lifespan=lifespan,
)

# Arayüz varlıkları: kendi barındırdığımız woff2'ler (DESIGN.md “Typography”).
#
# Harici font CDN'i BRIEF kırmızı çizgisidir: üçüncü taraf isteği hem G3 #7
# (olay sayfası p95 < 1,5 sn) için ekstra DNS+TLS gecikmesi, hem de arayüzün
# çalışması için dışarıya bağımlılık demek. Dosyalar `politikdesk/` içinde
# olduğu için `Dockerfile`'ın `COPY politikdesk ./politikdesk` satırıyla
# imaja giriyor — ayrı bir `COPY` gerekmiyor (bkz. tests/test_packaging.py).
#
# `immutable` güvenli: dosya adları içerik değişirse değişir (font sürümü
# yükseltilirse yeni dosya adı gelir).
_STATIC_DIR = Path(__file__).resolve().parent.parent / "web" / "static"
app.mount(
    "/static",
    StaticFiles(directory=_STATIC_DIR),
    name="static",
)

# Faz 1 router'ları
app.include_router(admin_router)
app.include_router(sources_view_router)
app.include_router(admin_events_router)
app.include_router(admin_calendar_router)
app.include_router(ingest_router)

# Faz 3 — arayüz ve editoryal katman.
# Sıra önemlidir: `event_router` "/event/{id}" gibi somut yolları,
# `feed_router` ise "/" kökünü tanımlar. FastAPI ilk eşleşeni kullanır.
app.include_router(feed_router)
app.include_router(war_room_router)
app.include_router(event_router)
app.include_router(draft_router)
app.include_router(briefing_router)
app.include_router(onboarding_router)
app.include_router(metrics_router)
app.include_router(accountability_router)
app.include_router(comparison_router)
app.include_router(memory_router)
app.include_router(graph_router)
app.include_router(promises_router)
app.include_router(archive_router)
app.include_router(auth_router)
app.include_router(web_api_router)


@app.get("/metrics", response_class=Response, include_in_schema=False)
def prometheus_metrics() -> Response:
    """Prometheus / OpenMetrics standart telemetri ucu."""
    from politikdesk.api.metrics_exporter import generate_prometheus_metrics

    return Response(
        content=generate_prometheus_metrics(),
        media_type="text/plain; version=0.0.4; charset=utf-8",
    )



@app.get("/livez", response_class=JSONResponse, include_in_schema=False)
def liveness_probe() -> JSONResponse:
    """Liveness probe (K8s/Docker): Süreç ayakta mı?"""
    return JSONResponse(content={"status": "alive", "version": __version__})


@app.get("/readyz", response_class=JSONResponse, include_in_schema=False)
def readiness_probe() -> JSONResponse:
    """Readiness probe (K8s/Docker): Veritabanı ve Redis hazır mı?"""
    from politikdesk.db import connection

    db_ok = False
    try:
        with connection() as conn, conn.cursor() as cur:
            cur.execute("SELECT 1;")
            cur.fetchone()
            db_ok = True
    except Exception as e:
        log.warning("readiness_db_failed", error=str(e))

    redis_ok = False
    try:
        from politikdesk.sre_metrics import get_redis_client
        client = get_redis_client()
        if client and client.ping():
            redis_ok = True
    except Exception as e:
        log.warning("readiness_redis_failed", error=str(e))

    if db_ok and redis_ok:
        return JSONResponse(
            content={"status": "ready", "database": "ok", "redis": "ok"},
            status_code=200,
        )
    return JSONResponse(
        content={
            "status": "not_ready",
            "database": "ok" if db_ok else "unavailable",
            "redis": "ok" if redis_ok else "unavailable",
        },
        status_code=503,
    )


# ─────────────────────────── kimlik doğrulama (I01 — denetim düzeltmesi)
#
# `PD_API_TOKEN` ayarlıysa tüm istekler bu belirteci taşımalıdır.
# Sağlık uçları (`/health/*`, `/livez`, `/readyz`) ve statik varlıklar (`/static/*`) muaftır —
# Docker/K8s probları ve tarayıcı CSS/font istekleri belirteç taşımaz.
#
# Belirteç boşsa (varsayılan) middleware hiçbir şey yapmaz: geliştirme
# ortamında kimlik doğrulama gereksizdir ve eklenmesi mevcut akışları
# bozardı. Üretimde `.env`'ye `PD_API_TOKEN=<uzun-rastgele-dize>` yazmak
# yeterlidir.
# Tam yol eşleşmesi: `startswith("/login")` ileride eklenecek `/login-gecmisi`
# gibi bir yolu da sessizce herkese açardı. `/metrics` muaf DEĞİL: kuyruk
# derinliği ve LLM harcaması taşır; Prometheus `authorization` ayarıyla
# belirteci gönderir (README, "Kimlik doğrulama").
_AUTH_EXEMPT_PATHS = frozenset(
    {"/livez", "/readyz", "/version", "/favicon.ico", "/robots.txt", "/login", "/logout"}
)
_AUTH_EXEMPT_PREFIXES = ("/health/", "/static/")


def _auth_exempt(path: str) -> bool:
    return path in _AUTH_EXEMPT_PATHS or path.startswith(_AUTH_EXEMPT_PREFIXES)


def _login_redirect(request: Request) -> RedirectResponse:
    target = strip_token(request.url.path, request.url.query)
    return RedirectResponse(url=f"/login?next={quote(target)}", status_code=303)


class _TokenAuthMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next):  # noqa: ANN201
        token = get_settings().api_token
        if not token or _auth_exempt(request.url.path):
            return await call_next(request)

        # İki yol desteklenir: `Authorization: Bearer <token>` ve
        # `X-API-Token: <token>`. İkincisi programatik istemciler için
        # daha basittir (curl -H "X-API-Token: ...").
        path = request.url.path
        auth_header = request.headers.get("authorization", "").strip()
        provided = ""
        if auth_header.lower().startswith("bearer "):
            provided = auth_header[7:].strip()
        provided = provided or request.headers.get("x-api-token", "").strip()

        query_token = request.query_params.get("token", "")
        from_query = not provided and bool(query_token) and tokens_match(query_token, token)
        if from_query:
            provided = query_token
        provided = (
            provided
            or request.cookies.get(SESSION_COOKIE)
            or request.cookies.get("token")
            or query_token
        )

        is_browser = "text/html" in request.headers.get("accept", "")
        wants_login = is_browser and not path.startswith(("/api/", "/ingest/"))

        if not provided:
            if wants_login:
                return _login_redirect(request)
            return JSONResponse(
                status_code=401,
                content={
                    "detail": "Kimlik doğrulama gerekli. "
                    "Authorization: Bearer <token> veya "
                    "X-API-Token başlığı ekleyin."
                },
            )
        if not tokens_match(provided, token):
            if wants_login:
                return _login_redirect(request)
            return JSONResponse(
                status_code=403,
                content={"detail": "Geçersiz belirteç."},
            )

        response: Response
        if from_query and wants_login and request.method == "GET":
            # Belirteç adres çubuğunda, geçmişte ve `Referer`'da kalmasın:
            # çereze yazılır, tarayıcı temiz adrese gönderilir.
            response = RedirectResponse(url=strip_token(path, request.url.query), status_code=303)
        else:
            response = await call_next(request)
        if from_query:
            set_session_cookie(response, token, secure=request.url.scheme == "https")
        return response


def _same_origin(source: str, host_header: str) -> bool:
    """Origin/Referer bu sunucuya mı ait?

    Çözümlenemeyen ya da konaksız kaynak (`Origin: null`: kum havuzlu iframe,
    `data:` sayfası) aynı köken SAYILMAZ. Kapı da karşılaştırılır: çerezler
    kapı ayırmaz, yani aynı makinedeki başka bir uygulama (localhost:3000)
    oturum çerezini taşıyan bir istek gönderebilir. Host başlığında kapı yoksa
    (ters vekil çoğu zaman atar) yalnız ad karşılaştırılır.
    """
    try:
        src, dst = urlsplit(source), urlsplit(f"//{host_header}")
        src_port = src.port or {"http": 80, "https": 443}.get(src.scheme)
        dst_port = dst.port
    except ValueError:
        return False
    if not src.hostname or not dst.hostname or src.hostname != dst.hostname:
        return False
    return dst_port is None or dst_port == src_port


class _CSRFProtectionMiddleware(BaseHTTPMiddleware):
    """CSRF koruması (I06 — denetim düzeltmesi, D02/D04 ile güçlendirildi).

    Tarayıcıdan gelen durum değiştiren (POST/PUT/DELETE/PATCH) isteklerde
    Origin/Referer başlığının sunucu adresiyle (Host) eşleştiğini doğrular.
    Farklı bir kaynaktan (cross-origin) gelen istekler 403 ile reddedilir.

    D02 düzeltmesi: Web UI rotalarında Origin/Referer başlığı YOKSA istek
    reddedilir. Programatik API rotalarında (`/api/`, `/ingest/`) ise
    Origin başlığı yoksa (CLI/curl istemcileri) geçişe izin verilir,
    ancak Origin başlığı VARSA Host ile mutlaka eşleşmelidir.

    D04 düzeltmesi: `X-API-Token` veya `Authorization: Bearer` taşıyan
    istekler muaf tutulur — bu istemciler kimliklerini açık bir sırdan
    kanıtlamıştır ve CSRF'e açık değildir.
    """

    _SAFE_METHODS = ("GET", "HEAD", "OPTIONS", "TRACE")
    _NO_ORIGIN_ALLOWED_PREFIXES = ("/api/", "/ingest/", "/health/", "/static/", "/login", "/logout")

    async def dispatch(self, request: Request, call_next):  # noqa: ANN201
        if request.method in self._SAFE_METHODS:
            return await call_next(request)

        # D04: belirteç taşıyan istekler CSRF'e açık değildir — çerez
        # tabanlı oturum yok, sır bizzat istekte taşınıyor.
        if request.headers.get("x-api-token") or (
            request.headers.get("authorization", "").strip().lower().startswith("bearer ")
        ):
            return await call_next(request)

        origin = request.headers.get("origin")
        referer = request.headers.get("referer")
        source = origin or referer
        path = request.url.path

        if source:
            host = request.headers.get("x-forwarded-host") or request.headers.get("host", "")
            if not _same_origin(source, host):
                log.warning(
                    "csrf_origin_mismatch",
                    origin=source,
                    host=host,
                    path=path,
                )
                return JSONResponse(
                    status_code=403,
                    content={"detail": "Cross-origin istek reddedildi (CSRF koruması)."},
                )
        else:
            # D02: Origin/Referer yoksa HTML/Form arayüzü rotalarında (ör. /admin, /drafts)
            # istek reddedilir; yalnızca programatik API rotalarına izin verilir.
            if not any(path.startswith(prefix) for prefix in self._NO_ORIGIN_ALLOWED_PREFIXES):
                log.warning(
                    "csrf_no_origin",
                    method=request.method,
                    path=path,
                )
                return JSONResponse(
                    status_code=403,
                    content={"detail": "Origin veya Referer başlığı gerekli (CSRF koruması)."},
                )

        return await call_next(request)


# İçerik Güvenliği Politikası (CSP).
#
# Bu politika ürünün ZATEN verdiği bir sözü tarayıcı tarafında ZORLAR:
# "sıfır harici CSS/CDN" (DESIGN.md “Typography”, README teknoloji yığını).
# Söz şimdiye dek yalnızca disiplinle tutuluyordu; `default-src 'self'`
# ile artık bir CDN bağlantısı yanlışlıkla eklenirse tarayıcı reddeder ve
# hata konsola düşer — gözden kaçmaz.
#
# Asıl kazanç şu üç direktifte:
#   connect-src 'self'  — XSS başarılı olsa bile veri dışarı sızdıramaz
#   object-src  'none'  — eklenti tabanlı kaçış yolu kapalı
#   base-uri    'self'  — <base> enjeksiyonuyla göreli yolların
#                         kaçırılması engellenir
#
# `img-src` `data:` kabul eder: satır içi SVG ikonlar ve kanıt kartı.
#
# ── script-src: `'unsafe-inline'` KALDIRILDI (Faz 7 / ADR-011) ──
#
# Eskiden `script-src 'self' 'unsafe-inline'` idi ve bu, CSP'nin XSS'e karşı
# koruyan tek direktifini pratikte ETKİSİZ kılıyordu: enjekte edilen bir
# `<script>` bloğu da tam olarak "satır içi script"tir, tarayıcı ikisini
# ayırt edemez. Artık her istek kendi nonce'unu alır ve yalnızca o nonce'u
# taşıyan iki sunucu-üretimi blok çalışır.
#
# `style-src 'unsafe-inline'` KASITLI OLARAK DURUYOR ve Faz 7 kapsamı
# dışındadır: depo boyunca yüzlerce `style="..."` ÖZNİTELİĞİ var, nonce
# öznitelik stillerini kapsamaz — onlar için `'unsafe-hashes'` gerekirdi ki
# o ayrı ve daha büyük bir iştir. Stil enjeksiyonu script yürütmez; risk
# sınıfı farklıdır. Bilinen sınırlama olarak ADR-011'de kayıtlıdır.
_CSP_TEMPLATE: str = "; ".join(
    (
        "default-src 'self'",
        "script-src 'self' 'nonce-{nonce}'",
        "style-src 'self' 'unsafe-inline'",
        "img-src 'self' data:",
        "font-src 'self'",
        "connect-src 'self'",
        "form-action 'self'",
        "base-uri 'self'",
        "object-src 'none'",
        "frame-ancestors 'self'",
    )
)


class _SecurityHeadersMiddleware(BaseHTTPMiddleware):
    """Güvenlik başlıkları middleware'i (OWASP standardı).

    Nonce'u BU middleware üretir ve yığının en dışında durur (en son
    `add_middleware` edilen en dışta koşar). İki sonucu var:

      * Nonce, `call_next` ÇAĞRILMADAN ÖNCE bağlama yazılır; böylece içeride
        çalışan rota işleyicisi `shell.page()` üzerinden aynı değeri okur ve
        başlıktaki nonce ile HTML'deki nonce aynı isteğe ait olur.
      * İçerideki auth/CSRF middleware'leri erken 401/403 döndürdüğünde bile
        başlıklar eklenir (mevcut regresyon testi bunu kilitliyor).
    """

    async def dispatch(self, request: Request, call_next):  # noqa: ANN201
        nonce = new_nonce()
        token = set_nonce(nonce)
        try:
            response: Response = await call_next(request)
        finally:
            # Bağlamı her koşulda geri al: bir isteğin nonce'u, olay
            # döngüsünde sırayı devralan bir sonraki işe sızmamalı.
            reset_nonce(token)
        if request.url.path == "/static/sw.js":
            # Betik `/static/` altında durur ama bütün sayfalarda çevrimdışı ekranı o gösterir.
            response.headers["Service-Worker-Allowed"] = "/"
            response.headers["Cache-Control"] = "no-cache"
        return _with_security_headers(response, nonce)


def _with_security_headers(response: Response, nonce: str) -> Response:
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "SAMEORIGIN"
    response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
    response.headers["X-XSS-Protection"] = "1; mode=block"
    response.headers["Permissions-Policy"] = "geolocation=(), camera=(), microphone=()"
    response.headers["Content-Security-Policy"] = _CSP_TEMPLATE.format(nonce=nonce)
    response.headers["Cross-Origin-Opener-Policy"] = "same-origin"
    return response


app.add_middleware(_TokenAuthMiddleware)
app.add_middleware(_CSRFProtectionMiddleware)
app.add_middleware(_SecurityHeadersMiddleware)


# ─────────────────────────────────────────── hata sayfaları (“States”)
#
# FastAPI'nin varsayılanı `{"detail": "..."}` JSON'ıdır. Bir API için doğru,
# bir EKRAN için değil: `/event/999999` yazan kullanıcı çıplak JSON görüyor
# ve geri dönüş yolu bulamıyordu (“States”: "404: geri dönüş yolu ver").
#
# Ayrım yola göre yapılır, `Accept` başlığına göre değil: `/api/*` her
# zaman JSON döner (JS uçları ona güvenir), gerisi HTML. Başlığa bakmak
# `fetch()`'in gönderdiği `*/*` yüzünden JS'e de HTML döndürürdü.
_ERROR_COPY: dict[int, tuple[str, str]] = {
    403: ("Bu sayfa için yetkin yok", "Erişim gerekiyorsa yönetici hesabından açılmalı."),
    404: (
        "Aradığın kayıt yok",
        "Adres yanlış olabilir ya da kayıt birleştirilmiş/silinmiş olabilir. "
        "Gündemden yeniden başlayabilirsin.",
    ),
    500: (
        "Bir şeyler ters gitti",
        "Sunucu bu isteği tamamlayamadı. Birkaç saniye sonra tekrar dene; "
        "sürerse boru hattı panosunda bir arıza görünüyor olabilir.",
    ),
    503: (
        "Veritabanına ulaşılamıyor",
        "Kayıtlar silinmedi, şu an okunamıyor. Birkaç saniye sonra sayfayı yenile; "
        "sürerse PostgreSQL servisinin çalıştığını denetle.",
    ),
}


def _wants_json(request: Request) -> bool:
    """JSON mı HTML mi?

    `/admin/` altında ikisi karışık: `/admin/metrics` bir EKRAN, ama
    `/admin/metrics/history` bir JSON ucu — yol kalıbıyla ayırmak
    (`/` ile bitiyor mu?) kırılgan olurdu ve yeni bir uç eklendiğinde
    sessizce yanlış tarafa düşerdi.

    Doğru ayrım istemcinin ne istediğidir: tarayıcı gezinmesi `Accept`
    başlığında `text/html` gönderir, `fetch()` `*/*` gönderir. `/api/*`
    her koşulda JSON döner — JS uçları buna güvenir ve bir gün tarayıcıda
    açılsalar bile sözleşmeleri değişmemeli.
    """
    if request.url.path.startswith("/api/"):
        return True
    return "text/html" not in request.headers.get("accept", "")


def _error_page(status: int, detail: str) -> HTMLResponse:
    from politikdesk.web.ui import button, error_state, page

    title, body = _ERROR_COPY.get(status, ("İstek tamamlanamadı", "Beklenmeyen bir durum oluştu."))
    # Starlette'in İngilizce standart ifadesi ("Not Found") Türkçe sayfada bilgi
    # taşımıyor (“Language”); yalnız uygulamanın kendi ayrıntısı gösterilir.
    from http import HTTPStatus

    try:
        if detail == HTTPStatus(status).phrase:
            detail = ""
    except ValueError:
        pass
    html = page(
        title,
        error_state(
            title,
            body,
            heading=1,
            # “States”: ne oldu → neden → NASIL ÇÖZÜLÜR. Aksiyon şart.
            retry=button("Gündeme dön", href="/feed", variant="primary", icon_name="arrow-left"),
            # Teknik ayrıntı küçük ve altta.
            code=f"HTTP {status} · {detail}" if detail else f"HTTP {status}",
        ),
        crumbs=((f"HTTP {status}", None),),
    )
    return HTMLResponse(html, status_code=status)


@app.exception_handler(StarletteHTTPException)
async def http_exception_handler(  # noqa: RUF029
    request: Request, exc: StarletteHTTPException
) -> Response:
    if _wants_json(request):
        return JSONResponse(status_code=exc.status_code, content={"detail": exc.detail})
    return _error_page(exc.status_code, str(exc.detail))


@app.exception_handler(psycopg.OperationalError)
async def database_unavailable_handler(  # noqa: RUF029
    request: Request, exc: psycopg.OperationalError
) -> Response:
    """Veritabanına ulaşılamıyor → 503, tek yerde.

    Ekranlar eskiden bu hatayı kendi içinde yutup boş listeyle çiziliyordu:
    "bugün gündem yok" ile "gündemi okuyamadım" aynı görünüyordu. Havuz zaman
    aşımı (`PoolTimeout`) da bu sınıftandır.
    """
    log.error("database_unavailable", error_type=type(exc).__name__, path=request.url.path)
    headers = {"Retry-After": "15"}
    if _wants_json(request):
        return JSONResponse(
            status_code=503,
            content={"detail": "Veritabanına ulaşılamıyor. Birkaç saniye sonra tekrar dene."},
            headers=headers,
        )
    response = _error_page(503, "")
    response.headers.update(headers)
    return response


@app.exception_handler(psycopg.errors.NumericValueOutOfRange)
async def id_out_of_range_handler(  # noqa: RUF029
    request: Request, exc: psycopg.errors.NumericValueOutOfRange
) -> Response:
    """Sütun türüne sığmayan kimlik (`/event/99999999999999999999`) olmayan kayıttır."""
    log.info("id_out_of_range", path=request.url.path, error_type=type(exc).__name__)
    if _wants_json(request):
        return JSONResponse(status_code=404, content={"detail": "Kayıt bulunamadı."})
    return _error_page(404, "")


@app.exception_handler(Exception)
async def unhandled_exception_handler(  # noqa: RUF029
    request: Request, exc: Exception
) -> Response:
    log.error("unhandled_server_error", exc=str(exc), path=request.url.path, exc_info=True)
    is_production = get_settings().is_production
    # Bu işleyici ara katman yığınının DIŞINDA koşar (Starlette
    # `ServerErrorMiddleware`): nonce ve güvenlik başlıkları burada ayrıca verilir.
    nonce = new_nonce()
    nonce_token = set_nonce(nonce)
    try:
        response: Response
        if _wants_json(request):
            content: dict[str, Any] = {"detail": "Sunucu hatası oluştu."}
            if not is_production:
                content["error"] = str(exc)
            response = JSONResponse(status_code=500, content=content)
        else:
            detail = "Sunucu tarafında beklenmeyen bir hata oluştu." if is_production else str(exc)
            response = _error_page(500, detail)
    finally:
        reset_nonce(nonce_token)
    return _with_security_headers(response, nonce)


@app.get("/version", tags=["health"])
@app.get("/health/version", tags=["health"])
def version_endpoint() -> dict[str, Any]:
    """Sistem sürüm ve release identity bilgilerini döndürür (F1)."""
    from politikdesk.release import get_release_info

    return get_release_info().to_dict()


@app.get("/health/live", tags=["health"])
def live() -> dict[str, Any]:
    """Süreç ayakta mı? Bağımlılık kontrolü yapmaz."""
    from politikdesk.release import get_release_info

    rel = get_release_info(include_db_schema=False)
    return {
        "status": "ok",
        "version": rel.app_version,
        "git_sha": rel.git_sha,
        "env": rel.env,
    }


# D05 düzeltmesi: Redis sağlık kontrolü her çağrıda yeni bağlantı
# açıyordu. Tek bir önbelleğe alınmış istemci kullanılır — db.py'nin
# `get_pool()` kalıbıyla tutarlı.
@lru_cache(maxsize=1)
def _redis_client():  # noqa: ANN202
    import redis

    return redis.from_url(get_settings().redis_url)


def _redis_ping() -> bool:
    """Önbelleğe alınmış Redis istemcisine ping atar."""
    return bool(_redis_client().ping())


@app.get("/health/ready", tags=["health"])
def ready() -> JSONResponse:
    """Bağımlılıklar (Postgres, Redis) erişilebilir mi?"""
    checks: dict[str, bool] = {}

    try:
        from politikdesk.db import ping

        checks["postgres"] = ping()
    except Exception:  # noqa: BLE001
        log.warning("healthcheck_postgres_failed", exc_info=True)
        checks["postgres"] = False

    try:
        checks["redis"] = _redis_ping()
    except Exception:  # noqa: BLE001
        log.warning("healthcheck_redis_failed", exc_info=True)
        checks["redis"] = False

    healthy = all(checks.values())
    return JSONResponse(
        status_code=200 if healthy else 503,
        content={"status": "ok" if healthy else "degraded", "checks": checks},
    )
