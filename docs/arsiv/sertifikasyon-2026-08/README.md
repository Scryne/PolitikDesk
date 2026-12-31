# Sertifikasyon arşivi — Ağustos 2026

Bu klasördeki **163 dosya** 2026-08-27'de depo kökünden buraya taşındı.
Hiçbiri silinmedi; git geçmişi `git log --follow` ile takip edilebilir.

## Neden taşındılar

Kökte 179 markdown dosyası vardı ve bunların 163'ü rapor/sertifikasyon çıktısıydı:
`FAZ_15` → `FAZ_24`, `PHASE_25` → `PHASE_27`, `PHASE_C` → `PHASE_J`, `FINAL_*`,
`PRODUCTION_*_2026-08-23`, `SOURCE_*`, çeşitli `*_AUDIT` ve `*_GATE` dosyaları.

Aynı işin dokuzdan fazla kez "final sertifikasyon" başlığıyla belgelenmesi projeyi
yayına yaklaştırmadı; kök dizini okunamaz hale getirdi. ScryneOS'un kuralı bunu
adıyla anıyor:

> Bir projeyi "bitti" ilan eden doküman yazma; bitti kanıtı **kullanımdır**.

Bu klasör o kuralın uygulanmasıdır: geçmiş korunur, kök temizlenir.

## Kökte ne kaldı (16 dosya)

Referans ve işletim dokümanları — üretilen rapor değil, kullanılan belge:

`README.md` · `CLAUDE.md` · `DESIGN.md` · `DURUM.md` · `BACKLOG.md` ·
`PRODUCTION_RUNBOOK.md` · `PRODUCTION_SLO.md` · `CAPACITY_LIMITS.md` ·
`PolitikDesk_Master_Spec_v3.md` · `PolitikDesk-Ultimate-Production-Roadmap.md` ·
`POLITIKDESK-FAZ-FAZ-YOL-HARITASI.md` · `PolitikDesk_Yol_Haritasi_v1.md` ·
`PolitikDesk-Gorev-Listesi.md` · `yol-haritasi.md` · `yol-haritasi-g4-kapanisi.md` ·
`walkthrough.md`

## Nasıl okunmalı (2026-12-31 notu)

Bu dosyalar **tarihli kayıttır**, bugünkü durumu göstermez. "PASS", "Mükemmel",
"ALL INVARIANTS SATISFIED" ve "Correct Cluster Rate %98,4" gibi sonuçların bir kısmı
üretici betiklerde ölçümden bağımsız **sabit metindi**; kanıt sayılmaz. Taksonomi
raporundaki 500 satır da 45 ayrı başlığın numaralı tekrarıdır.

31 Aralık 2026'da betikler düzeltildi: karar ölçümden hesaplanıyor, ölçülmeyen şey
"ölçülmedi" diye yazılıyor ve çıktı `docs/olcum/` altına tarihli dosya olarak
düşüyor. Bu klasördeki kayıtların üzerine artık yazılmıyor.
