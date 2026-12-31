-- 0028 — Türkçe harf duyarsız arama (denetim 2026-12-30, 62)
--
-- ILIKE harf eşlemesini veritabanının yereline bırakır. "İstanbul" ILIKE
-- '%istanbul%' ve "ŞİMŞEK" ILIKE '%şimşek%' hem C hem en_US yerelinde
-- FALSE döner; kullanıcı küçük harfle yazınca kayıt yok sanıyordu.
--
-- `pd_fold`, arama paletindeki `web/search.py::fold` ile aynı kuralı
-- uygular: İ I ı i tek harfe iner, öteki Türkçe büyük harfler küçülür.
-- Bir EŞLEŞTİRME kuralıdır, sıralama kuralı değildir.
CREATE OR REPLACE FUNCTION pd_fold(value TEXT) RETURNS TEXT
  LANGUAGE sql IMMUTABLE STRICT PARALLEL SAFE
AS $$ SELECT lower(translate(value, 'İIıŞĞÜÖÇÂÎÛ', 'iiişğüöçâîû')) $$;

CREATE INDEX IF NOT EXISTS idx_events_title_fold_trgm
  ON events USING gin (pd_fold(title) gin_trgm_ops);
CREATE INDEX IF NOT EXISTS idx_events_summary_fold_trgm
  ON events USING gin (pd_fold(summary) gin_trgm_ops) WHERE summary IS NOT NULL;
CREATE INDEX IF NOT EXISTS idx_articles_title_fold_trgm
  ON articles USING gin (pd_fold(title) gin_trgm_ops);
CREATE INDEX IF NOT EXISTS idx_claims_text_fold_trgm
  ON claims USING gin (pd_fold(claim_text) gin_trgm_ops);
CREATE INDEX IF NOT EXISTS idx_entities_name_fold_trgm
  ON entities USING gin (pd_fold(canonical_name) gin_trgm_ops);
