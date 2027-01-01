"""Kimlik doğrulama arayüzü ve oturum yönetimi (F1 / I01).

Kullanıcı arayüzüne tarayıcıdan güvenli giriş yapılabilmesi için oturum sayfası.
"""

from __future__ import annotations

from urllib.parse import parse_qs

from fastapi import APIRouter, Request, Response
from fastapi.responses import HTMLResponse, RedirectResponse

from politikdesk import __version__
from politikdesk.config import get_settings
from politikdesk.web.security import (
    DEFAULT_NEXT,
    SESSION_COOKIE,
    safe_next_path,
    set_session_cookie,
    tokens_match,
)
from politikdesk.web.ui import esc, icon
from politikdesk.web.ui.css import stylesheet
from politikdesk.web.ui.nonce import nonce_attr
from politikdesk.web.ui.shell import BRAND_MARK, THEME_BOOT

router = APIRouter(tags=["auth"])


def _render_login_page(
    error: str = "",
    next_url: str = "/feed",
) -> str:
    css = stylesheet()
    error_box = ""
    if error:
        error_box = f"""
        <div class="login-alert" role="alert">
            <span class="login-alert-icon">{icon('warning', 16)}</span>
            <span>{esc(error)}</span>
        </div>
        """

    clean_next = esc(safe_next_path(next_url))

    return f"""<!doctype html>
<html lang="tr" data-theme="dark">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Giriş Yap · PolitikDesk</title>
<link rel="icon" type="image/svg+xml" href="/static/icon-192.svg">
<link rel="manifest" href="/static/manifest.webmanifest">
<script{nonce_attr()}>{THEME_BOOT}</script>
<style>{css}</style>
</head>
<body>
<main class="login-wrap">
  <div class="login-card">
    <div class="login-brand">
      <span class="brand-mark">{BRAND_MARK}</span>
      <h1 class="login-title">PolitikDesk</h1>
    </div>
    <div class="login-sub">Politik gündem masası. Devam etmek için belirtecini gir.</div>
    {error_box}
    <form method="post" action="/login">
      <input type="hidden" name="next" value="{clean_next}">
      <div class="login-field">
        <label class="login-label" for="token">Erişim belirteci</label>
        <input class="login-input" type="password" id="token" name="token" aria-describedby="token-hint" required autofocus autocomplete="current-password">
        <p class="login-hint" id="token-hint">Sunucunun <code>PD_API_TOKEN</code> ayarındaki değer.</p>
      </div>
      <button class="login-btn" type="submit">
        Giriş Yap
      </button>
    </form>
    <div class="login-foot">
      <span>PolitikDesk</span>
      <span class="mono">v{__version__}</span>
    </div>
  </div>
</main>
</body>
</html>"""


@router.get("/login", response_model=None)
def login_get(request: Request, next: str = DEFAULT_NEXT, token: str | None = None) -> Response:
    target_next = safe_next_path(next)
    configured_token = get_settings().api_token

    # Token ayarlı değilse direkt hedefe git
    if not configured_token:
        return RedirectResponse(url=target_next, status_code=303)

    # URL parametresi veya çerezde geçerli token varsa direkt yönlendir
    provided = token or request.cookies.get(SESSION_COOKIE) or request.cookies.get("token")
    if provided and tokens_match(provided.strip(), configured_token):
        return _signed_in(request, target_next, configured_token)

    return HTMLResponse(content=_render_login_page(next_url=target_next))


@router.post("/login", response_model=None)
async def login_post(request: Request) -> Response:
    body_bytes = await request.body()
    form_data = parse_qs(body_bytes.decode("utf-8", errors="replace"))
    token = form_data.get("token", [""])[0].strip()
    target_next = safe_next_path(form_data.get("next", [DEFAULT_NEXT])[0].strip())
    configured_token = get_settings().api_token

    if not configured_token:
        return RedirectResponse(url=target_next, status_code=303)
    if token and tokens_match(token, configured_token):
        return _signed_in(request, target_next, configured_token)

    html = _render_login_page(
        error="Girilen güvenlik belirteci geçersiz. Lütfen doğru PD_API_TOKEN değerini girin.",
        next_url=target_next,
    )
    return HTMLResponse(content=html, status_code=401)


def _signed_in(request: Request, target: str, token: str) -> Response:
    response = RedirectResponse(url=target, status_code=303)
    set_session_cookie(response, token, secure=request.url.scheme == "https")
    return response


@router.get("/logout", response_model=None)
def logout_get() -> RedirectResponse:
    response = RedirectResponse(url="/login", status_code=303)
    response.delete_cookie("pd_token", path="/")
    response.delete_cookie("token", path="/")
    return response
