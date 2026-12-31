"""Veritabanı bağlantı havuzu (psycopg 3)."""

from __future__ import annotations

import atexit
import hashlib
from collections.abc import Iterator
from contextlib import contextmanager, suppress
from functools import lru_cache

import psycopg
from psycopg.rows import DictRow, dict_row
from psycopg_pool import ConnectionPool

from politikdesk.config import get_settings

# Havuz `dict_row` ile açılır; tip parametresi bunu tip denetleyicisine de
# söyler. Aksi halde mypy her `cur.fetchone()` sonucunu tuple sanar ve
# `row["id"]` erişimlerini hata olarak işaretler (B-40).
DictConnection = psycopg.Connection[DictRow]


def is_db_configured() -> bool:
    """Veritabanının yapılandırılıp yapılandırılmadığını döner."""
    settings = get_settings()
    return bool(settings.database_url and settings.database_url.strip())


@lru_cache(maxsize=1)
def get_pool() -> ConnectionPool[DictConnection]:
    settings = get_settings()
    return ConnectionPool(
        conninfo=settings.database_url,
        min_size=settings.db_pool_min,
        max_size=settings.db_pool_max,
        open=True,
        connection_class=DictConnection,
        # `occurred_at::date` gibi gün hesapları oturum diliminde yapılır. Sunucu UTC iken
        # 00.00-03.00 arasındaki kullanım bir önceki güne yazılıyordu.
        kwargs={"row_factory": dict_row, "options": f"-c timezone={settings.timezone}"},
        check=ConnectionPool.check_connection,
        max_lifetime=3600,
        max_idle=600,
        timeout=10,
    )


def _close_pool_at_exit() -> None:
    """Kısa ömürlü komutlar çıkışta havuz iş parçacığını 5 sn beklemesin."""
    if get_pool.cache_info().currsize > 0:
        with suppress(Exception):
            get_pool().close(timeout=1)


atexit.register(_close_pool_at_exit)


def reset_db_pool() -> None:
    """Pre-fork süreçlerde (örn. Celery) miras kalan havuzu güvenli kapatır ve sıfırlar."""
    if get_pool.cache_info().currsize > 0:
        try:
            pool = get_pool()
            pool.close()
        except Exception:
            pass
        finally:
            get_pool.cache_clear()


@contextmanager
def connection() -> Iterator[DictConnection]:
    """Havuzdan bir bağlantı ödünç alır."""
    if not is_db_configured():
        raise psycopg.OperationalError("Veritabanı yapılandırılmamış veya erişilemiyor.")
    with get_pool().connection() as conn:
        yield conn


@contextmanager
def advisory_lock(name: str) -> Iterator[bool]:
    """Süreçler arası, beklemeyen kilit. Alınamazsa `False` verir.

    Aynı turun iki kopyası (beat + kanıt turunun tetiklemesi, ya da
    `acks_late` yeniden teslimi) aynı olay için iki LLM çağrısı ve iki bildirim
    üretiyordu. Kilit oturuma bağlıdır: işçi çökerse bağlantıyla birlikte düşer,
    artık kilit kalmaz.
    """
    key = int.from_bytes(hashlib.sha256(name.encode()).digest()[:8], "big", signed=True)
    with connection() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT pg_try_advisory_lock(%s) AS ok", (key,))
            acquired = bool(fetch_one(cur)["ok"])
        # İşlem açık kalmaz: uzun süren iş boyunca VACUUM'u engellerdi.
        conn.commit()
        try:
            yield acquired
        finally:
            if acquired:
                conn.execute("SELECT pg_advisory_unlock(%s)", (key,))
                conn.commit()


def fetch_one(cur: psycopg.Cursor[DictRow]) -> DictRow:
    """`RETURNING` veya toplama (aggregate) sorgusunun tek satırını döndürür.

    Bu sorgularda satır garantidir; yine de `fetchone()` imzası `None`
    içerir. Doğrudan indekslemek, beklenmedik durumda anlamsız bir
    `TypeError: 'NoneType' object is not subscriptable` üretiyordu (B-40).
    """
    row = cur.fetchone()
    if row is None:
        raise RuntimeError(
            "Satır dönmesi beklenen sorgu boş döndü — sorgu ya da şema değişmiş olabilir."
        )
    return row


def ping() -> bool:
    """Sağlık kontrolü için basit bir SELECT 1."""
    with connection() as conn, conn.cursor() as cur:
        cur.execute("SELECT 1 AS ok")
        row = cur.fetchone()
        return bool(row and row["ok"] == 1)
