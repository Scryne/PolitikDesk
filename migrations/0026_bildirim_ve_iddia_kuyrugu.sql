-- 0026_bildirim_ve_iddia_kuyrugu.sql
-- 30 Aralık 2026 denetimi: iletilemeyen bildirimler yeniden denenir, aynı brifing
-- iki kez gönderilmez, geç gelen makalenin iddiası çıkarılır.

-- ── Taslak bildirimi (Telegram)
-- Önceden gönderim tek denemeydi: ağ kesikse taslak kayıtlı kalıyor, bir sonraki
-- tur "taslağı var" diye olayı atlıyor ve bildirim hiç gitmiyordu.
ALTER TABLE drafts
    ADD COLUMN IF NOT EXISTS notify_requested_at TIMESTAMPTZ,
    ADD COLUMN IF NOT EXISTS notified_at         TIMESTAMPTZ,
    ADD COLUMN IF NOT EXISTS notify_attempts     INT NOT NULL DEFAULT 0,
    ADD COLUMN IF NOT EXISTS notify_next_at      TIMESTAMPTZ,
    ADD COLUMN IF NOT EXISTS notify_error        TEXT;

CREATE INDEX IF NOT EXISTS idx_drafts_notify_pending
    ON drafts (notify_next_at)
    WHERE notify_requested_at IS NOT NULL AND notified_at IS NULL;

-- ── Brifing gönderimi
-- `sent_at IS NULL` okuyup sonra göndermek iki işçide iki e-posta demekti.
ALTER TABLE briefings
    ADD COLUMN IF NOT EXISTS send_claimed_at TIMESTAMPTZ,
    ADD COLUMN IF NOT EXISTS send_attempts   INT NOT NULL DEFAULT 0;

-- ── İddia kuyruğu
-- `last_update_at` haberin YAYIN zamanıdır. Yayından saatler sonra toplanan bir
-- makale `last_update_at`i ilerletmez ve olay kuyruğa hiç dönmezdi.
--   articles_changed_at : olayın makale kümesinin son değiştiği an (varış)
--   claims_covered_at   : iddiası çıkarılmış makale kümesinin damgası
--   claims_retry_at     : sağlayıcı arızasından sonra kuyruğun sonuna alınma süresi
ALTER TABLE events
    ADD COLUMN IF NOT EXISTS articles_changed_at TIMESTAMPTZ,
    ADD COLUMN IF NOT EXISTS claims_covered_at   TIMESTAMPTZ,
    ADD COLUMN IF NOT EXISTS claims_retry_at     TIMESTAMPTZ;

-- Geriye dönük doldurma yalnız son 72 saatin olaylarını yeniden sıraya sokar;
-- eski olayları topluca LLM'e göndermek bütçeyi arşive harcardı.
UPDATE events e
SET articles_changed_at = sub.last_seen,
    claims_covered_at   = CASE
        WHEN e.claims_attempted_at IS NULL THEN NULL
        WHEN sub.last_seen < now() - interval '72 hours' THEN sub.last_seen
        ELSE LEAST(e.claims_attempted_at, sub.last_seen)
    END
FROM (
    SELECT event_id, max(first_seen_at) AS last_seen
    FROM articles WHERE event_id IS NOT NULL GROUP BY event_id
) sub
WHERE sub.event_id = e.id;
