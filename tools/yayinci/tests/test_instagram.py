"""Instagram Reels akışı (Graph API taklit edilir)."""
import pytest

import instagram
from conftest import SahteYanit


class SahteOturum:
    def __init__(self, durumlar):
        self.cagrilar = []
        self.durumlar = list(durumlar)

    def post(self, url, data=None, headers=None, timeout=None):
        self.cagrilar.append(("POST", url, headers))
        if url.endswith("/media"):
            return SahteYanit(200, {"id": "K1"})
        if "rupload.facebook.com" in url:
            return SahteYanit(200, {"success": True})
        if url.endswith("/media_publish"):
            return SahteYanit(200, {"id": "M1"})
        return SahteYanit(404, {})

    def get(self, url, params=None, timeout=None):
        self.cagrilar.append(("GET", url, params))
        return SahteYanit(200, {"status_code": self.durumlar.pop(0)})


def profil():
    return {"instagram": {"acik": True, "hesap_id": "178", "erisim_anahtari": "EAAtoken", "graph_host": "graph.facebook.com",
                          "api_surumu": "v23.0"}}


def test_reels_akisi(tmp_path):
    dosya = tmp_path / "r.mp4"
    dosya.write_bytes(b"1234")
    oturum = SahteOturum(["IN_PROGRESS", "FINISHED"])
    sonuc = instagram.reels_yayinla(profil(), dosya, "Metin", oturum=oturum, bekle=lambda s: None)
    assert sonuc == {"media_id": "M1", "konteyner_id": "K1"}
    yukleme = next(c for c in oturum.cagrilar if "rupload" in c[1])
    assert yukleme[1] == "https://rupload.facebook.com/ig-api-upload/v23.0/K1"
    assert yukleme[2]["Authorization"] == "OAuth EAAtoken" and yukleme[2]["file_size"] == "4"
    assert oturum.cagrilar[-1][1] == "https://graph.facebook.com/v23.0/178/media_publish"


def test_reels_islenemezse_acik_hata(tmp_path):
    dosya = tmp_path / "r.mp4"
    dosya.write_bytes(b"1234")
    with pytest.raises(instagram.InstagramHatasi, match="işleyemedi"):
        instagram.reels_yayinla(profil(), dosya, "Metin", oturum=SahteOturum(["ERROR"]), bekle=lambda s: None)


def test_elle_disa_aktar(tmp_path):
    dosya = tmp_path / "r.mp4"
    dosya.write_bytes(b"1234")
    yollar = instagram.elle_disa_aktar(dosya, "Merhaba #bilim", tmp_path / "ig", "2026-12-07_1930_a_short-1")
    assert (tmp_path / "ig" / "2026-12-07_1930_a_short-1.mp4").read_bytes() == b"1234"
    assert "Merhaba" in open(yollar["metin"], encoding="utf-8").read()
