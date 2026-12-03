#!/usr/bin/env python3
"""Bölüm videolarını konu adıyla dışa aktarır (makaleci deposunda çalıştırılır).

    python3 tools/yayinci/disa_aktar.py <hedef_klasör> [--sadece <slug> ...] [--taslaklar-dahil]
                                       [--yan-dosya-yok] [--deneme]

Her bölüm için:
    <hedef>/<slug>.mp4                      (episodes/<id>/out/video.mp4)
    <hedef>/<slug>.json                     yan dosya: konu, tür, katalog bilgisi ve şablon metinler
    <hedef>/shorts/<slug>_short-1.mp4 ...   (episodes/<id>/out/shorts/)
    <hedef>/shorts/<slug>_short-1.json

Yan dosyadaki "bolum" alanı sayesinde video başka bir bilgisayara katalog olmadan taşınsa da
yayıncı başlık/açıklama/etiketleri katalogdakiyle aynı bilgilerden üretir. Yalnızca standart kütüphane.
"""
from __future__ import annotations

import argparse
import json
import shutil
import sys
from pathlib import Path

ARAC = Path(__file__).resolve().parent
DEPO = ARAC.parent.parent
sys.path.insert(0, str(ARAC))

import ayarlar  # noqa: E402
import metadata  # noqa: E402


def yan_dosya(bolum: dict, tur: str) -> dict:
    meta = metadata.uret(bolum, tur, ayarlar.MUMA_PROFIL, yz_kullan=False)
    kopya = {k: v for k, v in bolum.items() if k != "dosyalar"}
    return {
        "konu": bolum["slug"],
        "tur": tur,
        "baslik": meta["baslik"],
        "aciklama": meta["aciklama"],
        "etiketler": meta["etiketler"],
        "instagram": meta["instagram"],
        "bolum": kopya,
        "not": "Bu dosya disa_aktar.py ile üretildi. Yayıncı 'bolum' bilgisinden metinleri yeniden üretir.",
    }


def kopyala(kaynak: Path, hedef: Path, deneme: bool) -> bool:
    if hedef.exists() and hedef.stat().st_size == kaynak.stat().st_size:
        print(f"  zaten var: {hedef.name}")
        return False
    print(f"  {kaynak.relative_to(DEPO)} -> {hedef}")
    if not deneme:
        hedef.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(kaynak, hedef)
    return True


def main() -> int:
    ap = argparse.ArgumentParser(description="Bölüm videolarını <slug>.mp4 adıyla dışa aktarır.")
    ap.add_argument("hedef", help="Hedef klasör")
    ap.add_argument("--sadece", nargs="*", help="Yalnızca bu slug'lar")
    ap.add_argument("--taslaklar-dahil", action="store_true", help="yayinla=false bölümleri de aktar")
    ap.add_argument("--yan-dosya-yok", action="store_true", help=".json yan dosyalarını yazma")
    ap.add_argument("--deneme", action="store_true", help="Hiçbir şey kopyalama, yalnızca ne yapılacağını yaz")
    args = ap.parse_args()

    katalog = json.loads((ARAC / "katalog.json").read_text(encoding="utf-8"))
    hedef = Path(args.hedef).expanduser()
    sayi = 0
    for bolum in katalog["bolumler"]:
        slug = bolum["slug"]
        if args.sadece and slug not in args.sadece:
            continue
        if not bolum.get("yayinla", True) and not args.taslaklar_dahil:
            print(f"Atlandı (yayınlanmayacak): {slug}")
            continue
        out = DEPO / "episodes" / bolum["klasor"] / "out"
        print(f"#{bolum.get('bolumNo')} {slug}")
        isler = [(out / "video.mp4", hedef / f"{slug}.mp4", "uzun")]
        for tur in ("short-1", "short-2", "sarki"):
            isler.append((out / "shorts" / f"{slug}_{tur}.mp4", hedef / "shorts" / f"{slug}_{tur}.mp4", tur))
        for kaynak, hedef_dosya, tur in isler:
            if not kaynak.is_file():
                continue
            sayi += kopyala(kaynak, hedef_dosya, args.deneme)
            if not args.yan_dosya_yok:
                yan = hedef_dosya.with_suffix(".json")
                if not args.deneme:
                    yan.parent.mkdir(parents=True, exist_ok=True)
                    yan.write_text(json.dumps(yan_dosya(bolum, tur), ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(f"Bitti: {sayi} dosya {'kopyalanacaktı' if args.deneme else 'kopyalandı'}.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
