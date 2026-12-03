"""youtube.yukle: yeniden deneme ve kota hatası (Google istemcisi taklit edilir)."""
import json

import pytest
from googleapiclient.errors import HttpError

import ayarlar
import youtube


class Yanit(dict):
    def __init__(self, durum):
        super().__init__()
        self.status = durum
        self.reason = "x"


def http_hatasi(durum, neden=""):
    return HttpError(Yanit(durum), json.dumps({"error": {"errors": [{"reason": neden}]}}).encode())


class SahteIstek:
    def __init__(self, adimlar):
        self.adimlar = list(adimlar)

    def next_chunk(self):
        adim = self.adimlar.pop(0)
        if isinstance(adim, Exception):
            raise adim
        return adim


class Durum:
    def __init__(self, o):
        self.o = o

    def progress(self):
        return self.o


class SahteYT:
    def __init__(self, istek):
        self.istek = istek
        self.govde = None

    def videos(self):
        return self

    def insert(self, part, body, media_body, notifySubscribers):
        self.govde = body
        return self.istek


@pytest.fixture
def dosya(tmp_path):
    yol = tmp_path / "v.mp4"
    yol.write_bytes(b"0" * 1000)
    return yol


def test_ag_hatasinda_yeniden_dener(dosya):
    istek = SahteIstek([http_hatasi(503), ConnectionError("koptu"), (Durum(0.5), None), (None, {"id": "abc"})])
    beklemeler, ilerleme = [], []
    vid = youtube.yukle(SahteYT(istek), dosya, {"snippet": {}}, ilerleme.append, bekle=beklemeler.append)
    assert vid == "abc"
    assert len(beklemeler) == 2 and beklemeler[1] > beklemeler[0]
    assert ilerleme == [0.5, 1.0]


def test_kota_hatasi(dosya):
    istek = SahteIstek([http_hatasi(403, "quotaExceeded")])
    with pytest.raises(youtube.KotaHatasi):
        youtube.yukle(SahteYT(istek), dosya, {}, bekle=lambda s: None)


def test_cok_fazla_hata_vazgecer(dosya):
    istek = SahteIstek([http_hatasi(500)] * 20)
    with pytest.raises(youtube.YouTubeHatasi):
        youtube.yukle(SahteYT(istek), dosya, {}, bekle=lambda s: None)


def test_govde_publish_at_ve_kapsamlar():
    profil = ayarlar.MUMA_PROFIL
    g = youtube.govde_olustur({"baslik": "B", "aciklama": "A", "etiketler": ["x"]}, profil, "2026-12-07T14:00:00Z")
    assert g["status"]["privacyStatus"] == "private" and g["status"]["publishAt"] == "2026-12-07T14:00:00Z"
    assert g["status"]["selfDeclaredMadeForKids"] is False
    assert g["snippet"]["defaultAudioLanguage"] == "tr"
    g2 = youtube.govde_olustur({"baslik": "B", "aciklama": "A"}, profil, None)
    assert g2["status"]["privacyStatus"] == "public" and "publishAt" not in g2["status"]
    assert youtube.KAPSAM_YORUM in youtube.kapsamlar(profil)
    assert youtube.video_url("abc", short=True) == "https://youtube.com/shorts/abc"
