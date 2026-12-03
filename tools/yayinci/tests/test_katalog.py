import hashlib
import json

import katalog as kat


def test_normalize_turkce():
    assert kat.normalize("Tsunami nasıl oluşur?") == "tsunami-nasil-olusur"
    assert kat.normalize("ÇÖL Hayvanları Nasıl Hayatta Kalır") == "col-hayvanlari-nasil-hayatta-kalir"
    assert kat.normalize("Rüzgâr  nasıl  oluşur!!") == "ruzgar-nasil-olusur"
    assert kat.normalize("İnek") == "inek"


def test_tur_ayir():
    assert kat.tur_ayir("tsunami-nasil-olusur-short-1") == ("tsunami-nasil-olusur", "short-1")
    assert kat.tur_ayir("tsunami-nasil-olusur-short2") == ("tsunami-nasil-olusur", "short-2")
    assert kat.tur_ayir("tsunami-nasil-olusur-sarki") == ("tsunami-nasil-olusur", "sarki")
    assert kat.tur_ayir("tsunami-nasil-olusur") == ("tsunami-nasil-olusur", None)


def _dosya(klasor, ad, icerik=b"x"):
    yol = klasor / ad
    yol.write_bytes(icerik)
    return yol


def _katalog(mini_katalog):
    return kat.Katalog.yukle(mini_katalog)


def test_slug_ve_turkce_baslikla_eslesme(tmp_path, mini_katalog):
    k = _katalog(mini_katalog)
    for ad in ("tsunami-nasil-olusur.mp4", "Tsunami nasıl oluşur.mp4", "Tsunami nasıl oluşur?.mp4",
               "2026-11-18-tsunami-nasil-olusur.mp4", "TSUNAMI NASIL OLUŞUR (1).mp4"):
        e = kat.eslestir(_dosya(tmp_path, ad), "uzun", k, sure_al=None)
        assert (e.anahtar, e.tur, e.guven) == ("tsunami-nasil-olusur", "uzun", "kesin"), ad


def test_shorts_dosya_adlari(tmp_path, mini_katalog):
    k = _katalog(mini_katalog)
    for ad, tur in (("fosil-nedir_short-1.mp4", "short-1"), ("fosil-nedir_short-2.mp4", "short-2"),
                    ("fosil-nedir_sarki.mp4", "sarki"), ("Fosil nedir short 1.mp4", "short-1")):
        e = kat.eslestir(_dosya(tmp_path, ad), "shorts", k, sure_al=None)
        assert (e.anahtar, e.tur) == ("fosil-nedir", tur), ad


def test_video_1_eslesmez_sure_onerisi_verir(tmp_path, mini_katalog):
    k = _katalog(mini_katalog)
    tsunami_sure = k.bolum("tsunami-nasil-olusur")["sureSn"]
    e = kat.eslestir(_dosya(tmp_path, "video (1).mp4"), "uzun", k, sure_al=lambda _: tsunami_sure + 0.05)
    assert e.guven == "yok" and e.anahtar is None
    assert e.oneriler[0]["slug"] == "tsunami-nasil-olusur"
    assert "süre" in e.oneriler[0]["neden"]
    # ffprobe yoksa (sure_al None döner) yine çökmez
    e2 = kat.eslestir(_dosya(tmp_path, "video.mp4"), "uzun", k, sure_al=lambda _: None)
    assert e2.guven == "yok" and e2.oneriler == []


def test_ayni_dosya_ozetle_taninir(tmp_path, mini_katalog):
    icerik = b"gercek video baytlari"
    veri = json.loads(mini_katalog.read_text(encoding="utf-8"))
    hedef = next(b for b in veri["bolumler"] if b["slug"] == "deprem-nasil-olur")
    hedef["dosyalar"]["uzun"] = {"boyut": len(icerik), "sha256": hashlib.sha256(icerik).hexdigest()}
    k = kat.Katalog(veri)
    e = kat.eslestir(_dosya(tmp_path, "video (3).mp4", icerik), "uzun", k, hash_al=kat.sha256, sure_al=None)
    assert (e.anahtar, e.guven, e.yontem) == ("deprem-nasil-olur", "kesin", "aynı dosya (özet)")


def test_benzer_ad(tmp_path, mini_katalog):
    k = _katalog(mini_katalog)
    e = kat.eslestir(_dosya(tmp_path, "tsunami-nasil-olusr.mp4"), "uzun", k, sure_al=None)
    assert e.anahtar == "tsunami-nasil-olusur" and e.guven == "yuksek"
    e = kat.eslestir(_dosya(tmp_path, "tsunamiler hakkinda.mp4"), "uzun", k, sure_al=None)
    assert e.anahtar is None
    assert any(o["slug"] == "tsunami-nasil-olusur" for o in e.oneriler) or e.oneriler == []


def test_elle_eslesme_ve_yan_dosya(tmp_path, mini_katalog):
    k = _katalog(mini_katalog)
    yol = _dosya(tmp_path, "video.mp4")
    e = kat.eslestir(yol, "uzun", k, elle={str(yol): {"anahtar": "fosil-nedir", "tur": "uzun"}}, sure_al=None)
    assert (e.anahtar, e.yontem) == ("fosil-nedir", "elle")
    yol2 = _dosya(tmp_path, "klip.mp4")
    (tmp_path / "klip.json").write_text(json.dumps({"konu": "deprem-nasil-olur", "tur": "sarki", "title": "T"}),
                                        encoding="utf-8")
    e = kat.eslestir(yol2, "shorts", k, sure_al=None)
    assert (e.anahtar, e.tur, e.yontem) == ("deprem-nasil-olur", "sarki", "yan dosya")
    assert e.yan_dosya["baslik"] == "T"


def test_txt_yan_dosya(tmp_path):
    yol = _dosya(tmp_path, "tarif.mp4")
    (tmp_path / "tarif.txt").write_text("Kek tarifi\nÇok kolay bir kek.\nEtiketler: kek, tatlı\nHashtagler: #kek #tatli",
                                        encoding="utf-8")
    yan = kat.yan_dosya_oku(yol)
    assert yan["baslik"] == "Kek tarifi" and yan["etiketler"] == ["kek", "tatlı"]
    assert yan["hashtagler"] == ["kek", "tatli"] and yan["aciklama"] == "Çok kolay bir kek."


def test_katalogsuz_anahtar_dosya_adindan(tmp_path):
    e = kat.eslestir(_dosya(tmp_path, "Mercimek Köftesi_short-2.mp4"), "shorts", kat.Katalog(), sure_al=None)
    assert (e.anahtar, e.tur, e.guven) == ("mercimek-koftesi", "short-2", "kesin")


def test_yeniden_adlandir(tmp_path):
    yol = _dosya(tmp_path, "video (1).mp4")
    (tmp_path / "video (1).json").write_text("{}", encoding="utf-8")
    yeni = kat.yeniden_adlandir(yol, "fosil-nedir", "short-1")
    assert yeni.name == "fosil-nedir_short-1.mp4" and yeni.exists() and not yol.exists()
    assert (tmp_path / "fosil-nedir_short-1.json").exists()


def test_macos_ayrisik_unicode_adlari(tmp_path, mini_katalog):
    import unicodedata
    ad = unicodedata.normalize("NFD", "Tsunami nasıl oluşur.mp4")
    e = kat.eslestir(_dosya(tmp_path, ad), "uzun", _katalog(mini_katalog), sure_al=None)
    assert e.anahtar == "tsunami-nasil-olusur"
