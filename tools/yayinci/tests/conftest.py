"""Ortak test hazırlıkları. Hiçbir test ağa çıkmaz."""
import json
import sys
from pathlib import Path

import pytest

UYGULAMA = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(UYGULAMA))

GERCEK_KATALOG = UYGULAMA / "katalog.json"


@pytest.fixture(autouse=True)
def veri_dizini(tmp_path, monkeypatch):
    """Her test kendi geçici veri/ klasörünü kullanır."""
    yol = tmp_path / "veri"
    monkeypatch.setenv("YAYINCI_VERI", str(yol))
    return yol


@pytest.fixture
def katalog_verisi():
    return json.loads(GERCEK_KATALOG.read_text(encoding="utf-8"))


@pytest.fixture
def mini_katalog(tmp_path, katalog_verisi):
    """Gerçek katalogdan 3 bölüm (+ yayınlanmayan #1)."""
    secilen = {"gokyuzu-neden-mavi", "fosil-nedir", "deprem-nasil-olur", "tsunami-nasil-olusur"}
    veri = {"bolumler": [b for b in katalog_verisi["bolumler"] if b["slug"] in secilen]}
    yol = tmp_path / "katalog.json"
    yol.write_text(json.dumps(veri, ensure_ascii=False), encoding="utf-8")
    return yol


class SahteYanit:
    def __init__(self, durum, veri):
        self.status_code = durum
        self._veri = veri

    def json(self):
        return self._veri


def yz_yaniti(icerik: str, durum: int = 200) -> SahteYanit:
    return SahteYanit(durum, {"choices": [{"message": {"content": icerik}}]})
