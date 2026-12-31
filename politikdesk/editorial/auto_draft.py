"""Otomatik Arka Plan Tweet Üretim ve Telegram İletim Servisi (Spec §12.4, §15).

Teyit zincirinden geçmiş ve yazıma hazır hale gelmiş gündem olaylarını otomatik
olarak tespit eder, editoryal kimlik profiline uygun X tweet taslağını LLM ile üretir,
halüsinasyon/grounding denetimlerinden geçirir ve kullanıcının Telegram hesabına
anlık olarak iletir.
"""

from __future__ import annotations

from dataclasses import asdict, is_dataclass
from typing import Any

from politikdesk.config import Settings, get_settings
from politikdesk.db import advisory_lock, connection
from politikdesk.editorial import repository as ed_repo
from politikdesk.editorial import service
from politikdesk.editorial.guards import GenerationBlocked
from politikdesk.llm.errors import BudgetExceeded
from politikdesk.observability import get_logger
from politikdesk.telegram_notifier import send_draft_notification
from politikdesk.users import current_user_id

log = get_logger(__name__)


def find_pending_auto_draft_events(
    limit: int = 5,
    min_salience: int = 30,
    max_hours: int = 48,
) -> list[dict[str, Any]]:
    """Henüz taslağı üretilmemiş, teyitli iddiaları bulunan uygun olayları getirir."""
    sql = """
        SELECT e.id, e.title, e.status, e.salience_score, e.category,
               e.created_at, e.last_update_at,
               (SELECT count(*) FROM articles a WHERE a.event_id = e.id) AS article_count,
               (SELECT count(*) FROM claims c WHERE c.event_id = e.id) AS claim_count
        FROM events e
        WHERE e.merged_into_id IS NULL
          AND e.salience_score >= %s
          AND e.last_update_at >= now() - make_interval(hours => %s)
          AND NOT EXISTS (
              SELECT 1 FROM drafts d WHERE d.event_id = e.id
          )
          AND EXISTS (
              SELECT 1 FROM claims c 
              WHERE c.event_id = e.id 
                AND c.evidence_status IN ('strongly_corroborated', 'partially_corroborated')
          )
        ORDER BY e.salience_score DESC, e.last_update_at DESC
        LIMIT %s;
    """
    with connection() as conn, conn.cursor() as cur:
        cur.execute(sql, (min_salience, max_hours, limit))
        return list(cur.fetchall())


# Bildirim denemeleri 2, 4, 8 … dakika arayla uzar; sekizinci denemeden sonra
# (yaklaşık dört saat) bırakılır ve neden taslak kaydında kalır.
MAX_NOTIFY_ATTEMPTS = 8


def _claim_dicts(event_id: int) -> list[dict[str, Any]]:
    return [
        asdict(c) if is_dataclass(c) else c.as_dict() if hasattr(c, "as_dict") else {}
        for c in ed_repo.load_claims_for_generation(event_id)
    ]


def _reserve_notification(draft_id: int) -> None:
    """Denemeyi göndermeden ÖNCE kaydeder.

    Süreç gönderim sırasında çökerse kayıt "denendi" görünür ve bir sonraki tur
    bekleme süresi dolmadan aynı mesajı ikinci kez atmaz.
    """
    with connection() as conn, conn.cursor() as cur:
        cur.execute(
            """
            UPDATE drafts
            SET notify_requested_at = COALESCE(notify_requested_at, now()),
                notify_attempts = notify_attempts + 1,
                notify_next_at = now() + make_interval(mins => (2 ^ (notify_attempts + 1))::int)
            WHERE id = %s
            """,
            (draft_id,),
        )
        conn.commit()


def _record_notification(draft_id: int, *, sent: bool) -> None:
    with connection() as conn, conn.cursor() as cur:
        cur.execute(
            """
            UPDATE drafts
            SET notified_at = CASE WHEN %s THEN now() END,
                notify_error = CASE WHEN %s THEN NULL
                    ELSE 'Telegram iletimi başarısız (ayrıntı günlükte)' END
            WHERE id = %s
            """,
            (sent, sent, draft_id),
        )
        conn.commit()


def _notify(event: dict[str, Any], draft_id: int, body: str, *, is_grounded: bool) -> bool:
    claims = _claim_dicts(int(event["id"]))
    _reserve_notification(draft_id)
    draft = {"id": draft_id, "body": body, "is_grounded": is_grounded}
    sent = bool(send_draft_notification(event=event, draft=draft, claims=claims))
    _record_notification(draft_id, sent=sent)
    return sent


def retry_pending_notifications(limit: int = 10) -> int:
    """İletilememiş taslak bildirimlerini yeniden dener; gönderilen sayısını döner.

    Kullanıcının bu arada karar verdiği taslak (kabul/ret) artık haber değildir.
    """
    with connection() as conn, conn.cursor() as cur:
        cur.execute(
            """
            SELECT d.id AS draft_id, d.body, d.is_grounded, e.id, e.title, e.salience_score,
                   e.status, e.category
            FROM drafts d JOIN events e ON e.id = d.event_id
            WHERE d.notify_requested_at IS NOT NULL
              AND d.notified_at IS NULL
              AND d.user_action IS NULL
              AND d.notify_attempts < %s
              AND d.notify_next_at <= now()
            ORDER BY d.notify_next_at
            LIMIT %s
            """,
            (MAX_NOTIFY_ATTEMPTS, limit),
        )
        rows = [dict(r) for r in cur.fetchall()]
    return sum(
        _notify(row, int(row["draft_id"]), row["body"], is_grounded=bool(row["is_grounded"]))
        for row in rows
    )


def process_pending_auto_drafts(
    limit: int | None = None,
    angle: str | None = None,
    user_id: int | None = None,
    client: Any | None = None,
) -> dict[str, Any]:
    """Bekleyen teyitli olaylar için taslak üretir, sonra bildirimleri iletir.

    Tek kopya koşar: beat iki dakikada bir, kanıt turu da her yeni puanlamadan
    sonra bu işi tetikler; üretim iki dakikayı aşınca turlar üst üste biniyor ve
    aynı olaya iki taslak, iki LLM faturası, iki bildirim çıkıyordu.
    """
    settings = get_settings()
    empty = {"processed": 0, "drafts_created": 0, "telegram_sent": 0, "errors": 0}

    if not settings.auto_draft_enabled:
        log.debug("auto_draft_disabled")
        return {**empty, "status": "disabled"}

    with advisory_lock("auto_draft") as acquired:
        if not acquired:
            log.info("auto_draft_already_running")
            return {**empty, "status": "busy"}
        return _run_auto_drafts(settings, limit, angle, user_id, client)


def _run_auto_drafts(
    settings: Settings,
    limit: int | None,
    angle: str | None,
    user_id: int | None,
    client: Any | None,
) -> dict[str, Any]:
    target_angle = angle or settings.auto_draft_angle
    can_notify = bool(
        settings.telegram_notify_drafts
        and settings.telegram_bot_token
        and settings.telegram_chat_id
    )

    drafts_created = 0
    errors = 0
    telegram_sent = retry_pending_notifications() if can_notify else 0

    eligible_events = find_pending_auto_draft_events(
        limit=limit or settings.auto_draft_max_events_per_cycle,
        min_salience=settings.auto_draft_min_salience,
    )
    if not eligible_events:
        return {
            "processed": 0,
            "drafts_created": 0,
            "telegram_sent": telegram_sent,
            "errors": 0,
        }
    owner_id = user_id if user_id is not None else current_user_id()

    for event in eligible_events:
        event_id = event["id"]
        try:
            # 1. Üretilebilirlik denetimi
            can_gen = service.can_generate(event_id)
            if not can_gen.get("allowed", False):
                log.debug(
                    "auto_draft_event_not_allowed",
                    event_id=event_id,
                    reason=can_gen.get("reason"),
                )
                continue

            # 2. Taslak üretimi (Grounding, pre-publish check ve kayıt dahil)
            payload = service.generate_for_event(
                event_id=event_id,
                angle=target_angle,
                user_id=owner_id,
                client=client,
                persist=True,
            )
            draft_id = payload.get("draft_id")
            if not draft_id:
                continue

            drafts_created += 1
            log.info(
                "auto_draft_created",
                event_id=event_id,
                draft_id=draft_id,
                angle=target_angle,
            )

            # 3. Bildirim: iletilemezse taslak kaydında bekler, sonraki tur dener.
            if can_notify:
                telegram_sent += _notify(
                    event,
                    int(draft_id),
                    str(payload.get("body") or ""),
                    is_grounded=bool(payload.get("is_grounded", False)),
                )

        except GenerationBlocked as exc:
            log.warning("auto_draft_generation_blocked", event_id=event_id, reason=str(exc))
        except BudgetExceeded as exc:
            # Tavan aşıldıysa sıradaki olay da aynı duvara çarpar.
            errors += 1
            log.warning("auto_draft_budget_exceeded", event_id=event_id, detail=str(exc)[:200])
            break
        except Exception as exc:  # noqa: BLE001
            errors += 1
            log.error(
                "auto_draft_failed_for_event",
                event_id=event_id,
                error=str(exc),
                exc_info=True,
            )

    return {
        "processed": len(eligible_events),
        "drafts_created": drafts_created,
        "telegram_sent": telegram_sent,
        "errors": errors,
    }
