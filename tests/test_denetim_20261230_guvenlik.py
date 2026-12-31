"""30 Aralık 2026 denetimi: oturum, yönlendirme, köken, günlük, SMTP ve ağ koruması."""

from __future__ import annotations

import io
import logging
import smtplib
from email.message import EmailMessage

import httpx
import psycopg
import pytest
from fastapi.testclient import TestClient

from politikdesk.api.main import app
from politikdesk.briefing import mailer
from politikdesk.config import Settings, get_settings, resolve_env_file_path
from politikdesk.ingestion import http as pd_http
from politikdesk.ingestion.robots import RobotsRules
from politikdesk.web.security import safe_next_path, strip_token, tokens_match

TOKEN = "gizli-token-123"
HTML = {"Accept": "text/html"}


@pytest.fixture
def guarded(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("PD_API_TOKEN", TOKEN)
    get_settings.cache_clear()
    yield TestClient(app, raise_server_exceptions=False)
    get_settings.cache_clear()


# ── 2: açık yönlendirme
@pytest.mark.parametrize(
    "value",
    ["//evil.example", "/\\evil.example", "/\t/evil.example", "https://evil.example", "", "/login", None],
)
def test_next_cannot_leave_the_site(value: str | None) -> None:
    assert safe_next_path(value) == "/feed"


def test_next_keeps_query_and_is_not_decoded_twice(guarded: TestClient) -> None:
    assert safe_next_path("/feed?q=a%26b&sort=newest") == "/feed?q=a%26b&sort=newest"
    resp = guarded.post(
        "/login", data={"token": TOKEN, "next": "/%2Fevil.example"}, follow_redirects=False
    )
    assert resp.headers["location"] == "/%2Fevil.example"
    resp = guarded.get(f"/login?next=//evil.example&token={TOKEN}", follow_redirects=False)
    assert resp.headers["location"] == "/feed"


# ── 3: ASCII dışı belirteç
def test_non_ascii_token_is_rejected_not_500(guarded: TestClient) -> None:
    assert not tokens_match("şifre", TOKEN)
    assert not tokens_match("", "")
    assert guarded.post("/login", data={"token": "şifre"}).status_code == 401
    assert guarded.get("/api/profile?token=şifre").status_code == 403


# ── 4: köken denetimi
@pytest.mark.parametrize(
    ("origin", "host", "ok"),
    [
        ("http://localhost:8000", "localhost:8000", True),
        ("https://masa.example", "masa.example", True),
        ("https://masa.example:8443", "masa.example", True),
        ("null", "localhost:8000", False),
        ("http://localhost:3000", "localhost:8000", False),
        ("http://localhost", "localhost:8000", False),
        ("http://evil.example", "localhost:8000", False),
        ("http://localhost:x", "localhost:8000", False),
    ],
)
def test_csrf_origin_rules(origin: str, host: str, ok: bool) -> None:
    client = TestClient(app, raise_server_exceptions=False)
    resp = client.post("/login", data={}, headers={"Origin": origin, "Host": host}, follow_redirects=False)
    assert (resp.status_code != 403) is ok


# ── 5: belirteç adreste kalmaz
def test_query_token_is_moved_to_cookie_and_removed_from_url(guarded: TestClient) -> None:
    resp = guarded.get(f"/feed?sort=newest&token={TOKEN}", headers=HTML, follow_redirects=False)
    assert resp.status_code == 303
    assert resp.headers["location"] == "/feed?sort=newest"
    assert f"pd_token={TOKEN}" in resp.headers["set-cookie"]
    assert strip_token("/feed", "token=x") == "/feed"


def test_wrong_query_token_does_not_reach_login_next(guarded: TestClient) -> None:
    resp = guarded.get("/feed?token=yanlis", headers=HTML, follow_redirects=False)
    assert resp.headers["location"] == "/login?next=/feed"


# ── 6: muafiyet tam yolla
def test_exempt_paths_match_exactly(guarded: TestClient) -> None:
    assert guarded.get("/login").status_code == 200
    assert guarded.get("/login-gecmisi").status_code == 401
    assert guarded.get("/metrics").status_code == 401
    assert guarded.get("/metrics", headers={"Authorization": f"Bearer {TOKEN}"}).status_code == 200


# ── 7 ve 45: 500/503 yanıtları
def test_unhandled_error_keeps_security_headers(monkeypatch: pytest.MonkeyPatch) -> None:
    def boom() -> int:
        raise RuntimeError("beklenmedik")

    monkeypatch.setattr("politikdesk.web.feed.current_user_id", boom)
    resp = TestClient(app, raise_server_exceptions=False).get("/feed", headers=HTML)
    assert resp.status_code == 500
    assert "script-src 'self' 'nonce-" in resp.headers["Content-Security-Policy"]
    assert resp.headers["X-Content-Type-Options"] == "nosniff"


@pytest.mark.parametrize(
    ("module", "path"),
    [
        ("feed", "/feed"),
        ("feed", "/feed/cards"),
        ("event", "/event/1"),
        ("memory_view", "/memory"),
        ("promises_view", "/promises"),
        ("accountability_view", "/accountability"),
        ("archive_view", "/archive"),
    ],
)
def test_unreachable_database_is_not_an_empty_screen(
    monkeypatch: pytest.MonkeyPatch, module: str, path: str
) -> None:
    def down() -> int:
        raise psycopg.OperationalError("connection refused")

    monkeypatch.setattr(f"politikdesk.web.{module}.current_user_id", down)
    resp = TestClient(app, raise_server_exceptions=False).get(path, headers=HTML)
    assert resp.status_code == 503
    assert resp.headers["Retry-After"] == "15"
    assert "Veritabanına ulaşılamıyor" in resp.text
    assert "connection refused" not in resp.text


# ── 8: env dosyası
def test_missing_env_file_is_an_error(monkeypatch: pytest.MonkeyPatch, tmp_path) -> None:  # noqa: ANN001
    monkeypatch.setenv("PD_ENV_FILE", str(tmp_path / "yok.env"))
    with pytest.raises(FileNotFoundError, match="PD_ENV_FILE"):
        resolve_env_file_path()


# ── 1: günlükte belirteç
def test_telegram_token_never_reaches_the_log() -> None:
    from politikdesk.observability import _UrlSecretFilter, configure_logging, mask_url_secrets

    configure_logging(Settings(env="test"))
    assert logging.getLogger("httpx").getEffectiveLevel() == logging.WARNING

    out = io.StringIO()
    handler = logging.StreamHandler(out)
    handler.addFilter(_UrlSecretFilter())
    logger = logging.getLogger("denetim-url")
    logger.addHandler(handler)
    logger.warning("POST %s", "https://api.telegram.org/bot123456:AAH-gizli_sir/sendMessage")
    assert "gizli_sir" not in out.getvalue()
    assert "/bot[REDACTED]/sendMessage" in out.getvalue()
    assert mask_url_secrets("/feed?token=abc&x=1") == "/feed?token=[REDACTED]&x=1"


# ── 9: SMTP
class _FakeSmtp:
    calls: list[tuple[str, object]] = []

    def __init__(self, host: str, port: int, timeout: float = 0, context: object = None) -> None:
        self.calls.append((type(self).__name__, context))

    def __enter__(self):  # noqa: ANN204
        return self

    def __exit__(self, *_: object) -> None: ...

    def starttls(self, context: object = None) -> None:
        self.calls.append(("starttls", context))

    def send_message(self, message: EmailMessage) -> None:
        self.calls.append(("send", None))


class _FakeSmtpSsl(_FakeSmtp): ...


@pytest.mark.parametrize(("port", "first"), [(587, "_FakeSmtp"), (465, "_FakeSmtpSsl")])
def test_smtp_verifies_certificates(monkeypatch: pytest.MonkeyPatch, port: int, first: str) -> None:
    import ssl

    _FakeSmtp.calls = []
    monkeypatch.setattr(smtplib, "SMTP", _FakeSmtp)
    monkeypatch.setattr(smtplib, "SMTP_SSL", _FakeSmtpSsl)
    settings = Settings(env="test", smtp_host="smtp.example", smtp_port=port, smtp_from="a@b.c")
    mailer._send_smtp(EmailMessage(), settings)
    assert _FakeSmtp.calls[0][0] == first
    contexts = [c for _, c in _FakeSmtp.calls if c is not None]
    assert len(contexts) == 1
    assert contexts[0].verify_mode is ssl.CERT_REQUIRED


def test_notification_html_is_escaped(monkeypatch: pytest.MonkeyPatch) -> None:
    sent: list[EmailMessage] = []
    monkeypatch.setattr(mailer, "_send_smtp", lambda message, settings: sent.append(message))
    settings = Settings(env="test", smtp_host="smtp.example", smtp_from="a@b.c")
    assert mailer.send_notification(subject="x", text_body="<img src=x>", settings=settings).sent
    html = sent[0].get_body(("html",)).get_content()
    assert "<img" not in html
    assert "&lt;img" in html


# ── 10: DNS rebinding
def test_ssrf_rebinding_is_checked_at_connect_time(monkeypatch: pytest.MonkeyPatch) -> None:
    """İlk çözüm genel, bağlantı anındaki çözüm iç ağ: istek yine reddedilir."""
    answers = iter(["93.184.215.14", "127.0.0.1"])
    monkeypatch.setattr(
        pd_http.socket,
        "getaddrinfo",
        lambda host, port, **_: [(2, 1, 6, "", (next(answers), port or 0))],
    )
    client = pd_http.HttpClient(respect_robots=False, max_retries=1)
    with pytest.raises(pd_http.UnsafeUrlError, match="127.0.0.1"):
        client.get("http://rebind.example/")


# ── 35: robots
def test_robots_longest_match_and_wildcards() -> None:
    rules = RobotsRules(
        "User-agent: *\nAllow: /\nDisallow: /api/\nAllow: /api/acik\nDisallow: /*?ara=\nDisallow: /*.pdf$\n"
    )
    assert rules.allowed("PolitikDeskBot/0.1", "https://x.tr/haber")
    assert not rules.allowed("PolitikDeskBot/0.1", "https://x.tr/api/v1")
    assert rules.allowed("PolitikDeskBot/0.1", "https://x.tr/api/acik/1")
    assert not rules.allowed("PolitikDeskBot/0.1", "https://x.tr/liste?ara=1")
    assert not rules.allowed("PolitikDeskBot/0.1", "https://x.tr/a.pdf")
    assert rules.allowed("PolitikDeskBot/0.1", "https://x.tr/a.pdf?x=1")


def test_robots_named_group_replaces_star_group() -> None:
    rules = RobotsRules("User-agent: *\nDisallow: /\n\nUser-agent: politikdeskbot\nDisallow: /ozel\n")
    assert rules.allowed("PolitikDeskBot/0.1 (+x)", "https://x.tr/haber")
    assert not rules.allowed("PolitikDeskBot/0.1 (+x)", "https://x.tr/ozel/1")
    assert not rules.allowed("BaskaBot/1", "https://x.tr/haber")


def test_robots_transient_failure_keeps_last_known_rules(monkeypatch: pytest.MonkeyPatch) -> None:
    clock = [1000.0]
    monkeypatch.setattr(pd_http.time, "monotonic", lambda: clock[0])
    replies: list[httpx.Response | Exception] = [
        httpx.Response(200, text="User-agent: *\nDisallow: /ozel"),
        httpx.ConnectTimeout("x"),
        httpx.Response(200, text="User-agent: *\nDisallow: /"),
    ]

    class Fake:
        def get(self, url: str, timeout: float) -> httpx.Response:
            reply = replies.pop(0)
            if isinstance(reply, Exception):
                raise reply
            return reply

    cache = pd_http.RobotsCache(Fake(), ttl_seconds=3600)  # type: ignore[arg-type]
    assert not cache.allowed("https://x.tr/ozel/1")
    clock[0] += 3601
    assert not cache.allowed("https://x.tr/ozel/1")  # hata: eski kural sürer
    assert cache.allowed("https://x.tr/haber")
    clock[0] += 601  # 24 saat değil, 10 dakika sonra yeniden sorulur
    assert not cache.allowed("https://x.tr/haber")
