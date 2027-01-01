---
description: Bir ekranı DESIGN.md kurallarına göre denetler (düzeltme yapmaz)
---

`DESIGN.md` dosyasını oku ve $ARGUMENTS ile belirtilen sayfayı/bileşeni
oradaki kurallara göre denetle.

Ekran adresleri `politikdesk/api/main.py` router'larından bulunur; sunucu
`http://localhost:8000` üzerindedir (`pd start` ile kalkar).

chrome-devtools MCP ile 390, 768, 1280, 1440 genişliklerinde screenshot al ve
`design/shots/` altına kaydet. Console mesajlarını listele. Lighthouse
Accessibility çalıştır.

Çıktı: her başlık için ✅ / ❌ + ❌ olanlar için tek satır
gerekçe ve `dosya:satır` referansı.

Bu projeye özel ek kontroller (CLAUDE.md "Ürün kısıtları"):
- Kaynak tablosunda siyasi konum etiketi var mı? (olmamalı)
- Salience gösterilen her yerde "doğruluk skoru değildir" notu var mı?
- Yayın köprüsünde giden bir POST var mı? (olmamalı)
- `tokens.py` dışında ham hex var mı?
  `grep -rnE "#[0-9a-fA-F]{6}" politikdesk/ --include="*.py"`
- `text-transform: uppercase` var mı? Türkçe'de `i → I` bozar (“Typography”).

Sonunda "Bu ekranın en zayıf 3 yanı" başlığı altında somut düzeltmeler öner.
DÜZELTME YAPMA, sadece raporla.
