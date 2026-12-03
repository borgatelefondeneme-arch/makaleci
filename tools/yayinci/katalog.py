"""Video dosyalarını bölüm bilgileriyle eşleştirme.

Eşleştirme sırası (ilk tutan kazanır):
  1. Yan dosya (`<video>.json` / `<video>.txt`) içinde "konu" alanı
  2. Elle yapılmış eşleştirme (arayüzde seçilen)
  3. Normalize edilmiş dosya adı = slug ya da normalize edilmiş soru ("Tsunami nasıl oluşur?.mp4")
  4. Dosya adının içinde bilinen bir slug geçiyor ("2026-11-18-tsunami-nasil-olusur.mp4")
  5. Dosya boyutu + SHA-256 katalogdaki dosyayla aynı (yeniden adlandırılmış "video (1).mp4")
  6. Benzer ad (difflib oranı): eşik üstü otomatik, altı yalnızca öneri
  7. Süre (ffprobe varsa): yalnızca öneri
"""
from __future__ import annotations

import difflib
import hashlib
import json
import os
import re
import shutil
import subprocess
import unicodedata
from dataclasses import dataclass, field, asdict
from pathlib import Path

VIDEO_UZANTILARI = {".mp4", ".mov", ".m4v", ".webm", ".mkv"}
TURLER = ("uzun", "short-1", "short-2", "sarki", "short")
OTOMATIK_ESIK = 0.88   # bu oranın üstündeki benzer adlar otomatik eşleşir
ONERI_ESIK = 0.60      # bu oranın üstü arayüzde öneri olarak gösterilir
SURE_TOLERANS = 0.35   # saniye

_TR = str.maketrans({"ç": "c", "ğ": "g", "ı": "i", "ö": "o", "ş": "s", "ü": "u",
                     "â": "a", "î": "i", "û": "u", "İ": "i", "I": "i"})


def normalize(metin: str) -> str:
    """'Tsunami nasıl oluşur?' -> 'tsunami-nasil-olusur'."""
    metin = (metin or "").translate(_TR).lower().translate(_TR)
    metin = unicodedata.normalize("NFKD", metin)
    metin = "".join(c for c in metin if not unicodedata.combining(c))
    metin = re.sub(r"[^a-z0-9]+", "-", metin)
    return metin.strip("-")


_TUR_DESENLERI = [
    (re.compile(r"^(.*?)-?(?:short|kisa)-?([12])$"), lambda m: f"short-{m.group(2)}"),
    (re.compile(r"^(.*?)-?sarki(?:-short)?$"), lambda m: "sarki"),
    (re.compile(r"^(.*?)-?(?:shorts?|kisa)$"), lambda m: "short"),
]


def tur_ayir(kok: str) -> tuple[str, str | None]:
    """'tsunami-nasil-olusur-short-1' -> ('tsunami-nasil-olusur', 'short-1')."""
    for desen, tur in _TUR_DESENLERI:
        m = desen.match(kok)
        if m and m.group(1):
            return m.group(1).strip("-"), tur(m)
    return kok, None


def dosya_koku(yol: Path) -> str:
    ad = re.sub(r"\s*\(\d+\)\s*$", "", Path(yol).stem)  # "video (1)" -> "video"
    return normalize(ad)


# ---------------------------------------------------------------- yardımcılar

def sha256(yol: Path) -> str:
    h = hashlib.sha256()
    with open(yol, "rb") as f:
        for parca in iter(lambda: f.read(1024 * 1024), b""):
            h.update(parca)
    return h.hexdigest()


class HashOnbellek:
    """Aynı dosyanın özetini her taramada yeniden hesaplamamak için (yol, boyut, değişme zamanı) önbelleği."""

    def __init__(self, yol: Path | None = None):
        self.yol = yol
        self.veri: dict = {}
        if yol and yol.is_file():
            try:
                self.veri = json.loads(yol.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
                self.veri = {}
        self.degisti = False

    def al(self, dosya: Path) -> str:
        st = dosya.stat()
        anahtar = f"{dosya.resolve()}|{st.st_size}|{int(st.st_mtime)}"
        if anahtar not in self.veri:
            self.veri[anahtar] = sha256(dosya)
            self.degisti = True
        return self.veri[anahtar]

    def kaydet(self) -> None:
        if self.yol and self.degisti:
            from ayarlar import json_yaz
            json_yaz(self.yol, self.veri)
            self.degisti = False


def ffprobe_sure(yol: Path) -> float | None:
    """ffprobe yoksa ya da okuyamazsa None döner (araç yine çalışır)."""
    if not shutil.which("ffprobe"):
        return None
    try:
        cikti = subprocess.run(
            ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(yol)],
            capture_output=True, text=True, timeout=60,
        ).stdout.strip()
        return round(float(cikti), 2)
    except (ValueError, subprocess.SubprocessError, OSError):
        return None


def yan_dosya_oku(video: Path) -> dict | None:
    """`<video>.json` ya da `<video>.txt` varsa okur.

    JSON alanları (Türkçe ya da İngilizce): baslik/title, aciklama/description, etiketler/tags,
    hashtagler/hashtags, konu/slug, tur/type, instagram.
    "bolum" alanı varsa (disa_aktar.py yazar) bu, katalogdaki bölüm bilgisinin kopyasıdır: metinler
    yine şablon + yapay zekâ ile üretilir, yan dosyadaki hazır metinler yalnızca bilgi içindir.
    TXT biçimi: ilk satır başlık; "Etiketler:" ile başlayan satır virgüllü etiketler;
    "Hashtagler:" satırı; geri kalanı açıklama.
    """
    for aday in (video.with_suffix(".json"), Path(str(video) + ".json")):
        if aday.is_file():
            try:
                ham = json.loads(aday.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
                return None
            if not isinstance(ham, dict):
                return None
            al = lambda *ks: next((ham[k] for k in ks if ham.get(k) not in (None, "")), None)  # noqa: E731
            etiketler = al("etiketler", "tags") or []
            if isinstance(etiketler, str):
                etiketler = [e.strip() for e in etiketler.split(",") if e.strip()]
            hashtagler = al("hashtagler", "hashtags") or []
            if isinstance(hashtagler, str):
                hashtagler = [h.strip().lstrip("#") for h in re.split(r"[\s,]+", hashtagler) if h.strip()]
            return {
                "baslik": al("baslik", "title"),
                "aciklama": al("aciklama", "description"),
                "etiketler": etiketler,
                "hashtagler": hashtagler,
                "konu": al("konu", "slug"),
                "tur": al("tur", "type"),
                "instagram": al("instagram", "instagram_aciklama"),
                "bolum": ham.get("bolum") if isinstance(ham.get("bolum"), dict) else None,
                "kaynak_dosya": aday.name,
            }
    for aday in (video.with_suffix(".txt"), Path(str(video) + ".txt")):
        if aday.is_file():
            try:
                satirlar = aday.read_text(encoding="utf-8").splitlines()
            except OSError:
                return None
            if not satirlar:
                return None
            baslik, etiketler, hashtagler, govde = satirlar[0].strip(), [], [], []
            for s in satirlar[1:]:
                kucuk = s.strip().lower()
                if kucuk.startswith(("etiketler:", "tags:")):
                    etiketler = [e.strip() for e in s.split(":", 1)[1].split(",") if e.strip()]
                elif kucuk.startswith(("hashtagler:", "hashtags:")):
                    hashtagler = [h.lstrip("#") for h in re.split(r"[\s,]+", s.split(":", 1)[1]) if h.strip()]
                else:
                    govde.append(s)
            return {"baslik": baslik or None, "aciklama": "\n".join(govde).strip() or None,
                    "etiketler": etiketler, "hashtagler": hashtagler, "konu": None, "tur": None,
                    "instagram": None, "kaynak_dosya": aday.name}
    return None


# ---------------------------------------------------------------- katalog

class Katalog:
    def __init__(self, veri: dict | None = None):
        self.veri = veri or {"bolumler": []}
        self.bolumler: list[dict] = self.veri.get("bolumler", [])
        self.slug_ile = {b["slug"]: b for b in self.bolumler}
        self.ad_ile: dict[str, dict] = {}
        for b in self.bolumler:
            self.ad_ile[b["slug"]] = b
            if b.get("soru"):
                self.ad_ile.setdefault(normalize(b["soru"]), b)
            if b.get("klasor"):
                self.ad_ile.setdefault(b["klasor"], b)

    @classmethod
    def yukle(cls, yol: Path | None) -> "Katalog":
        if not yol or not Path(yol).is_file():
            return cls()
        return cls(json.loads(Path(yol).read_text(encoding="utf-8")))

    def __bool__(self) -> bool:
        return bool(self.bolumler)

    def bolum(self, slug: str | None) -> dict | None:
        return self.slug_ile.get(slug or "")

    def sira(self, slug: str) -> tuple:
        b = self.bolum(slug)
        return (0, b.get("bolumNo") or 0, slug) if b else (1, 0, slug)

    def secenekler(self) -> list[dict]:
        return [{"slug": b["slug"], "ad": f"#{b.get('bolumNo')} {b.get('soru')}", "yayinla": b.get("yayinla", True)}
                for b in self.bolumler]


@dataclass
class Eslesme:
    dosya: str
    klasor_turu: str              # "uzun" ya da "shorts" (hangi klasörde bulundu)
    anahtar: str | None = None    # konu anahtarı (katalog slug'ı ya da normalize dosya adı)
    tur: str | None = None
    guven: str = "yok"            # kesin | yuksek | oneri | yok
    yontem: str = ""
    katalogda: bool = False
    oneriler: list = field(default_factory=list)  # [{"slug","puan","neden"}]
    yan_dosya: dict | None = None
    sha256: str | None = None
    boyut: int = 0

    def sozluk(self) -> dict:
        return asdict(self)


def _tur_belirle(klasor_turu: str, ek_tur: str | None) -> str:
    if ek_tur:
        return ek_tur
    return "uzun" if klasor_turu == "uzun" else "short"


def eslestir(dosya: Path, klasor_turu: str, katalog: Katalog, elle: dict | None = None,
             hash_al=None, sure_al=ffprobe_sure, yan_dosya_kullan: bool = True) -> Eslesme:
    """Tek bir dosyayı katalogla eşleştirir. Katalog boşsa dosya adı konu anahtarı olur."""
    dosya = Path(dosya)
    boyut = dosya.stat().st_size if dosya.exists() else 0
    e = Eslesme(dosya=str(dosya), klasor_turu=klasor_turu, boyut=boyut)
    kok, ek_tur = tur_ayir(dosya_koku(dosya))
    e.tur = _tur_belirle(klasor_turu, ek_tur)

    yan = yan_dosya_oku(dosya) if yan_dosya_kullan else None
    e.yan_dosya = yan
    if yan and yan.get("tur") in TURLER:
        e.tur = yan["tur"]

    def bitir(anahtar: str, guven: str, yontem: str) -> Eslesme:
        e.anahtar, e.guven, e.yontem = anahtar, guven, yontem
        e.katalogda = katalog.bolum(anahtar) is not None
        return e

    # 1. yan dosyadaki konu
    if yan and yan.get("konu"):
        konu = normalize(str(yan["konu"]))
        b = katalog.ad_ile.get(konu)
        return bitir(b["slug"] if b else konu, "kesin", "yan dosya")

    # 2. elle eşleştirme (yol ya da özet ile)
    elle = elle or {}
    kayit = elle.get(str(dosya))
    if not kayit and hash_al and elle:
        ozet = e.sha256 = e.sha256 or hash_al(dosya)
        kayit = elle.get(f"sha256:{ozet}")
    if kayit:
        e.tur = kayit.get("tur") or e.tur
        return bitir(kayit["anahtar"], "kesin", "elle")

    if not katalog:
        # Katalog yok: konu anahtarı dosya adından gelir (genel kullanım).
        return bitir(kok or dosya_koku(dosya) or "video", "kesin", "dosya adı")

    # 3. tam ad eşleşmesi (slug ya da soru)
    if kok in katalog.ad_ile:
        return bitir(katalog.ad_ile[kok]["slug"], "kesin", "dosya adı")

    # 4. dosya adı bilinen bir slug'ı içeriyor (en uzun slug önce)
    for slug in sorted(katalog.slug_ile, key=len, reverse=True):
        if re.search(rf"(^|-){re.escape(slug)}(-|$)", kok):
            return bitir(slug, "kesin", "dosya adında konu")

    # 5. boyut + özet katalogdaki dosyayla aynı
    if hash_al:
        for b in katalog.bolumler:
            for tur, bilgi in (b.get("dosyalar") or {}).items():
                if bilgi.get("boyut") == boyut and bilgi.get("sha256"):
                    e.sha256 = e.sha256 or hash_al(dosya)
                    if e.sha256 == bilgi["sha256"]:
                        e.tur = tur
                        return bitir(b["slug"], "kesin", "aynı dosya (özet)")

    # 6. benzer ad
    puanlar: dict[str, float] = {}
    for ad, b in katalog.ad_ile.items():
        oran = difflib.SequenceMatcher(None, kok, ad).ratio()
        puanlar[b["slug"]] = max(puanlar.get(b["slug"], 0.0), oran)
    sirali = sorted(puanlar.items(), key=lambda x: -x[1])
    if sirali and sirali[0][1] >= OTOMATIK_ESIK and (len(sirali) == 1 or sirali[0][1] - sirali[1][1] >= 0.05):
        return bitir(sirali[0][0], "yuksek", f"benzer ad (%{round(sirali[0][1] * 100)})")
    for slug, oran in sirali[:3]:
        if oran >= ONERI_ESIK:
            e.oneriler.append({"slug": slug, "puan": round(oran, 2), "neden": f"benzer ad (%{round(oran * 100)})"})

    # 7. süre önerisi
    sure = sure_al(dosya) if sure_al else None
    if sure:
        for b in katalog.bolumler:
            hedefler = []
            if e.tur == "uzun" and b.get("sureSn"):
                hedefler.append(("uzun", b["sureSn"]))
            for tur, bilgi in (b.get("dosyalar") or {}).items():
                if tur != "uzun" and bilgi.get("sureSn") and e.tur != "uzun":
                    hedefler.append((tur, bilgi["sureSn"]))
            for tur, hedef in hedefler:
                if abs(hedef - sure) <= SURE_TOLERANS and all(o["slug"] != b["slug"] for o in e.oneriler):
                    e.oneriler.insert(0, {"slug": b["slug"], "puan": 1.0, "tur": tur,
                                          "neden": f"süre aynı ({sure:.1f} sn)"})
    return e


def dosyalari_bul(klasor: str | Path) -> list[Path]:
    if not klasor:
        return []
    k = Path(klasor).expanduser()
    if not k.is_dir():
        return []
    return sorted((p for p in k.iterdir() if p.is_file() and p.suffix.lower() in VIDEO_UZANTILARI
                   and not p.name.startswith(".")), key=lambda p: p.name.lower())


def yeniden_adlandir(dosya: Path, slug: str, tur: str) -> Path:
    """Dosyayı konu adıyla yeniden adlandırır: uzun -> <slug>.mp4, Short -> <slug>_<tur>.mp4.
    Yan dosyalar (.json/.txt) da birlikte taşınır."""
    dosya = Path(dosya)
    ek = "" if tur in ("uzun", None) else f"_{tur}"
    hedef = dosya.with_name(f"{slug}{ek}{dosya.suffix.lower()}")
    if hedef.exists() and hedef.resolve() != dosya.resolve():
        raise FileExistsError(f"Bu adla bir dosya zaten var: {hedef.name}")
    os.replace(dosya, hedef)
    for uz in (".json", ".txt"):
        yan = dosya.with_suffix(uz)
        if yan.is_file():
            os.replace(yan, hedef.with_suffix(uz))
    return hedef
