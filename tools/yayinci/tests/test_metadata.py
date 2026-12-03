import json

import pytest

import ayarlar
import metadata as m
from conftest import SahteYanit, yz_yaniti

PROFIL = ayarlar.MUMA_PROFIL


@pytest.fixture
def tsunami(katalog_verisi):
    return next(b for b in katalog_verisi["bolumler"] if b["slug"] == "tsunami-nasil-olusur")


def test_tum_bolumlerde_sablon_kurallara_uyar(katalog_verisi):
    for b in katalog_verisi["bolumler"]:
        for tur in ("uzun", "short-1", "short-2", "sarki"):
            meta = m.uret(b, tur, PROFIL, yz_kullan=False)
            assert meta["uyarilar"] == [], (b["slug"], tur, meta["uyarilar"])
            if tur == "uzun":
                assert len(meta["baslik"]) <= 70
            else:
                assert meta["baslik"].endswith(" #Shorts")
                assert len(meta["baslik"]) <= 60 + len(" #Shorts")
            assert m.emoji_say(meta["baslik"]) <= 1
            assert m.etiket_uzunlugu(meta["etiketler"]) <= 500
            assert len(meta["aciklama"].encode()) <= 5000


def test_uzun_aciklama_bolumleri_0_00_ile_baslar(tsunami):
    meta = m.uret(tsunami, "uzun", PROFIL, yz_kullan=False)
    satirlar = meta["aciklama"].split("⏱️ Bölümler\n")[1].split("\n\n")[0].splitlines()
    assert satirlar[0].startswith("0:00 ")
    assert len(satirlar) >= 3
    assert "📖 Sözlük" in meta["aciklama"] and "📚 Kaynaklar" in meta["aciklama"]
    assert "https://www.noaa.gov/" in meta["aciklama"]
    assert meta["aciklama"].rstrip().endswith("#tsunami #bilim #çocuklariçinbilim")
    assert "MuMa Library" in meta["etiketler"]


def test_kisa_bolumler_birlestirilir():
    bolumler = [{"saniye": 0, "baslik": "Açılış"}, {"saniye": 7, "baslik": "Giriş"},
                {"saniye": 40, "baslik": "Orta"}, {"saniye": 95, "baslik": "Son"}]
    sonuc = m.bolumleri_duzelt(bolumler, 200)
    assert [(b["zaman"], b["baslik"]) for b in sonuc] == [("0:00", "Giriş"), ("0:40", "Orta"), ("1:35", "Son")]
    # 0:00 ile başlamayan liste 0:00'a çekilir; 3'ten az bölüm kalırsa hiç gösterilmez
    assert m.bolumleri_duzelt([{"saniye": 5, "baslik": "A"}, {"saniye": 30, "baslik": "B"}], 100) == []


def test_son_bolum_videonun_sonuna_cok_yakinsa_atilir():
    bolumler = [{"saniye": 0, "baslik": "A"}, {"saniye": 20, "baslik": "B"}, {"saniye": 40, "baslik": "C"},
                {"saniye": 95, "baslik": "D"}]
    assert [b["baslik"] for b in m.bolumleri_duzelt(bolumler, 100)] == ["A", "B", "C"]


def test_dogrulama_hatalari_yakalar():
    assert m.dogrula_baslik("BU HARİKA BİR VİDEO", 70)
    assert m.dogrula_baslik("İki emoji 🌊🌋", 70)
    assert m.dogrula_baslik("x" * 71, 70)
    assert m.dogrula_baslik("Bu bir mucize!", 70)
    assert not m.dogrula_baslik("NASA ve DART ne yapar? 🌊", 70)
    hatalar = m.dogrula_youtube({"baslik": "Kısa video", "aciklama": "a", "etiketler": []}, "short-1")
    assert any("#Shorts" in h for h in hatalar)
    hatalar = m.dogrula_youtube({"baslik": "Başlık", "aciklama": "0:10 Giriş\n1:00 Son", "etiketler": []}, "uzun")
    assert any("0:00" in h for h in hatalar)


def test_emoji_sayimi_birlesik_emojileri_tek_sayar():
    assert m.emoji_say("Kutup ayıları 🐻‍❄️") == 1
    assert m.emoji_say("Göz 👁️ ve kalp ❤️") == 2


def test_sarki_shortu_sarki_adini_tasir(tsunami):
    meta = m.uret(tsunami, "sarki", PROFIL, yz_kullan=False)
    assert meta["baslik"] == "🎵 Yüksek Yere | Tsunami şarkısı #Shorts"
    assert "#Shorts" in meta["aciklama"]


def test_short_basligi_shorts_planindan_gelir(katalog_verisi):
    deprem = next(b for b in katalog_verisi["bolumler"] if b["slug"] == "deprem-nasil-olur")
    assert m.uret(deprem, "short-1", PROFIL, yz_kullan=False)["baslik"] == "Yer neden aniden sarsılır? #Shorts"


def test_instagram_metni(tsunami):
    metin = m.uret(tsunami, "short-1", PROFIL, yz_kullan=False)["instagram"]
    etiketler = [w for w in metin.split() if w.startswith("#")]
    assert 10 <= len(etiketler) <= 20
    assert len(set(etiketler)) == len(etiketler)
    assert "Tamamı YouTube'da: MuMa Library" in metin
    assert m.dogrula_instagram(metin) == []


def test_etiketler_500_karakteri_asmaz():
    cok = [f"etiket numara {i}" for i in range(100)]
    sonuc = m.etiketleri_sigdir(cok)
    assert m.etiket_uzunlugu(sonuc) <= 500
    assert len(sonuc) < 100


def test_ana_link_en_uste_bir_kez_eklenir():
    aciklama = m.ana_link_ekle("Kanca\n\nÖzet", "https://www.youtube.com/watch?v=abc", PROFIL)
    assert aciklama.startswith("▶ Tamamı: https://www.youtube.com/watch?v=abc\n\n")
    assert m.ana_link_ekle(aciklama, "https://www.youtube.com/watch?v=abc", PROFIL) == aciklama


# ------------------------------------------------------------------ yapay zekâ (ağ taklit edilir)

def _yz_profil():
    p = json.loads(json.dumps(PROFIL))
    p["yz"]["anahtar"] = "sk-or-test-anahtar-123456"
    return p


def test_yz_gecerli_cikti_kullanilir(tsunami):
    cagrilar = []

    def post(url, json=None, timeout=None, headers=None):
        cagrilar.append((url, json, headers))
        return yz_yaniti('{"baslik": "Dev dalgalar nereden gelir? 🌊", "kanca": "Deniz neden aniden çekilir?", '
                         '"ozet": "Tsunaminin deniz altı depremleriyle nasıl başladığını öğreniyoruz.", '
                         '"etiketler": ["tsunami nedir"], "hashtagler": ["dalga"]}')

    meta = m.uret(tsunami, "uzun", _yz_profil(), post=post)
    assert meta["baslik"] == "Dev dalgalar nereden gelir? 🌊"
    assert meta["aciklama"].startswith("Deniz neden aniden çekilir?")
    assert "⏱️ Bölümler\n0:00" in meta["aciklama"]  # bölümler yine katalogdan
    assert "tsunami nedir" in meta["etiketler"]
    assert meta["kaynak"].startswith("yapay zekâ")
    assert cagrilar[0][0] == m.OPENROUTER_URL
    assert cagrilar[0][1]["model"] == "meta-llama/llama-3.3-70b-instruct:free"


def test_yz_uydurma_sayi_ve_abarti_reddedilir(tsunami):
    def post(url, json=None, timeout=None, headers=None):
        return yz_yaniti('{"baslik": "Tsunami 900 km hızla gelir!", "kanca": "Bu bir mucize!", '
                         '"ozet": "Dalga 30 metre olur.", "etiketler": [], "hashtagler": []}')

    meta = m.uret(tsunami, "uzun", _yz_profil(), post=post)
    assert meta["baslik"] == m.uzun_baslik_sablon(tsunami, PROFIL)
    assert "mucize" not in meta["aciklama"] and "30 metre" not in meta["aciklama"]


def test_yz_hatasinda_sablona_duser(tsunami):
    def post(url, json=None, timeout=None, headers=None):
        raise ConnectionError("ağ yok")

    meta = m.uret(tsunami, "short-1", _yz_profil(), post=post)
    assert meta["kaynak"] == "şablon"
    assert meta["uyarilar"] == []


def test_yz_json_modu_desteklenmezse_duz_istem_ve_yedek_model(tsunami):
    cagrilar = []

    def post(url, json=None, timeout=None, headers=None):
        cagrilar.append(json)
        if json["model"].endswith(":free"):
            return SahteYanit(429, {})
        if "response_format" in json:
            return SahteYanit(400, {})
        return yz_yaniti('```json\n{"baslik": "Tsunami nasıl başlar?", "kanca": "", "ozet": ""}\n```')

    meta = m.uret(tsunami, "short-1", _yz_profil(), post=post)
    assert meta["baslik"] == "Tsunami nasıl başlar? #Shorts"
    assert [c["model"] for c in cagrilar] == ["meta-llama/llama-3.3-70b-instruct:free", "openrouter/free", "openrouter/free"]


def test_anahtar_yoksa_yz_cagrilmaz(tsunami):
    def post(*a, **k):
        raise AssertionError("çağrılmamalıydı")

    assert m.uret(tsunami, "uzun", PROFIL, post=post)["kaynak"] == "şablon"


# ------------------------------------------------------------------ yan dosya / katalogsuz

def test_elle_yazilmis_yan_dosya_onceliklidir(tsunami):
    yan = {"baslik": "Benim başlığım", "aciklama": "Benim açıklamam", "etiketler": ["a", "b"]}
    meta = m.uret(tsunami, "short-1", PROFIL, yan=yan, yz_kullan=False)
    assert meta["baslik"] == "Benim başlığım #Shorts"
    assert meta["aciklama"] == "Benim açıklamam"
    assert meta["kaynak"] == "yan dosya"


def test_katalogsuz_dosya_adindan_bolum():
    profil = json.loads(json.dumps(ayarlar.PROFIL_VARSAYILAN))
    profil["kanal"]["ad"] = "Yemek Kanalı"
    bolum = m.dosyadan_bolum("Fırında Mercimek Köftesi_short-1.mp4", None, profil)
    assert bolum["soru"] == "Fırında Mercimek Köftesi"
    meta = m.uret(bolum, "short-1", profil, yz_kullan=False)
    assert meta["baslik"].startswith("Fırında Mercimek Köftesi")
    assert meta["baslik"].endswith("#Shorts")
    bolum2 = m.dosyadan_bolum("firinda-mercimek-koftesi.mp4", None, profil)
    assert bolum2["soru"] == "Firinda mercimek koftesi"
