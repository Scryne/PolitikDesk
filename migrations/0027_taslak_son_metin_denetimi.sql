-- 0027 — Düzenlenen metnin kendi denetimi (denetim 2026-12-30, 41 ve 60)
--
-- `is_grounded` / `grounding_result` / `check_result` MODELİN ürettiği metne
-- aittir ve G3 koşul 2'nin paydasıdır; üzerine yazılmaz. Kullanıcı metni
-- değiştirdiğinde yayına giden metin `final_body` olur ve onun denetimi
-- ayrı tutulur. NULL: metin değişmemiş ya da kayıt bu sütunlardan eski.
ALTER TABLE drafts
  ADD COLUMN IF NOT EXISTS final_is_grounded      BOOLEAN,
  ADD COLUMN IF NOT EXISTS final_grounding_result JSONB,
  ADD COLUMN IF NOT EXISTS final_check_result     JSONB,
  -- Engelleyici kontrole rağmen devam onayı (Spec §14.4, onay kutusu).
  ADD COLUMN IF NOT EXISTS override_at            TIMESTAMPTZ;

COMMENT ON COLUMN drafts.final_is_grounded IS
  'final_body metninin grounding sonucu; NULL ise is_grounded geçerlidir';
