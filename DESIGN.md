---
version: alpha
name: PolitikDesk
description: Kanıt temelli siyasi gündem masası. Solda menü, ortada haberler, sağda seçili haberin kanıtı.
colors:
  primary: "#F0F2F5"
  bg: "#F4F5F7"
  surface: "#FFFFFF"
  surface-sunken: "#F7F8FA"
  selected: "#EDF1F8"
  overlay: "#FFFFFF"
  border: "#E3E6EB"
  border-strong: "#7F8693"
  fg: "#14171C"
  fg-muted: "#4D545F"
  fg-subtle: "#5F6672"
  fg-on-accent: "#FFFFFF"
  accent: "#2458D6"
  accent-hover: "#1B47B3"
  accent-subtle: "#EAF0FD"
  strong: "#0B7A4B"
  strong-subtle: "#E8F5EE"
  partial: "#8F5400"
  partial-subtle: "#FCF3E3"
  single: "#B2460E"
  single-subtle: "#FDF0E8"
  contra: "#C22E3C"
  contra-subtle: "#FCEDEE"
  unverified: "#5F6672"
  unverified-subtle: "#F1F3F6"
  cat-ekonomi: "#2560DA"
  cat-politika: "#B32F7E"
  cat-dis-politika: "#0A7183"
  cat-guvenlik: "#A8412B"
  cat-hukuk: "#7049D0"
  cat-enerji: "#8F5B00"
  cat-teknoloji: "#4554C4"
  cat-saglik-toplum: "#427518"
  cat-yerel: "#0B7772"
  cat-diger: "#5F6672"
  chart-1: "#2E6BE6"
  chart-2: "#0E8F8A"
  chart-3: "#7A55D8"
  chart-4: "#B96E00"
  chart-5: "#4E8A1E"
  chart-6: "#7F8693"
  logo-fg: "#FFFFFF"
  logo-0: "#B3282D"
  logo-1: "#2F4B8F"
  logo-2: "#1F6B57"
  logo-3: "#A84A0B"
  logo-4: "#5D3F94"
  logo-5: "#7A5D0C"
  logo-6: "#16697A"
  logo-7: "#A12E6B"
  bg-dark: "#0E1013"
  surface-dark: "#16191E"
  surface-sunken-dark: "#1B1F25"
  selected-dark: "#212731"
  overlay-dark: "#1B1F25"
  border-dark: "#262B33"
  border-strong-dark: "#6C7482"
  fg-dark: "#F0F2F5"
  fg-muted-dark: "#B1B8C4"
  fg-subtle-dark: "#98A0AD"
  fg-on-accent-dark: "#0E1013"
  accent-dark: "#8AB4FF"
  accent-hover-dark: "#A9C8FF"
  accent-subtle-dark: "#182338"
  strong-dark: "#58D39B"
  strong-subtle-dark: "#13271E"
  partial-dark: "#F3B557"
  partial-subtle-dark: "#2A2113"
  single-dark: "#FF9A62"
  single-subtle-dark: "#2C1C13"
  contra-dark: "#FF7D86"
  contra-subtle-dark: "#2E181B"
  unverified-dark: "#98A0AD"
  unverified-subtle-dark: "#1F242B"
  cat-ekonomi-dark: "#7FAAFF"
  cat-politika-dark: "#FF86C4"
  cat-dis-politika-dark: "#5CC9E0"
  cat-guvenlik-dark: "#FF9C86"
  cat-hukuk-dark: "#B79BFF"
  cat-enerji-dark: "#F5B14C"
  cat-teknoloji-dark: "#A3ADFF"
  cat-saglik-toplum-dark: "#9DD662"
  cat-yerel-dark: "#47CFC4"
  cat-diger-dark: "#98A0AD"
  chart-1-dark: "#6C9DFF"
  chart-2-dark: "#47CFC4"
  chart-3-dark: "#B79BFF"
  chart-4-dark: "#F5B14C"
  chart-5-dark: "#9DD662"
  chart-6-dark: "#7C8492"
  logo-fg-dark: "#FFFFFF"
  logo-0-dark: "#B3282D"
  logo-1-dark: "#3B5AA8"
  logo-2-dark: "#1F6B57"
  logo-3-dark: "#A84A0B"
  logo-4-dark: "#6A4BA6"
  logo-5-dark: "#7A5D0C"
  logo-6-dark: "#16697A"
  logo-7-dark: "#A12E6B"
typography:
  headline:
    fontFamily: Schibsted Grotesk
    fontSize: 38px
    fontWeight: 700
    lineHeight: 42px
    letterSpacing: -0.03em
  title:
    fontFamily: Schibsted Grotesk
    fontSize: 25px
    fontWeight: 700
    lineHeight: 30px
    letterSpacing: -0.025em
  figure:
    fontFamily: Schibsted Grotesk
    fontSize: 26px
    fontWeight: 700
    lineHeight: 34px
    letterSpacing: -0.03em
  body:
    fontFamily: Schibsted Grotesk
    fontSize: 15px
    fontWeight: 450
    lineHeight: 1.5
    letterSpacing: 0em
  label:
    fontFamily: Schibsted Grotesk
    fontSize: 14px
    fontWeight: 650
    lineHeight: 20px
    letterSpacing: 0em
  meta:
    fontFamily: Schibsted Grotesk
    fontSize: 13px
    fontWeight: 450
    lineHeight: 18px
    letterSpacing: 0em
rounded:
  sm: 6px
  md: 8px
  lg: 14px
  xl: 16px
  full: 9999px
spacing:
  "1": 4px
  "2": 8px
  "3": 12px
  "4": 16px
  "5": 20px
  "6": 24px
  "8": 32px
  "12": 48px
components:
  button-primary:
    backgroundColor: "{colors.fg-dark}"
    textColor: "{colors.bg-dark}"
    typography: "{typography.label}"
    rounded: 10px
    height: 38px
  button:
    backgroundColor: "{colors.selected-dark}"
    textColor: "{colors.fg-dark}"
    rounded: 10px
    height: 38px
  card:
    backgroundColor: "{colors.surface-dark}"
    textColor: "{colors.fg-dark}"
    rounded: "{rounded.lg}"
    padding: 20px
  selected-row:
    backgroundColor: "{colors.selected-dark}"
    textColor: "{colors.fg-dark}"
  input:
    backgroundColor: "{colors.surface-sunken-dark}"
    textColor: "{colors.fg-dark}"
    rounded: 10px
    height: 38px
---

# PolitikDesk tasarımı

Değerlerin kaynağı `politikdesk/web/ui/tokens.py`'dir; yukarıdaki liste ondan alınır. Renk ya da ölçü
değişecekse önce orası değişir. Bu belge kararların nedenini ve ekran kurallarını taşır.

## Overview

Tek kullanıcılı bir haber masası. Kullanıcı gün boyu açık tutar, sırayla üç soru sorar: bugün ne oldu,
neyi kesin biliyoruz, bundan ne yazabilirim. Ekran bu sırayla dizilir: **ortada haber listesi, sağda
seçili haberin kanıtı, altta günün özeti**. Haberi açmak için sayfadan çıkılmaz.

Varsayılan görünüm koyudur, açık tema aynı düzeni taşır. Masa doludur: boşluk bırakmak yerine işe yarayan
bilgi gösterilir; ama her bilgi bir satırda, sade Türkçeyle yazılır.

Ürüne özgü olan kanıt işaretidir. Her iddia, durumunu biçimiyle söyleyen küçük bir işaret taşır ve aynı
işaret gündemde, olay sayfasında, arşivde ve dışarı paylaşılan kartlarda değişmez.

## Colors

Zemin ve yüzeyler nötrdür. Renk iki işe ayrılır:

- **Haberin konusu** (`cat-*`): küçük kare ve konu adı. Siyasi yönle ilgisi yoktur; kaynağa ya da partiye
  renk verilmez.
- **Kanıt durumu**: her zaman simge ve yazıyla birlikte.

| Durum | Renk | İşaret |
|---|---|---|
| güçlü teyitli | `strong` | dolu daire |
| kısmen teyitli | `partial` | yarısı dolu daire |
| tek kaynaklı | `single` | boş halka |
| çelişkili | `contra` | baklava |
| doğrulanmamış | `unverified` | kesik çizgili halka |
| beyan sabit | `accent` | dolu daire |

Birincil düğme renkli değildir, metin rengiyle doludur. `accent` yalnız bağlantı, odak ve beyan içindir.
Yayın baş harflerinin rengi adın özetinden seçilir, yayının duruşunu anlatmaz.

Metin en az 4,5:1, etkileşimli kenarlık en az 3:1. `tests/test_design_tokens.py` bütün çiftleri iki temada
her koşumda ölçer. `tokens.py` dışında ham renk kodu yazılmaz.

## Typography

Tek aile: Schibsted Grotesk, bir haber kuruluşunun kendi ekranları için çizdirdiği yazı. Dosyaları
`web/static/fonts/` altındadır, dış adresten yazı tipi çekilmez. IBM Plex Mono yalnız kod, komut ve kimlik
numarası içindir.

- En küçük yazı 13 piksel.
- Sayılar orantılı rakamla yazılır; eş genişlikli rakam virgül ve noktanın çevresini açıyor.
- Tümü büyük harf kullanılmaz. Tarayıcı `i` harfini `I` yapar, Türkçede yanlıştır.

## Layout

| Genişlik | Düzen |
|---|---|
| 1100 px üstü | menü 224, liste esnek, ayrıntı 404 |
| 769–1100 px | menü çekmecede, ayrıntı listenin üstüne açılır |
| 768 px altı | tek sütun; tablo satırları alt alta okunur; ayrıntı tam ekran, telefonun geri tuşu listeye döner |

Gündem dışındaki sayfalar menüyü ve üst çubuğu paylaşır, içerik en çok 1320 pikseldir. Sütunlar
`minmax(0, 1fr)` ile yazılır; yoksa uzun başlık sayfayı yana taşırır. Yatay kaydırma yalnız gösterge şeridi,
sekme satırı ve tablo kutusunun içinde olur.

## Elevation & Depth

Derinliği yüzeyin açıklığı verir. Gölge yalnız sayfanın üstüne açılan pencere, menü ve bildirimdedir.
Bulanıklık, parıltı ve renk geçişi yoktur.

## Shapes

Kart 14, düğme ve giriş kutusu 10, satır ve çip 8 piksel. Kartın içine ikinci bir çerçeveli kart konmaz;
gruplar ince çizgiyle ya da koyu zeminle ayrılır.

## Components

Hepsi `web/ui/components.py`, ikonlar `web/ui/icons.py`, sayı ve tarih biçimi `web/ui/format.py` içindedir.

- **Haber satırı:** konu, bölge, zaman; başlık; bir cümle; sağda kanıt durumu ve yayınlar. Seçili satır
  zeminle belli olur, kenar çizgisiyle değil.
- **Ayrıntı:** Bilgiler, Kaynaklar, Tweet yaz. Çelişkili iddia en üstte durur.
- **Özet kutuları:** sayı, birimi ve ne anlama geldiği. Ölçülemeyen değer sıfır değil "—" olur.
- **Grafik:** yalnız gerçek bir seyir varsa çizilir; sütunun üstünde sayısı yazar.
- **Tablo:** yatay ince çizgi, sayılar sağa dayalı, durum simge ve yazıyla.
- **Düğme:** ekranda tek birincil düğme. İşlem sürerken genişliği değişmez.
- **Soru penceresi:** geri alınması zor her işlem önce sorar ve sonucunu söyler. Düğmesi işin adını taşır.
- **Paylaşım kartları:** `web/svg_card.py`. Kartta gösterilmeyen iddialar ve içlerindeki çelişki sayısı yazılır.
- **Klavye:** J ve K gezinme, X tweet, C kopyalama, Enter olay sayfası, `/` arama, Ctrl + K her yerde arama,
  `?` liste.

## States

- **Boş:** neden boş olduğu ve sıradaki adım yazılır.
- **Okunamadı:** boş gibi gösterilmez; kutu "okunamadı" der, sayfanın geri kalanı çalışır.
- **Hata sayfası:** ne oldu, ne yapılabilir, geri dönüş yolu. Teknik ayrıntı küçük ve altta.
- **Çevrimdışı:** kayıtların kopyası cihazda tutulmaz; sunucuya ulaşılamadığını söyleyen ekran açılır.

## Language

Arayüz Türkçedir, "sen" diye konuşur. İç anahtar (`numeric_conflict`), İngilizce terim ve şartname numarası
ekrana çıkmaz. Sayı `1.234,5`, yüzde `%12,4`, tarih `19 Eki 2026`. Düğme ne yaptığını söyler: "Olayları
birleştir".

## Accessibility

WCAG 2.2 AA. Her şey klavyeyle yapılabilir, odak görünür, simge düğmelerin adı vardır, durum yalnız renkle
anlatılmaz. Hareket azaltma tercihi uygulanır. Hareket yalnız geri bildirimdir ve 200 milisaniyeyi geçmez.

## Do's and Don'ts

- Önem puanının yanında doğruluk puanı olmadığı yazar.
- Kaynağa siyasi konum etiketi verilmez; kaynak adı, katmanı ve yayın grubuyla anılır.
- Otomatik yayın düğmesi yoktur; metni gönderen hep kullanıcıdır.
- Emoji ikon olarak kullanılmaz.
- Kartın ya da alıntının soluna renkli şerit konmaz.
- Değişiklikten sonra 390, 768, 1280 ve 1440 genişlikte iki temada ekrana bakılır
  (`scripts/ui_check.py --shots`) ve karar `design/decisions.md`'ye yazılır.
