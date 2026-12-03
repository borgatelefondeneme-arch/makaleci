#!/usr/bin/env python3
"""Yayıncı — giriş noktası.

    python yayinci.py                 arayüzü açar ve arka planda zamanı gelenleri yükler
    python yayinci.py --bir-kez       arayüzsüz tek tur: (isteğe bağlı) planla + zamanı gelenleri yükle, çık
    python yayinci.py --bir-kez --planla   önce klasörleri tarayıp yeni videoları kuyruğa ekler
"""
from __future__ import annotations

import argparse
import sys
import threading
import webbrowser

import ayarlar
from motor import Motor


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="YouTube / Instagram otomatik yayın aracı")
    ap.add_argument("--bir-kez", action="store_true", help="Arayüzsüz tek tur çalış ve çık (Görev Zamanlayıcı / cron için)")
    ap.add_argument("--planla", action="store_true", help="--bir-kez ile: önce klasörleri tara ve kuyruğu doldur")
    ap.add_argument("--profil", help="Yalnızca bu profili çalıştır (varsayılan: hepsi)")
    ap.add_argument("--port", type=int, help="Arayüz portu (varsayılan 8765)")
    ap.add_argument("--tarayici-acma", action="store_true", help="Tarayıcıyı kendiliğinden açma")
    args = ap.parse_args(argv)

    gunluk = ayarlar.gunluk_kur()
    motor = Motor()
    profiller = [p["id"] for p in ayarlar.profil_listesi()]
    if args.profil:
        if args.profil not in profiller:
            print(f"Profil bulunamadı: {args.profil}. Var olanlar: {', '.join(profiller)}", file=sys.stderr)
            return 2
        profiller = [args.profil]

    if args.bir_kez:
        hata = 0
        for pid in profiller:
            if not ayarlar.profil_yukle(pid).get("acik", True) and not args.profil:
                continue
            try:
                if args.planla:
                    gunluk.info("[%s] Planlama: %s", pid, motor.planla(pid))
                gunluk.info("[%s] Tur bitti: %s", pid, motor.bir_tur(pid))
            except Exception as e:  # noqa: BLE001
                gunluk.exception("[%s] Hata: %s", pid, e)
                hata = 1
        return hata

    genel = ayarlar.genel_yukle()
    port = args.port or int(genel.get("port", 8765))
    from web import create_app  # Flask yalnızca arayüz için gerekli

    app = create_app(motor)
    threading.Thread(target=motor.dongu, args=(int(genel.get("kontrol_araligi_sn", 60)),), daemon=True).start()
    adres = f"http://127.0.0.1:{port}/"
    gunluk.info("Arayüz: %s (kapatmak için bu pencerede Ctrl+C)", adres)
    if genel.get("tarayici_ac", True) and not args.tarayici_acma:
        threading.Timer(1.2, lambda: webbrowser.open(adres)).start()
    try:
        app.run(host="127.0.0.1", port=port, debug=False, use_reloader=False, threaded=True)
    except OSError as e:
        print(f"Port {port} kullanılamadı ({e}). Uygulama zaten açık olabilir: {adres}", file=sys.stderr)
        return 1
    finally:
        motor.durdur.set()
    return 0


if __name__ == "__main__":
    sys.exit(main())
