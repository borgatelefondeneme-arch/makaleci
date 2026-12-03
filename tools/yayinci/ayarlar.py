"""Ayarlar, profiller ve yerel veri dosyaları.

Tüm durum uygulamanın yanındaki `veri/` klasöründe tutulur (YAYINCI_VERI ortam değişkeniyle
değiştirilebilir; testler bunu kullanır):

    veri/ayarlar.json                    genel ayarlar (aktif profil, port...)
    veri/gunluk.log                      günlük (log); gizli anahtarlar yazılmaz
    veri/profiller/<profil>/profil.json  profil ayarları
    veri/profiller/<profil>/token.json   YouTube OAuth jetonu
    veri/profiller/<profil>/kuyruk.json  planlanmış işler
    veri/profiller/<profil>/yuklenenler.json            YouTube defteri
    veri/profiller/<profil>/instagram_yuklenenler.json  Instagram defteri
"""
from __future__ import annotations

import copy
import json
import logging
import os
import re
import tempfile
import threading
from logging.handlers import RotatingFileHandler
from pathlib import Path
from typing import Any

UYGULAMA_DIZINI = Path(__file__).resolve().parent
KILIT = threading.RLock()


def veri_dizini() -> Path:
    yol = Path(os.environ.get("YAYINCI_VERI") or (UYGULAMA_DIZINI / "veri"))
    yol.mkdir(parents=True, exist_ok=True)
    return yol


# ---------------------------------------------------------------- JSON yardımcıları

def json_oku(yol: Path, varsayilan: Any = None) -> Any:
    try:
        with open(yol, encoding="utf-8") as f:
            return json.load(f)
    except FileNotFoundError:
        return copy.deepcopy(varsayilan)
    except json.JSONDecodeError as e:
        logging.getLogger("yayinci").error("Bozuk JSON dosyası: %s (%s)", yol, e)
        return copy.deepcopy(varsayilan)


def json_yaz(yol: Path, veri: Any) -> None:
    """Dosyayı yarım yazılmış bırakmamak için önce geçici dosyaya yazar, sonra yer değiştirir."""
    yol = Path(yol)
    yol.parent.mkdir(parents=True, exist_ok=True)
    with KILIT:
        fd, gecici = tempfile.mkstemp(dir=yol.parent, prefix=yol.name, suffix=".tmp")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                json.dump(veri, f, ensure_ascii=False, indent=1)
            os.replace(gecici, yol)
        finally:
            if os.path.exists(gecici):
                os.remove(gecici)


def derin_birlestir(taban: dict, ust: dict) -> dict:
    sonuc = copy.deepcopy(taban)
    for k, v in (ust or {}).items():
        if isinstance(v, dict) and isinstance(sonuc.get(k), dict):
            sonuc[k] = derin_birlestir(sonuc[k], v)
        else:
            sonuc[k] = copy.deepcopy(v)
    return sonuc


# ---------------------------------------------------------------- varsayılanlar

def _her_gun(saatler: list[str]) -> dict:
    return {str(g): list(saatler) for g in range(7)}


GENEL_VARSAYILAN = {
    "aktif_profil": "muma-library",
    "port": 8765,
    "kontrol_araligi_sn": 60,
    "tarayici_ac": True,
}

# Yeni bir profil bu şablondan doğar. Gün anahtarları: "0" pazartesi ... "6" pazar.
PROFIL_VARSAYILAN: dict = {
    "ad": "Yeni profil",
    "acik": True,
    "dil": "tr",
    "saat_dilimi": "Europe/Istanbul",
    "kanal": {
        "ad": "",
        "tanim": "",
        "varsayilan_etiketler": [],
        "varsayilan_hashtagler": [],
        "abone_cagri": "Kanala abone ol, yeni videoları kaçırma!",
        "ana_video_satiri": "▶ Tamamı: {url}",
        "short_yorum_metni": "Bu konunun tamamı burada: {url}",
    },
    "meta_kaynagi": {"katalog_yolu": "", "yan_dosya": True},
    "klasorler": {"uzun": "", "shorts": "", "yedek": "", "yedek_islem": "tasi"},
    "youtube": {
        "client_secret": "",
        "yukleme_modu": "zamanli",  # "zamanli" (gizli + publishAt) ya da "hemen" (saati gelince herkese açık)
        "kategori": "27",
        "cocuklar_icin": False,
        "yapay_icerik": False,
        "dil": "tr",
        "ses_dili": "tr",
        "short_aciklamada_link": True,
        "short_yorum": True,
        "ileri_gun": 10,  # zamanlı modda en fazla kaç gün sonrasının videosu önceden yüklenir
    },
    "kota": {
        "gunluk_yukleme_kotasi": 100,
        "yukleme_birim": 1,
        "gunluk_en_fazla_yukleme": 6,
        "genel_kota": 10000,
    },
    "takvim": {
        "uzun": {
            "gunler": {"0": ["17:00"], "1": ["17:00"], "2": ["17:00"], "3": ["17:00"], "4": ["17:00"],
                       "5": ["10:30"], "6": ["10:30"]},
            "gunde_en_fazla": 1,
        },
        "shorts": {
            "mod": "uzundan_sonra",  # "uzundan_sonra" ya da "sabit_saat"
            "gecikme_saat": 2,
            "gunler": {"0": ["19:00"], "1": ["19:00"], "2": ["19:00"], "3": ["19:00"], "4": ["19:00"],
                       "5": ["12:30"], "6": ["12:30"]},
            "gunde_en_fazla": 1,
            "sira": ["short-1", "sarki", "short-2"],
            "kalanlari_kullan": True,
        },
        "instagram": {"gunler": _her_gun(["19:30"]), "gunde_en_fazla": 1},
    },
    "onay": {"otomatik": False},
    "yz": {
        "acik": True,
        "anahtar": "",
        "model": "meta-llama/llama-3.3-70b-instruct:free",
        "yedek_model": "openrouter/free",
        "zaman_asimi": 60,
    },
    "instagram": {
        "acik": False,
        "hesap_id": "",
        "erisim_anahtari": "",
        "graph_host": "graph.facebook.com",
        "api_surumu": "v23.0",
        "disa_aktar_klasoru": "",
    },
}

MUMA_PROFIL = derin_birlestir(PROFIL_VARSAYILAN, {
    "ad": "MuMa Library",
    "kanal": {
        "ad": "MuMa Library",
        "tanim": (
            "MuMa Library, 7-14 yaş çocuklar için Türkçe, eğlenceli ve öğretici animasyonlu bilim "
            "videoları yayınlayan bir kanaldır. Anlatıcı Muma adında sevimli bir robottur. Üslup "
            "merak uyandırıcı, sıcak ve neşelidir ama bilimsel terimleri doğru kullanır; abartı ve "
            "yanıltıcı vaat yoktur."
        ),
        "varsayilan_etiketler": ["bilim", "çocuklar için bilim", "eğitici video", "MuMa Library",
                                 "fen bilimleri", "bilim videoları", "çocuklar için eğitici video",
                                 "Türkçe bilim", "animasyon"],
        "varsayilan_hashtagler": ["bilim", "çocuklariçinbilim"],
        "abone_cagri": "🔔 MuMa Library'ye abone ol, yeni bilim videolarını kaçırma!",
        "short_yorum_metni": "Bu konunun tamamını Muma anlatıyor: {url}",
    },
    "meta_kaynagi": {"katalog_yolu": "katalog.json", "yan_dosya": True},
})


# ---------------------------------------------------------------- gizli alanlar

GIZLI_ALANLAR = [("yz", "anahtar"), ("instagram", "erisim_anahtari")]
MASKE_ONEKI = "••••"


def maskele(deger: str) -> str:
    if not deger:
        return ""
    return MASKE_ONEKI + deger[-4:] if len(deger) > 8 else MASKE_ONEKI


def arayuz_icin(profil: dict) -> dict:
    """Arayüze giden kopya: gizli değerler maskelenir."""
    kopya = copy.deepcopy(profil)
    for bolum, alan in GIZLI_ALANLAR:
        kopya[bolum][alan] = maskele(kopya[bolum].get(alan, ""))
    return kopya


def maskeyi_coz(yeni: dict, eski: dict) -> dict:
    """Arayüzden maskeli değer geri gelirse eski gizli değer korunur."""
    for bolum, alan in GIZLI_ALANLAR:
        deger = (yeni.get(bolum) or {}).get(alan)
        if isinstance(deger, str) and deger.startswith(MASKE_ONEKI):
            yeni.setdefault(bolum, {})[alan] = eski.get(bolum, {}).get(alan, "")
    return yeni


# ---------------------------------------------------------------- genel ayarlar ve profiller

def genel_yukle() -> dict:
    return derin_birlestir(GENEL_VARSAYILAN, json_oku(veri_dizini() / "ayarlar.json", {}))


def genel_kaydet(ayar: dict) -> None:
    json_yaz(veri_dizini() / "ayarlar.json", ayar)


def profil_dizini(profil_id: str) -> Path:
    if not re.fullmatch(r"[a-z0-9][a-z0-9-]{0,63}", profil_id or ""):
        raise ValueError(f"Geçersiz profil adı: {profil_id!r}")
    yol = veri_dizini() / "profiller" / profil_id
    yol.mkdir(parents=True, exist_ok=True)
    return yol


def profil_listesi() -> list[dict]:
    kok = veri_dizini() / "profiller"
    if not (kok / "muma-library" / "profil.json").exists():
        profil_kaydet("muma-library", MUMA_PROFIL)
    sonuc = []
    for d in sorted(kok.iterdir()):
        if (d / "profil.json").is_file():
            sonuc.append({"id": d.name, "ad": profil_yukle(d.name)["ad"]})
    return sonuc


def profil_yukle(profil_id: str) -> dict:
    yol = profil_dizini(profil_id) / "profil.json"
    taban = MUMA_PROFIL if profil_id == "muma-library" else PROFIL_VARSAYILAN
    return derin_birlestir(taban, json_oku(yol, {}))


def profil_kaydet(profil_id: str, profil: dict) -> None:
    json_yaz(profil_dizini(profil_id) / "profil.json", profil)


def profil_kimligi(ad: str) -> str:
    from katalog import normalize  # döngüsel içe aktarmayı önlemek için burada
    kimlik = normalize(ad)[:60] or "profil"
    mevcut = {p["id"] for p in profil_listesi()}
    aday, i = kimlik, 2
    while aday in mevcut:
        aday, i = f"{kimlik}-{i}", i + 1
    return aday


def profil_olustur(ad: str, kopyala: str | None = None) -> str:
    kimlik = profil_kimligi(ad)
    if kopyala:
        # Klasörler ve jeton kopyalanmaz; aynı Google projesi (client_secret) kullanılabilir.
        taban = copy.deepcopy(profil_yukle(kopyala))
        taban["klasorler"] = copy.deepcopy(PROFIL_VARSAYILAN["klasorler"])
    else:
        taban = copy.deepcopy(PROFIL_VARSAYILAN)
        taban["kanal"]["ad"] = ad
    taban["ad"] = ad
    profil_kaydet(kimlik, taban)
    return kimlik


def katalog_yolu(profil: dict) -> Path | None:
    yol = (profil.get("meta_kaynagi") or {}).get("katalog_yolu") or ""
    if not yol:
        return None
    p = Path(yol).expanduser()
    if not p.is_absolute():
        p = UYGULAMA_DIZINI / p
    return p


# ---------------------------------------------------------------- günlük (log)

_GIZLI_DESENLER = [
    re.compile(r"(access_token=)[^&\s\"']+", re.I),
    re.compile(r"(Bearer\s+)[A-Za-z0-9._\-]+", re.I),
    re.compile(r"(OAuth\s+)[A-Za-z0-9._\-]+"),
    re.compile(r"(\"?(?:refresh_token|client_secret|token)\"?\s*[:=]\s*\"?)[^\"\s,}]+", re.I),
    re.compile(r"(sk-or-[A-Za-z0-9-]{4})[A-Za-z0-9-]+"),
]
_bilinen_gizliler: set[str] = set()


def gizli_kaydet(deger: str) -> None:
    """Günlükte asla görünmemesi gereken bir değeri kaydeder."""
    if deger and len(deger) >= 6:
        _bilinen_gizliler.add(deger)


def sansurle(metin: str) -> str:
    for g in _bilinen_gizliler:
        metin = metin.replace(g, "***")
    for desen in _GIZLI_DESENLER:
        metin = desen.sub(lambda m: m.group(1) + "***", metin)
    return metin


class _SansurFiltresi(logging.Filter):
    def filter(self, kayit: logging.LogRecord) -> bool:
        try:
            mesaj = kayit.getMessage()
        except Exception:  # noqa: BLE001
            return True
        kayit.msg, kayit.args = sansurle(mesaj), ()
        return True


def gunluk_kur() -> logging.Logger:
    kayitci = logging.getLogger("yayinci")
    if getattr(kayitci, "_kuruldu", False):
        return kayitci
    kayitci.setLevel(logging.INFO)
    bicim = logging.Formatter("%(asctime)s %(levelname)s %(message)s", "%Y-%m-%d %H:%M:%S")
    dosya = RotatingFileHandler(veri_dizini() / "gunluk.log", maxBytes=2_000_000, backupCount=3, encoding="utf-8")
    dosya.setFormatter(bicim)
    dosya.addFilter(_SansurFiltresi())
    ekran = logging.StreamHandler()
    ekran.setFormatter(bicim)
    ekran.addFilter(_SansurFiltresi())
    kayitci.addHandler(dosya)
    kayitci.addHandler(ekran)
    kayitci._kuruldu = True  # type: ignore[attr-defined]
    return kayitci


def gizlileri_tani(profil: dict) -> None:
    for bolum, alan in GIZLI_ALANLAR:
        gizli_kaydet(profil.get(bolum, {}).get(alan, ""))
