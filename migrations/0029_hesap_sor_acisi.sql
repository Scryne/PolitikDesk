-- 0029: "Hesap Sor" açısı veritabanına yazılabilsin.
--
-- Dördüncü editoryal açı kodda `accountability` adıyla üretiliyor, kısıt ise yalnız
-- eski aday adları (`contextualize`, `question`) tanıyordu. Taslak, model çağrısı
-- yapılıp ücreti yazıldıktan SONRA kayıtta düşüyor, kullanıcı 500 görüyordu.
ALTER TABLE drafts DROP CONSTRAINT IF EXISTS drafts_angle_check;
ALTER TABLE drafts ADD CONSTRAINT drafts_angle_check
  CHECK (angle IN ('inform', 'analyze', 'critique', 'accountability', 'contextualize', 'question'));
