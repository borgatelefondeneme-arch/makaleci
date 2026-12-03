#!/usr/bin/env python3
"""Depodaki bölümlerden yayıncı aracının kullandığı katalog.json dosyasını üretir.

Bu betik makaleci deposunun içinde çalıştırılır (kanal sahibinin bilgisayarında değil):

    python3 tools/yayinci/katalog_olustur.py

Okunan kaynaklar:
  episodes/*/03_script.json   -> bölüm no, başlık, açıklama, öğrendiklerimiz, sözlük, şarkı adı, tema
  episodes/*/out/yayin.md     -> "## Bölümler" zaman damgaları ve "## Kaynaklar" listesi
  episodes/*/05_voice.json    -> video süresi (durationSec ya da totalFrames/fps)
  tools/shorts/<id>.json      -> Shorts başlıkları (headline)
  episodes/*/out/video.mp4 ve out/shorts/*.mp4 (varsa) -> dosya boyutu + SHA-256 (yeniden adlandırılmış
                                                         dosyaları birebir tanımak için)

Yalnızca standart kütüphane kullanır.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import shutil
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

ARAC_DIZINI = Path(__file__).resolve().parent
DEPO = ARAC_DIZINI.parent.parent

# Taslak sesle (Piper) üretilen bölümler varsayılan olarak yayınlanmaz.
YAYINLANMAYACAK = {
    "gokyuzu-neden-mavi": "Taslak (Piper) sesle üretildi; ticari yayına uygun değil.",
}

# Konu başına elle seçilmiş anahtar kelimeler (etiket + hashtag) ve bir emoji.
# Sözlükteki terimler zaten otomatik eklenir; burası aramada kullanılan sade kelimeler içindir.
KONU = {
    "gokyuzu-neden-mavi": (["gökyüzü", "ışık", "renkler"], "🌤️"),
    "ay-neden-sekil-degistirir": (["ay", "ayın evreleri", "astronomi", "uzay"], "🌙"),
    "deprem-nasil-olur": (["deprem", "yer bilimi", "fay hattı", "deprem güvenliği"], "🌍"),
    "fosil-nedir": (["fosil", "dinozor", "paleontoloji", "taşlar"], "🦴"),
    "gokkusagi-nasil-olusur": (["gökkuşağı", "ışık", "renkler", "prizma"], "🌈"),
    "neden-uyuruz": (["uyku", "beyin", "biyolojik saat", "sağlıklı yaşam"], "😴"),
    "simsek-nasil-olusur": (["şimşek", "yıldırım", "elektrik", "fırtına"], "⚡"),
    "volkanlar-nasil-patlar": (["volkan", "yanardağ", "magma", "yer bilimi"], "🌋"),
    "arilar-neden-bu-kadar-onemli": (["arı", "arılar", "tozlaşma", "doğa"], "🐝"),
    "bitkiler-besinini-nasil-uretir": (["bitkiler", "fotosentez", "yaprak", "doğa"], "🌱"),
    "dinozorlar-neden-yok-oldu": (["dinozor", "dinozorlar", "asteroit", "tarih öncesi"], "🦖"),
    "dislerimiz-nasil-calisir": (["diş", "dişler", "diş sağlığı", "vücudumuz"], "🦷"),
    "kalbimiz-nasil-calisir": (["kalp", "dolaşım", "kan", "vücudumuz"], "❤️"),
    "kara-delik-nedir": (["kara delik", "uzay", "astronomi", "yıldızlar"], "🕳️"),
    "miknatislar-nasil-calisir": (["mıknatıs", "manyetizma", "pusula", "fizik"], "🧲"),
    "mikroplar-nedir": (["mikrop", "bakteri", "virüs", "hijyen"], "🦠"),
    "okyanusun-derinlerinde-ne-var": (["okyanus", "deniz canlıları", "derin deniz", "doğa"], "🐙"),
    "tirtil-nasil-kelebek-olur": (["kelebek", "tırtıl", "başkalaşım", "böcekler"], "🦋"),
    "ucaklar-nasil-ucar": (["uçak", "uçuş", "havacılık", "fizik"], "✈️"),
    "yagmur-nasil-yagar": (["yağmur", "su döngüsü", "hava durumu", "bulut"], "🌧️"),
    "yildizlar-neden-parlar": (["yıldız", "yıldızlar", "uzay", "astronomi"], "⭐"),
    "kar-taneleri-nasil-olusur": (["kar", "kar tanesi", "kış", "kristal"], "❄️"),
    "beynimiz-nasil-calisir": (["beyin", "nöron", "sinir sistemi", "vücudumuz"], "🧠"),
    "canlilar-nasil-isik-sacar": (["biyolüminesans", "ateşböceği", "ışık saçan canlılar", "doğa"], "✨"),
    "gunes-sistemi-nde-hangi-gezegenler-var": (["gezegenler", "güneş sistemi", "uzay", "astronomi"], "🪐"),
    "kemiklerimiz-neden-guclu": (["kemik", "iskelet", "vücudumuz", "sağlıklı büyüme"], "🦴"),
    "kulagimiz-nasil-duyar": (["kulak", "işitme", "ses", "vücudumuz"], "👂"),
    "midemiz-yemegi-nasil-sindirir": (["mide", "sindirim", "beslenme", "vücudumuz"], "🍎"),
    "ruzgar-nasil-olusur": (["rüzgar", "hava durumu", "hava basıncı", "atmosfer"], "🌬️"),
    "akcigerlerimiz-nasil-calisir": (["akciğer", "solunum", "nefes", "vücudumuz"], "🫁"),
    "gozumuz-nasil-gorur": (["göz", "görme", "ışık", "vücudumuz"], "👁️"),
    "kanimiz-ne-ise-yarar": (["kan", "kan hücreleri", "dolaşım", "vücudumuz"], "🩸"),
    "karincalar-nasil-birlikte-yasar": (["karınca", "karıncalar", "böcekler", "doğa"], "🐜"),
    "mevsimler-nasil-olusur": (["mevsimler", "dünya", "güneş", "astronomi"], "🍂"),
    "asilar-nasil-calisir": (["aşı", "bağışıklık", "sağlık", "mikroplar"], "💉"),
    "bobreklerimiz-ne-ise-yarar": (["böbrek", "boşaltım", "su içmek", "vücudumuz"], "💧"),
    "bulutlar-nasil-olusur": (["bulut", "bulutlar", "hava durumu", "su döngüsü"], "☁️"),
    "buzullar-nasil-hareket-eder": (["buzul", "buzullar", "buz", "yer bilimi"], "🧊"),
    "col-hayvanlari-nasil-hayatta-kalir": (["çöl", "çöl hayvanları", "deve", "doğa"], "🐪"),
    "derimiz-ne-ise-yarar": (["deri", "cilt", "güneş koruması", "vücudumuz"], "🧴"),
    "gelgit-nasil-olur": (["gelgit", "deniz", "ay", "okyanus"], "🌊"),
    "gunes-nasil-parlar": (["güneş", "yıldız", "uzay", "astronomi"], "☀️"),
    "kaslarimiz-nasil-calisir": (["kas", "kaslar", "hareket", "vücudumuz"], "💪"),
    "kutup-ayilari-nasil-isinir": (["kutup ayısı", "kutuplar", "hayvanlar", "doğa"], "🐻‍❄️"),
    "kuyruklu-yildizlar-neden-kuyruklu": (["kuyruklu yıldız", "uzay", "astronomi", "meteor"], "☄️"),
    "magaralar-nasil-olusur": (["mağara", "sarkıt", "dikit", "yer bilimi"], "⛰️"),
    "tsunami-nasil-olusur": (["tsunami", "dalga", "deprem güvenliği", "okyanus"], "🌊"),
    "yarasalar-karanlikta-nasil-yol-bulur": (["yarasa", "yarasalar", "ekolokasyon", "hayvanlar"], "🦇"),
}

KLASOR_DESENI = re.compile(r"^(\d{4}-\d{2}-\d{2})-(.+)$")


def bolum_ayikla(md: str, baslik: str) -> str:
    """yayin.md içinden '## <baslik>' bölümünün gövdesini döndürür."""
    m = re.search(rf"^## {re.escape(baslik)}\s*$(.*?)(?=^## |\Z)", md, re.M | re.S)
    return m.group(1).strip() if m else ""


def zaman_saniye(t: str) -> int:
    parca = [int(x) for x in t.split(":")]
    s = 0
    for p in parca:
        s = s * 60 + p
    return s


def bolumler_oku(md: str) -> list[dict]:
    govde = bolum_ayikla(md, "Bölümler")
    sonuc = []
    for satir in govde.splitlines():
        m = re.match(r"^\s*(\d{1,2}(?::\d{2}){1,2})\s+(.+?)\s*$", satir)
        if m:
            sonuc.append({"zaman": m.group(1), "saniye": zaman_saniye(m.group(1)), "baslik": m.group(2)})
    return sonuc


def kaynaklar_oku(md: str) -> list[dict]:
    govde = bolum_ayikla(md, "Kaynaklar")
    sonuc = []
    for satir in govde.splitlines():
        m = re.match(r"^\s*-\s*\*\*(.+?)\*\*\s*[—-]\s*\[(.+?)\]\((\S+?)\)", satir)
        if m:
            sonuc.append({"kurum": m.group(1).strip(), "baslik": m.group(2).strip(), "url": m.group(3).strip()})
    return sonuc


def sha256(yol: Path) -> str:
    h = hashlib.sha256()
    with open(yol, "rb") as f:
        for parca in iter(lambda: f.read(1024 * 1024), b""):
            h.update(parca)
    return h.hexdigest()


def ffprobe_sure(yol: Path) -> float | None:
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


def dosya_bilgisi(yol: Path, hash_hesapla: bool) -> dict | None:
    if not yol.is_file():
        return None
    bilgi = {"boyut": yol.stat().st_size}
    if hash_hesapla:
        bilgi["sha256"] = sha256(yol)
    return bilgi


def bolum_oku(klasor: Path, hash_hesapla: bool) -> dict | None:
    m = KLASOR_DESENI.match(klasor.name)
    betik_yolu = klasor / "03_script.json"
    if not m or not betik_yolu.is_file():
        return None
    tarih, slug = m.group(1), m.group(2)
    betik = json.loads(betik_yolu.read_text(encoding="utf-8"))
    md_yolu = klasor / "out" / "yayin.md"
    md = md_yolu.read_text(encoding="utf-8") if md_yolu.is_file() else ""

    sure = None
    ses_yolu = klasor / "05_voice.json"
    if ses_yolu.is_file():
        ses = json.loads(ses_yolu.read_text(encoding="utf-8"))
        sure = ses.get("durationSec")
        if sure is None and ses.get("totalFrames") and ses.get("fps"):
            sure = round(ses["totalFrames"] / ses["fps"], 2)

    sarki = betik.get("song") or {}
    anahtar, emoji = KONU.get(slug, ([], "🔬"))
    girdi = {
        "slug": slug,
        "klasor": klasor.name,
        "tarih": tarih,
        "bolumNo": betik.get("episodeNumber"),
        "soru": betik.get("videoTitle", "").strip(),
        "aciklama": (betik.get("description") or "").strip(),
        "ogrendiklerimiz": betik.get("takeaways") or [],
        "sozluk": [{"terim": g.get("term", ""), "anlam": g.get("meaning", "")} for g in (betik.get("glossary") or [])],
        "sarkiAdi": sarki.get("title"),
        "tema": (betik.get("theme") or {}).get("backdrop"),
        "sureSn": sure,
        "bolumler": bolumler_oku(md),
        "kaynaklar": kaynaklar_oku(md),
        "anahtarKelimeler": anahtar,
        "emoji": emoji,
        "yayinla": slug not in YAYINLANMAYACAK,
        "dosyalar": {},
        "shorts": {},
    }
    if slug in YAYINLANMAYACAK:
        girdi["yayinlamaNedeni"] = YAYINLANMAYACAK[slug]

    uzun = dosya_bilgisi(klasor / "out" / "video.mp4", hash_hesapla)
    if uzun:
        girdi["dosyalar"]["uzun"] = uzun

    # Shorts başlıkları (tools/shorts/<id>.json): sıra short-1, short-2, sarki
    plan_yolu = DEPO / "tools" / "shorts" / f"{klasor.name}.json"
    if plan_yolu.is_file():
        plan = json.loads(plan_yolu.read_text(encoding="utf-8"))
        sira = 0
        for parca in plan:
            if parca.get("song"):
                tur = "sarki"
            else:
                sira += 1
                tur = f"short-{sira}"
            girdi["shorts"][tur] = {"baslik": parca.get("headline", "").replace("*", "").strip()}
    shorts_dizini = klasor / "out" / "shorts"
    for tur in ("short-1", "short-2", "sarki"):
        yol = shorts_dizini / f"{slug}_{tur}.mp4"
        bilgi = dosya_bilgisi(yol, hash_hesapla)
        if bilgi:
            sure_s = ffprobe_sure(yol)
            if sure_s:
                bilgi["sureSn"] = sure_s
            girdi["shorts"].setdefault(tur, {})
            girdi["dosyalar"][tur] = bilgi
    return girdi


def main() -> int:
    ap = argparse.ArgumentParser(description="episodes/ klasöründen katalog.json üretir.")
    ap.add_argument("--hashsiz", action="store_true", help="Videoların SHA-256 değerini hesaplama (hızlı).")
    ap.add_argument("--cikti", default=str(ARAC_DIZINI / "katalog.json"))
    args = ap.parse_args()

    bolumler = []
    for klasor in sorted((DEPO / "episodes").iterdir()):
        if klasor.is_dir():
            girdi = bolum_oku(klasor, hash_hesapla=not args.hashsiz)
            if girdi:
                bolumler.append(girdi)
    bolumler.sort(key=lambda b: (b["bolumNo"] or 0, b["slug"]))
    eksik = [b["slug"] for b in bolumler if b["slug"] not in KONU]
    if eksik:
        print("Uyarı: KONU sözlüğünde anahtar kelimesi olmayan bölümler:", ", ".join(eksik), file=sys.stderr)
    katalog = {
        "olusturuldu": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "kanal": "MuMa Library",
        "bolumler": bolumler,
    }
    Path(args.cikti).write_text(json.dumps(katalog, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(f"{len(bolumler)} bölüm yazıldı -> {args.cikti}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
