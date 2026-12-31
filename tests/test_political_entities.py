"""Siyaset dikey varlık çıkarımı ve aktör kataloğu testleri (Spec v3.5 §5)."""

from __future__ import annotations

from politikdesk.nlp.entities import (
    INSTITUTIONS,
    POLITICAL_ACTORS,
    extract,
    extract_institutions,
    extract_political_actors,
)


def test_political_actors_catalog_size() -> None:
    """Aktör ve kurum kataloğu zengin olmalı."""
    assert len(POLITICAL_ACTORS) >= 40
    assert len(INSTITUTIONS) >= 40


def test_political_leaders_alias_resolution() -> None:
    """Lider alias'ları kanonik isimlere çözülmeli."""
    text1 = "Erdoğan ve Özgür Özel Meclis açılışında bir araya geldi"
    extracted = extract(text1)
    names = {e.canonical_name for e in extracted}
    assert "Recep Tayyip Erdoğan" in names
    assert "Özgür Özel" in names

    text2 = "Bahçeli grup toplantısında önemli açıklamalarda bulundu"
    extracted2 = extract(text2)
    assert any(e.canonical_name == "Devlet Bahçeli" for e in extracted2)

    text3 = "İmamoğlu ve Mansur Yavaş yerel yönetimler zirvesine katıldı"
    extracted3 = extract(text3)
    names3 = {e.canonical_name for e in extracted3}
    assert "Ekrem İmamoğlu" in names3
    assert "Mansur Yavaş" in names3


def test_cabinet_ministers_extraction() -> None:
    """Kabine üyeleri hem unvanla hem isimle doğru çıkarılmalı."""
    text = "Dışişleri Bakanı Hakan Fidan ve İçişleri Bakanı Ali Yerlikaya ortak basın toplantısı düzenledi"
    extracted = extract(text)
    names = {e.canonical_name for e in extracted}
    assert "Hakan Fidan" in names
    assert "Ali Yerlikaya" in names


def test_high_judiciary_and_parliamentary_entities() -> None:
    """Yüksek yargı ve TBMM ihtisas komisyonları doğru tanınmalı."""
    text = "Anayasa Mahkemesi ve Yüksek Seçim Kurulu kararları TBMM Plan ve Bütçe Komisyonu gündemine geldi"
    extracted = extract(text)
    names = {e.canonical_name for e in extracted}
    assert "Anayasa Mahkemesi" in names
    assert "Yüksek Seçim Kurulu" in names
    assert "TBMM Plan ve Bütçe Komisyonu" in names


def test_political_parties_extraction() -> None:
    """Siyasi partiler ve kısaltmaları tanınmalı."""
    text = "AK Parti, CHP, MHP ve DEM Parti temsilcileri TBMM'de toplandı"
    extracted = extract(text)
    names = {e.canonical_name for e in extracted}
    assert "Adalet ve Kalkınma Partisi" in names
    assert "Cumhuriyet Halk Partisi" in names
    assert "Milliyetçi Hareket Partisi" in names
    assert "Halkların Eşitlik ve Demokrasi Partisi" in names


def test_political_key_entities_marking() -> None:
    """Kilit siyasi varlıklar is_key_entity olarak işaretlenmeli."""
    text = "TBMM Başkanı Numan Kurtulmuş ve Ekrem İmamoğlu açıklama yaptı"
    extracted = extract(text)
    key_names = {e.canonical_name for e in extracted if e.is_key_entity}
    assert "Türkiye Büyük Millet Meclisi" in key_names or "Ekrem İmamoğlu" in key_names


def test_case_insensitivity_and_diacritics() -> None:
    """Büyük/küçük harf ve Türkçe diyakritik çözümleme sağlam olmalı."""
    res1 = extract_political_actors("erdogan ve ozgur ozel gorustu")
    names1 = {e.canonical_name for e in res1}
    assert "Recep Tayyip Erdoğan" in names1
    assert "Özgür Özel" in names1

    res2 = extract_institutions("aym ve ysk kararlari")
    names2 = {e.canonical_name for e in res2}
    assert "Anayasa Mahkemesi" in names2
    assert "Yüksek Seçim Kurulu" in names2


def test_actor_freshness_validator() -> None:
    """Aktör tazelik doğrulayıcı betiği başarıyla çalışmalı."""
    from scripts.validate_actor_freshness import validate_freshness

    exit_code = validate_freshness(max_age_days=90, strict=True)
    assert exit_code == 0


def test_institution_with_bare_turkish_case_suffix_is_recognised() -> None:
    """Kurum adları kesmesiz çekimlenir; 2026-11-14 Golden Set teşhisi."""
    from politikdesk.nlp.entities import extract_institutions

    names = {
        e.canonical_name
        for e in extract_institutions(
            "Ulaştırma ve Altyapı Bakanlığının yatırım projeleri; Rekabet Kurulunca izin verildi"
        )
    }
    assert "Ulaştırma ve Altyapı Bakanlığı" in names
    assert "Rekabet Kurumu" in names


def test_short_alias_does_not_take_a_bare_suffix() -> None:
    """Kısaltmalar kesmeyle çekimlenir; "fed" + "ex" bir kurum değildir."""
    from politikdesk.nlp.entities import extract_institutions

    names = {e.canonical_name for e in extract_institutions("Fedex kargo ve spklar")}
    assert "Federal Rezerv" not in names
    assert "Sermaye Piyasası Kurulu" not in names
    assert {e.canonical_name for e in extract_institutions("Fed'in kararı")} == {"Federal Rezerv"}


def test_minister_title_resolves_to_the_ministry() -> None:
    from politikdesk.nlp.entities import extract_institutions

    names = {e.canonical_name for e in extract_institutions("Ticaret Bakanı ihracatı açıkladı")}
    assert "Ticaret Bakanlığı" in names


def test_constitutional_court_president_changed_in_december_2026() -> None:
    """Soyadı ortak olan iki kişi (Muhterem / Muharrem İnce) birbirine karışmamalı."""
    from politikdesk.nlp.entities import extract_political_actors

    text = "AYM Başkanı Muhterem İnce göreve başladı."
    new = {actor.canonical_name for actor in extract_political_actors(text)}
    assert "Muhterem İnce" in new
    assert "Muharrem İnce" not in new
