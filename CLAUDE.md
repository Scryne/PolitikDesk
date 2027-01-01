# CLAUDE.md — PolitikDesk

## Arayüz

Arayüze dokunan her işten önce `DESIGN.md` okunur; iş bitince karar `design/decisions.md`'ye yazılır.
Arayüz `politikdesk/web/ui/` altında sunucu tarafında üretilir, npm ve şablon motoru yoktur
(gerekçe: `docs/karar-itirazlari.md` İtiraz-8).

| İş | Yeri |
|---|---|
| Renk, ölçü, yazı | `web/ui/tokens.py` (tek kaynak; başka yerde ham renk kodu yazılmaz, testi var) |
| Stil | `web/ui/css.py` |
| Bileşen, ikon, biçimlendirme | `web/ui/components.py`, `icons.py`, `format.py` |
| Sayfa çatısı, menü, komut paleti | `web/ui/shell.py` |
| Gündem masası | `web/feed.py` (liste), `feed_detail.py` (sağdaki ayrıntı), `feed_side.py` (alttaki kutular), `feed_js.py` |
| Paylaşım kartları | `web/svg_card.py` |

Satır içi `onclick` yoktur: güvenlik başlığı engeller. Düğme `data-pd-click` taşır, işlev `pdAction` ile
kaydedilir.

## Ürün kısıtları — arayüzü de bağlar

`README.md` "Pazarlık edilemez kısıtlar" tablosu her UI değişikliğinde geçerlidir.
Arayüze doğrudan dokunan dört tanesi:

1. **Kaynağa siyasi konum etiketi verilemez** (Spec §8.5) — `tests/test_web.py`
   üretilen dizeleri tarar. Kaynak yalnızca ad + tier + yayın grubu ile anılır.
2. **Otomatik yayın kod yolu yoktur** (Spec §15/6) — yayın köprüsü yalnızca bir
   Web Intent *adresi* üretir; gönder tuşuna kullanıcı basar.
3. **Salience bir doğruluk skoru değildir** (Spec §15/13) — skorun gösterildiği
   her yerde bu not bulunur.
4. **Editoryal Kimlik Kartı'nda ideolojik soru yoktur** (KVKK m.6, Spec §10.1).

Bunlardan birini gevşeten bir arayüz değişikliği Spec'te sürüm artışı gerektirir.

## Geliştirme

`pd ci` = ruff + mypy + pip-audit + mimari kural + testler. Yeşil olmayan
hiçbir şey birleştirilmez. Windows'ta `pd`, Linux/macOS'ta `make`.
