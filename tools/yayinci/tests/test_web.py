"""Arayüz duman testi (Flask test istemcisi; ağ yok)."""
import pytest

import ayarlar
from motor import Motor
from web import create_app

H = {"X-Yayinci": "1"}


@pytest.fixture
def istemci():
    app = create_app(Motor())
    app.config["TESTING"] = True
    return app.test_client()


def test_ana_sayfa_ve_sekmeler(istemci):
    r = istemci.get("/", base_url="http://127.0.0.1:8765")
    assert r.status_code == 200
    metin = r.get_data(as_text=True)
    for sekme in ("Ayarlar", "Kuyruk / Takvim", "Yüklenenler", "Instagram", "Günlük (log)"):
        assert sekme in metin


def test_api_uclari(istemci):
    b = "http://127.0.0.1:8765"
    v = istemci.get("/api/profiller", base_url=b).get_json()
    assert v["aktif"] == "muma-library" and v["profiller"][0]["ad"] == "MuMa Library"
    a = istemci.get("/api/ayarlar", base_url=b).get_json()
    assert a["profil"]["youtube"]["cocuklar_icin"] is False
    assert a["profil"]["takvim"]["uzun"]["gunler"]["0"] == ["17:00"]
    assert a["katalog"]["bolum_sayisi"] >= 40
    assert istemci.get("/api/kuyruk", base_url=b).status_code == 200
    assert istemci.get("/api/yuklenenler", base_url=b).status_code == 200
    assert istemci.get("/api/gunluk", base_url=b).status_code == 200


def test_ayar_kaydetme_ve_gizli_anahtar_maskesi(istemci):
    b = "http://127.0.0.1:8765"
    r = istemci.post("/api/ayarlar", json={"ayarlar": {"yz": {"anahtar": "sk-or-v1-gizlianahtar9999"}}}, headers=H, base_url=b)
    assert r.status_code == 200
    a = istemci.get("/api/ayarlar", base_url=b).get_json()
    assert a["profil"]["yz"]["anahtar"] == "••••9999"
    # maskeli değer geri gelirse anahtar korunur
    istemci.post("/api/ayarlar", json={"ayarlar": {"yz": {"anahtar": "••••9999", "model": "openrouter/free"}}}, headers=H, base_url=b)
    p = ayarlar.profil_yukle("muma-library")
    assert p["yz"]["anahtar"] == "sk-or-v1-gizlianahtar9999" and p["yz"]["model"] == "openrouter/free"
    # bozuk saat reddedilir
    r = istemci.post("/api/ayarlar", json={"ayarlar": {"takvim": {"uzun": {"gunler": {"0": ["25:99"]}}}}}, headers=H, base_url=b)
    assert r.status_code == 400


def test_guvenlik_basligi_ve_host(istemci):
    b = "http://127.0.0.1:8765"
    assert istemci.post("/api/hepsini_onayla", json={}, base_url=b).status_code == 403
    assert istemci.get("/", base_url="http://kotu-site.example").status_code == 403
    assert istemci.post("/api/hepsini_onayla", json={}, headers=H, base_url=b).status_code == 200


def test_profil_olusturma(istemci):
    b = "http://127.0.0.1:8765"
    r = istemci.post("/api/profil", json={"ad": "Yemek Kanalı"}, headers=H, base_url=b)
    assert r.get_json()["id"] == "yemek-kanali"
    p = ayarlar.profil_yukle("yemek-kanali")
    assert p["kanal"]["ad"] == "Yemek Kanalı" and p["meta_kaynagi"]["katalog_yolu"] == ""
    v = istemci.get("/api/profiller", base_url=b).get_json()
    assert v["aktif"] == "yemek-kanali" and len(v["profiller"]) == 2


def test_planla_bos_klasorle(istemci):
    r = istemci.post("/api/planla", json={"yz": False}, headers=H, base_url="http://127.0.0.1:8765")
    assert r.status_code == 200 and r.get_json()["eklenen"] == 0


def test_gunluk_gizli_anahtari_yazmaz(tmp_path):
    ayarlar.gizli_kaydet("sk-or-v1-cokgizli1234567")
    assert "cokgizli" not in ayarlar.sansurle("anahtar sk-or-v1-cokgizli1234567 kullanıldı")
    assert "abc.def" not in ayarlar.sansurle("Authorization: Bearer abc.def")
    assert "XYZ" not in ayarlar.sansurle("https://x/?access_token=XYZ&a=1")


def test_yapistirilan_yoldaki_tirnaklar_temizlenir(istemci):
    istemci.post("/api/ayarlar", json={"ayarlar": {"klasorler": {"uzun": ' "C:\\Videolar\\Uzun" '}}},
                 headers=H, base_url="http://127.0.0.1:8765")
    assert ayarlar.profil_yukle("muma-library")["klasorler"]["uzun"] == "C:\\Videolar\\Uzun"
