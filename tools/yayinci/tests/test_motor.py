"""Motor: planlama, yükleme (taklit), defter ile tekrar yüklememe, yedekleme, Short bağlantısı."""
import shutil
from datetime import datetime, timedelta, timezone

import pytest

import ayarlar
import youtube
from motor import Motor

PID = "muma-library"


class SahteYouTube:
    def __init__(self):
        self.yuklenenler = []
        self.yorumlar = []
        self.sayac = 0

    def yukle(self, yt, dosya, govde, ilerleme=None):
        self.sayac += 1
        if ilerleme:
            ilerleme(0.5)
        self.yuklenenler.append((dosya.name, govde))
        return f"vid{self.sayac}"

    def yorum(self, yt, video_id, metin):
        self.yorumlar.append((video_id, metin))
        return "yorum1"


@pytest.fixture
def kurulum(tmp_path, mini_katalog, monkeypatch):
    uzun, shorts, yedek = tmp_path / "uzun", tmp_path / "shorts", tmp_path / "yedek"
    for k in (uzun, shorts, yedek):
        k.mkdir()
    (uzun / "Fosil nedir.mp4").write_bytes(b"fosil-uzun")
    (uzun / "deprem-nasil-olur.mp4").write_bytes(b"deprem-uzun")
    (uzun / "gokyuzu-neden-mavi.mp4").write_bytes(b"taslak")
    (uzun / "video (1).mp4").write_bytes(b"bilinmeyen")
    (shorts / "fosil-nedir_short-1.mp4").write_bytes(b"fosil-s1")
    (shorts / "fosil-nedir_sarki.mp4").write_bytes(b"fosil-sarki")
    (shorts / "deprem-nasil-olur_short-1.mp4").write_bytes(b"deprem-s1")

    profil = ayarlar.profil_yukle(PID)
    profil["klasorler"] = {"uzun": str(uzun), "shorts": str(shorts), "yedek": str(yedek), "yedek_islem": "tasi"}
    profil["meta_kaynagi"]["katalog_yolu"] = str(mini_katalog)
    profil["onay"]["otomatik"] = True
    ayarlar.profil_kaydet(PID, profil)

    motor = Motor()
    saat = {"simdi": datetime(2026, 12, 7, 6, 0, tzinfo=timezone.utc)}  # İstanbul 09:00 pazartesi
    motor.saat = lambda: saat["simdi"]
    motor.sure_al = lambda _: None
    sahte = SahteYouTube()
    motor.yt_servis = lambda pid: object()
    motor.yt_yukle = sahte.yukle
    motor.yt_yorum = sahte.yorum
    motor.yt_son_yuklemeler = lambda yt, n: []
    monkeypatch.setattr(youtube, "bagli_mi", lambda pid: True)
    monkeypatch.setattr(youtube, "verilen_kapsamlar", lambda pid: youtube.kapsamlar(profil))
    return {"motor": motor, "sahte": sahte, "saat": saat, "uzun": uzun, "shorts": shorts, "yedek": yedek}


def test_planla_esler_atlar_ve_saat_atar(kurulum):
    m = kurulum["motor"]
    ozet = m.planla(PID, yz=False)
    k = m.kuyruk(PID)
    kimlikler = {i["kimlik"]: i for i in k["isler"]}
    assert set(kimlikler) == {"youtube:fosil-nedir:uzun", "youtube:deprem-nasil-olur:uzun",
                              "youtube:fosil-nedir:short-1", "youtube:fosil-nedir:sarki",
                              "youtube:deprem-nasil-olur:short-1"}
    assert ozet["eslesmeyen"] == 1 and k["eslesmeyenler"][0]["dosya"].endswith("video (1).mp4")
    assert any("Taslak" in a["neden"] for a in k["atlananlar"])  # #1 yayınlanmaz
    # katalog sırası: fosil (#3) önce, deprem (#7) sonra; Short aynı günün konusundan
    assert kimlikler["youtube:fosil-nedir:uzun"]["slot"] == "2026-12-07T14:00:00Z"
    assert kimlikler["youtube:fosil-nedir:short-1"]["slot"] == "2026-12-07T16:00:00Z"
    assert kimlikler["youtube:deprem-nasil-olur:uzun"]["slot"] == "2026-12-08T14:00:00Z"
    assert kimlikler["youtube:deprem-nasil-olur:short-1"]["slot"] == "2026-12-08T16:00:00Z"
    assert kimlikler["youtube:fosil-nedir:sarki"]["slot"] == "2026-12-09T16:00:00Z"


def test_yukleme_defter_yedek_ve_tekrar_yok(kurulum):
    m, sahte = kurulum["motor"], kurulum["sahte"]
    m.planla(PID, yz=False)
    ozet = m.bir_tur(PID)
    # zamanlı mod: 10 gün içindekilerin hepsi önceden yüklenir (güvenlik sınırı 6)
    assert ozet["youtube"] == 5
    ilk = sahte.yuklenenler[0]
    assert ilk[0] == "Fosil nedir.mp4"
    assert ilk[1]["status"] == {"privacyStatus": "private", "selfDeclaredMadeForKids": False,
                                "containsSyntheticMedia": False, "embeddable": True,
                                "publishAt": "2026-12-07T14:00:00Z"}
    assert ilk[1]["snippet"]["categoryId"] == "27" and ilk[1]["snippet"]["defaultLanguage"] == "tr"
    # Short açıklamasının başında ana videonun adresi
    short = next(g for ad, g in sahte.yuklenenler if ad == "fosil-nedir_short-1.mp4")
    assert short["snippet"]["description"].startswith("▶ Tamamı: https://www.youtube.com/watch?v=vid1")
    assert short["snippet"]["title"].endswith("#Shorts")
    # defter + yedek (taşındı)
    defter = m.yt_defter(PID).kayitlar()
    assert len(defter) == 5 and defter[0]["video_id"] == "vid1"
    assert not (kurulum["uzun"] / "Fosil nedir.mp4").exists()
    assert (kurulum["yedek"] / "Fosil nedir.mp4").exists()
    assert m.kuyruk(PID)["isler"] == []
    # aynı dosya başka adla geri gelse bile yeniden yüklenmez (özet + konu anahtarı)
    shutil.copy(kurulum["yedek"] / "Fosil nedir.mp4", kurulum["uzun"] / "fosil (kopya).mp4")
    (kurulum["uzun"] / "fosil-nedir.mp4").write_bytes(b"yeniden render edilmis")
    assert m.planla(PID, yz=False)["eklenen"] == 0
    m.bir_tur(PID)
    assert len(sahte.yuklenenler) == 5


def test_short_ana_videoyu_bekler_ve_yorum_eklenir(kurulum):
    m, sahte, saat = kurulum["motor"], kurulum["sahte"], kurulum["saat"]
    profil = ayarlar.profil_yukle(PID)
    profil["kota"]["gunluk_en_fazla_yukleme"] = 1
    ayarlar.profil_kaydet(PID, profil)
    m.planla(PID, yz=False)
    m.bir_tur(PID)
    assert [ad for ad, _ in sahte.yuklenenler] == ["Fosil nedir.mp4"]
    # yorum: Short henüz yayınlanmadı -> yorum yok
    saat["simdi"] = datetime(2026, 12, 7, 8, 30, tzinfo=timezone.utc)  # Pasifik günü değişti, kota yenilendi
    m.bir_tur(PID)
    assert sahte.yuklenenler[1][0] == "fosil-nedir_short-1.mp4"
    assert sahte.yorumlar == []
    saat["simdi"] = datetime(2026, 12, 7, 16, 5, tzinfo=timezone.utc)  # Short yayında
    m.bir_tur(PID)
    assert sahte.yorumlar and sahte.yorumlar[0][0] == "vid2"
    assert "https://www.youtube.com/watch?v=vid1" in sahte.yorumlar[0][1]


def test_cocuklara_ozelse_yorum_eklenmez(kurulum):
    m, sahte, saat = kurulum["motor"], kurulum["sahte"], kurulum["saat"]
    profil = ayarlar.profil_yukle(PID)
    profil["youtube"]["cocuklar_icin"] = True
    ayarlar.profil_kaydet(PID, profil)
    m.planla(PID, yz=False)
    m.bir_tur(PID)
    assert sahte.yuklenenler[0][1]["status"]["selfDeclaredMadeForKids"] is True
    saat["simdi"] += timedelta(days=5)
    m.bir_tur(PID)
    assert sahte.yorumlar == []


def test_yarida_kalan_yukleme_kanalda_bulunursa_tekrar_yuklenmez(kurulum):
    m, sahte = kurulum["motor"], kurulum["sahte"]
    m.planla(PID, yz=False)
    k = m.kuyruk(PID)
    hedef = next(i for i in k["isler"] if i["kimlik"] == "youtube:fosil-nedir:uzun")
    hedef["durum"] = "yukleniyor"
    m.kuyruk_yaz(PID, k)
    m.yt_son_yuklemeler = lambda yt, n: [{"video_id": "eskiVid", "baslik": hedef["meta"]["baslik"]}]
    m.bir_tur(PID)
    assert "Fosil nedir.mp4" not in [ad for ad, _ in sahte.yuklenenler]
    assert m.yt_defter(PID).bul("fosil-nedir", "uzun")["video_id"] == "eskiVid"


def test_hata_sonrasi_bekleyip_yeniden_dener(kurulum):
    m, sahte, saat = kurulum["motor"], kurulum["sahte"], kurulum["saat"]
    m.planla(PID, yz=False)
    deneme = {"n": 0}

    def bozuk(yt, dosya, govde, ilerleme=None):
        deneme["n"] += 1
        raise youtube.YouTubeHatasi("geçici sorun")

    m.yt_yukle = bozuk
    m.bir_tur(PID)
    i = next(x for x in m.kuyruk(PID)["isler"] if x["kimlik"] == "youtube:fosil-nedir:uzun")
    assert i["durum"] == "hazir" and i["deneme"] == 1 and i["sonraki_deneme"]
    once = deneme["n"]
    m.bir_tur(PID)  # bekleme süresi dolmadı
    assert deneme["n"] == once
    m.yt_yukle = sahte.yukle
    saat["simdi"] += timedelta(minutes=20)
    m.bir_tur(PID)
    assert m.yt_defter(PID).bul("fosil-nedir", "uzun")


def test_kopyala_modunda_dosya_yerinde_kalir(kurulum):
    m = kurulum["motor"]
    profil = ayarlar.profil_yukle(PID)
    profil["klasorler"]["yedek_islem"] = "kopyala"
    ayarlar.profil_kaydet(PID, profil)
    m.planla(PID, yz=False)
    m.bir_tur(PID)
    assert (kurulum["uzun"] / "Fosil nedir.mp4").exists() and (kurulum["yedek"] / "Fosil nedir.mp4").exists()
    assert m.planla(PID, yz=False)["eklenen"] == 0


def test_instagram_elle_disa_aktarma_ve_ayri_defter(kurulum, tmp_path):
    m = kurulum["motor"]
    profil = ayarlar.profil_yukle(PID)
    profil["instagram"]["acik"] = True
    profil["instagram"]["disa_aktar_klasoru"] = str(tmp_path / "ig")
    ayarlar.profil_kaydet(PID, profil)
    m.planla(PID, yz=False)
    ig_isler = [i for i in m.kuyruk(PID)["isler"] if i["platform"] == "instagram"]
    assert len(ig_isler) == 3 and all(i["slot"] for i in ig_isler)
    m.bir_tur(PID)
    dosyalar = sorted(p.name for p in (tmp_path / "ig").iterdir())
    assert any(d.endswith("_fosil-nedir_short-1.mp4") for d in dosyalar)
    assert any(d.endswith("_fosil-nedir_short-1.txt") for d in dosyalar)
    assert len(m.ig_defter(PID).kayitlar()) == 3
    # Instagram bittikten sonra Short dosyası da yedeğe taşındı
    assert (kurulum["yedek"] / "fosil-nedir_short-1.mp4").exists()
    assert m.planla(PID, yz=False)["eklenen"] == 0


def test_elle_eslestirme_ve_yeniden_adlandirma(kurulum):
    m = kurulum["motor"]
    m.planla(PID, yz=False)
    dosya = str(kurulum["uzun"] / "video (1).mp4")
    yeni = m.elle_eslestir(PID, dosya, "tsunami-nasil-olusur", "uzun", yeniden_adlandir=True)
    assert yeni.endswith("tsunami-nasil-olusur.mp4")
    m.planla(PID, yz=False)
    assert any(i["kimlik"] == "youtube:tsunami-nasil-olusur:uzun" for i in m.kuyruk(PID)["isler"])
    assert m.kuyruk(PID)["eslesmeyenler"] == []


def test_onay_bekleyen_yuklenmez(kurulum):
    m, sahte = kurulum["motor"], kurulum["sahte"]
    profil = ayarlar.profil_yukle(PID)
    profil["onay"]["otomatik"] = False
    ayarlar.profil_kaydet(PID, profil)
    m.planla(PID, yz=False)
    m.bir_tur(PID)
    assert sahte.yuklenenler == []
    i = m.is_guncelle(PID, "youtube:fosil-nedir:uzun", {"meta": {"baslik": "Yeni başlık"}, "durum": "hazir"})
    assert i["meta"]["baslik"] == "Yeni başlık" and i["meta"]["kaynak"] == "elle düzenlendi"
    m.bir_tur(PID)
    assert [g["snippet"]["title"] for _, g in sahte.yuklenenler] == ["Yeni başlık"]


def test_saati_kacan_isler_konu_butunuyle_yeniden_planlanir(kurulum, monkeypatch):
    m, saat = kurulum["motor"], kurulum["saat"]
    m.planla(PID, yz=False)
    monkeypatch.setattr(youtube, "bagli_mi", lambda pid: False)  # bilgisayar/hesap yoktu
    saat["simdi"] = datetime(2026, 12, 7, 15, 0, tzinfo=timezone.utc)  # 18:00 İstanbul; 17:00 kaçtı
    m.bir_tur(PID)
    isler = {i["kimlik"]: i["slot"] for i in m.kuyruk(PID)["isler"]}
    # deprem zaten 8 Aralık'taydı; fosil konusu (uzun + short) bir sonraki boş güne kaydı
    assert isler["youtube:deprem-nasil-olur:uzun"] == "2026-12-08T14:00:00Z"
    assert isler["youtube:fosil-nedir:uzun"] == "2026-12-09T14:00:00Z"
    assert isler["youtube:fosil-nedir:short-1"] == "2026-12-09T16:00:00Z"


def test_ana_video_yuklenmeden_short_yuklenmez(kurulum):
    m, sahte = kurulum["motor"], kurulum["sahte"]
    m.planla(PID, yz=False)
    m.is_guncelle(PID, "youtube:fosil-nedir:uzun", {"durum": "onay_bekliyor"})
    m.bir_tur(PID)
    adlar = [ad for ad, _ in sahte.yuklenenler]
    assert "Fosil nedir.mp4" not in adlar
    assert "fosil-nedir_short-1.mp4" not in adlar and "fosil-nedir_sarki.mp4" not in adlar
    assert "deprem-nasil-olur_short-1.mp4" in adlar


def test_elle_ana_video_adresi(kurulum):
    m, sahte = kurulum["motor"], kurulum["sahte"]
    (kurulum["uzun"] / "Fosil nedir.mp4").unlink()  # uzun video daha önce elle yayınlanmış
    m.planla(PID, yz=False)
    m.is_guncelle(PID, "youtube:fosil-nedir:short-1", {"ana_url_elle": "https://www.youtube.com/watch?v=ELLE1234567"})
    m.bir_tur(PID)
    short = next(g for ad, g in sahte.yuklenenler if ad == "fosil-nedir_short-1.mp4")
    assert short["snippet"]["description"].startswith("▶ Tamamı: https://www.youtube.com/watch?v=ELLE1234567")


def test_elle_verilen_saat_kaydirilmaz_ve_hemen_yuklenir(kurulum):
    """Kullanıcı bir işin saatini elle 'şimdi'ye çekerse araç onu takvime geri kaydırmamalı; hemen yükleyip yayınlamalı."""
    m, sahte, saat = kurulum["motor"], kurulum["sahte"], kurulum["saat"]
    m.planla(PID, yz=False)
    simdi = saat["simdi"]
    m.is_guncelle(PID, "youtube:deprem-nasil-olur:uzun", {"slot": (simdi + timedelta(minutes=2)).isoformat().replace("+00:00", "Z")})
    m.bir_tur(PID)
    yuklenen = dict(sahte.yuklenenler)
    assert "deprem-nasil-olur.mp4" in yuklenen
    durum = yuklenen["deprem-nasil-olur.mp4"]["status"]
    assert durum["privacyStatus"] == "public" and "publishAt" not in durum


def test_elle_verilen_ileri_saat_korunur(kurulum):
    m, sahte, saat = kurulum["motor"], kurulum["sahte"], kurulum["saat"]
    m.planla(PID, yz=False)
    hedef = (saat["simdi"] + timedelta(hours=3)).isoformat().replace("+00:00", "Z")
    m.is_guncelle(PID, "youtube:fosil-nedir:uzun", {"slot": hedef})
    m.bir_tur(PID)
    yuklenen = dict(sahte.yuklenenler)
    assert yuklenen["Fosil nedir.mp4"]["status"]["publishAt"].startswith(hedef[:16])
