"""Yerel web arayüzü (yalnızca http://127.0.0.1 üzerinden erişilir)."""
from __future__ import annotations

import threading
from collections import deque
from datetime import datetime, timezone
from zoneinfo import ZoneInfo
from pathlib import Path

from flask import Flask, abort, jsonify, request, send_from_directory

import ayarlar
import katalog as kat
import metadata
import youtube
import zamanlayici as zm
from motor import Motor

GUNLER = ["Pzt", "Sal", "Çar", "Per", "Cum", "Cmt", "Paz"]
IZINLI_HOSTLAR = {"127.0.0.1", "localhost"}


def yerel_metin(iso_metin: str | None, tz) -> tuple[str, str]:
    dt = zm.iso_oku(iso_metin)
    if not dt:
        return "", ""
    y = dt.astimezone(tz)
    return f"{GUNLER[y.weekday()]} {y:%d.%m.%Y %H:%M}", y.strftime("%Y-%m-%dT%H:%M")


def create_app(motor: Motor | None = None) -> Flask:
    motor = motor or Motor()
    app = Flask(__name__, static_folder=None)
    app.config["JSON_AS_ASCII"] = False
    app.json.ensure_ascii = False  # type: ignore[attr-defined]
    baglanti: dict[str, dict] = {}

    @app.before_request
    def guvenlik():
        # DNS yeniden bağlama ve başka sitelerden gelen isteklere karşı basit önlemler.
        host = (request.host or "").rsplit(":", 1)[0].strip("[]")
        if host not in IZINLI_HOSTLAR:
            abort(403)
        if request.method == "POST" and request.headers.get("X-Yayinci") != "1":
            abort(403)

    def pid() -> str:
        p = request.args.get("profil") or (request.get_json(silent=True) or {}).get("profil")
        return p or ayarlar.genel_yukle()["aktif_profil"]

    @app.get("/")
    def ana_sayfa():
        return send_from_directory(Path(__file__).parent / "arayuz", "index.html")

    # ---------------------------------------------------------------- profiller ve ayarlar
    @app.get("/api/profiller")
    def profiller():
        liste = ayarlar.profil_listesi()
        aktif = ayarlar.genel_yukle()["aktif_profil"]
        if aktif not in {p["id"] for p in liste}:
            aktif = liste[0]["id"]
        return jsonify({"profiller": liste, "aktif": aktif})

    @app.post("/api/profil")
    def profil_olustur():
        veri = request.get_json(force=True)
        ad = (veri.get("ad") or "").strip()
        if not ad:
            return jsonify({"hata": "Profil adı boş olamaz."}), 400
        kimlik = ayarlar.profil_olustur(ad, kopyala=veri.get("kopyala") or None)
        genel = ayarlar.genel_yukle()
        genel["aktif_profil"] = kimlik
        ayarlar.genel_kaydet(genel)
        return jsonify({"id": kimlik})

    @app.post("/api/profil/aktif")
    def profil_aktif():
        genel = ayarlar.genel_yukle()
        genel["aktif_profil"] = pid()
        ayarlar.genel_kaydet(genel)
        return jsonify({"tamam": True})

    @app.get("/api/ayarlar")
    def ayar_oku():
        p = pid()
        profil = ayarlar.profil_yukle(p)
        katalog = motor.katalog(profil)
        return jsonify({
            "profil": ayarlar.arayuz_icin(profil),
            "katalog": {"yol": str(ayarlar.katalog_yolu(profil) or ""), "bolum_sayisi": len(katalog.bolumler),
                        "secenekler": katalog.secenekler()},
            "youtube": {"bagli": youtube.bagli_mi(p), "hesap": ayarlar.json_oku(motor.dizin(p) / "hesap.json", {}),
                        "eksik_kapsam": [k for k in youtube.kapsamlar(profil)
                                         if youtube.bagli_mi(p) and k not in youtube.verilen_kapsamlar(p)]},
        })

    @app.post("/api/ayarlar")
    def ayar_kaydet():
        veri = request.get_json(force=True)
        p = pid()
        eski = ayarlar.profil_yukle(p)
        yeni = ayarlar.derin_birlestir(eski, ayarlar.maskeyi_coz(veri.get("ayarlar") or {}, eski))
        # Yapıştırılan yollardaki tırnakları ve boşlukları temizle ("C:\\Videolar" -> C:\\Videolar)
        for bolum, alan in (("klasorler", "uzun"), ("klasorler", "shorts"), ("klasorler", "yedek"),
                            ("youtube", "client_secret"), ("instagram", "disa_aktar_klasoru"),
                            ("meta_kaynagi", "katalog_yolu")):
            deger = yeni.get(bolum, {}).get(alan)
            if isinstance(deger, str):
                yeni[bolum][alan] = deger.strip().strip('"').strip("'").strip()
        hatalar = []
        for plan in ("uzun", "shorts", "instagram"):
            for gun, saatler in (yeni["takvim"][plan].get("gunler") or {}).items():
                for s in saatler:
                    if zm.saat_ayristir(s) is None:
                        hatalar.append(f"{plan}: '{s}' geçerli bir saat değil (ör. 17:00)")
        try:
            ZoneInfo(yeni.get("saat_dilimi") or "Europe/Istanbul")
        except Exception:  # noqa: BLE001
            hatalar.append("Saat dilimi tanınmadı (ör. Europe/Istanbul)")
        if hatalar:
            return jsonify({"hata": "; ".join(hatalar)}), 400
        ayarlar.profil_kaydet(p, yeni)
        ayarlar.gizlileri_tani(yeni)
        return jsonify({"tamam": True})

    @app.get("/api/klasor_kontrol")
    def klasor_kontrol():
        yol = request.args.get("yol", "")
        k = Path(yol).expanduser()
        if not yol or not k.is_dir():
            return jsonify({"var": False, "mesaj": "Klasör bulunamadı."})
        return jsonify({"var": True, "mesaj": f"Klasörde {len(kat.dosyalari_bul(k))} video var."})

    # ---------------------------------------------------------------- YouTube bağlantısı
    @app.post("/api/youtube/baglan")
    def yt_baglan():
        p = pid()
        if baglanti.get(p, {}).get("durum") == "bekliyor":
            return jsonify({"durum": "bekliyor"})
        baglanti[p] = {"durum": "bekliyor", "mesaj": "Tarayıcıda açılan Google sayfasında izin verin..."}

        def calistir():
            try:
                ad = youtube.hesap_bagla(p, ayarlar.profil_yukle(p))
                ayarlar.json_yaz(motor.dizin(p) / "hesap.json", {"ad": ad, "zaman": datetime.now().isoformat()})
                baglanti[p] = {"durum": "tamam", "mesaj": f"Bağlandı: {ad or 'YouTube hesabı'}"}
                ayarlar.gunluk_kur().info("[%s] YouTube hesabı bağlandı: %s", p, ad)
            except Exception as e:  # noqa: BLE001
                baglanti[p] = {"durum": "hata", "mesaj": str(e)}
                ayarlar.gunluk_kur().error("[%s] YouTube bağlantı hatası: %s", p, e)

        threading.Thread(target=calistir, daemon=True).start()
        return jsonify(baglanti[p])

    @app.get("/api/youtube/durum")
    def yt_durum():
        return jsonify(baglanti.get(pid(), {"durum": "yok"}))

    @app.post("/api/baglanti_testi")
    def baglanti_testi():
        """Ayarlar sayfasındaki 'test et' düğmeleri: YouTube ve OpenRouter gerçekten çalışıyor mu?"""
        hedef = (request.get_json(force=True) or {}).get("hedef")
        p = pid()
        profil = ayarlar.profil_yukle(p)
        if hedef == "youtube":
            if not youtube.bagli_mi(p):
                return jsonify({"ok": False, "mesaj": "YouTube hesabı bağlı değil. “YouTube hesabını bağla”ya basın."})
            try:
                yt = youtube.servis(p)
                r = yt.channels().list(part="snippet,statistics", mine=True).execute()
                kanallar = r.get("items") or []
                if not kanallar:
                    return jsonify({"ok": False, "mesaj": "Bağlantı var ama bu Google hesabında YouTube kanalı bulunamadı. "
                                    "Bağlanırken kanalın olduğu hesabı (marka hesabıysa kanalı) seçin."})
                k = kanallar[0]
                abone = k.get("statistics", {}).get("subscriberCount")
                return jsonify({"ok": True, "mesaj": f"YouTube çalışıyor ✓ Kanal: {k['snippet']['title']}"
                                + (f" ({abone} abone)" if abone else "")})
            except Exception as e:  # noqa: BLE001
                return jsonify({"ok": False, "mesaj": "YouTube'a ulaşılamadı: " + ayarlar.sansurle(str(e))[:300]
                                + " — Hesabı yeniden bağlamayı deneyin."})
        if hedef == "openrouter":
            yz = profil.get("yz") or {}
            anahtar = yz.get("anahtar") or ""
            if not anahtar:
                return jsonify({"ok": False, "mesaj": "OpenRouter anahtarı girilmemiş."})
            ayarlar.gizli_kaydet(anahtar)
            import requests
            bas = {"Authorization": f"Bearer {anahtar}"}
            try:
                r = requests.get("https://openrouter.ai/api/v1/key", headers=bas, timeout=20)
                if r.status_code in (401, 403):
                    return jsonify({"ok": False, "mesaj": "OpenRouter anahtarı geçersiz (reddedildi). Anahtarı yeniden kopyalayıp kaydedin."})
                sonuc = []
                for model in [m for m in (yz.get("model"), yz.get("yedek_model")) if m]:
                    c = requests.post(metadata.OPENROUTER_URL, headers=bas, timeout=60, json={
                        "model": model, "max_tokens": 10,
                        "messages": [{"role": "user", "content": "Yalnızca 'tamam' yaz."}]})
                    if c.status_code == 200:
                        sonuc.append(f"{model}: çalışıyor ✓")
                    else:
                        try:
                            neden = (c.json().get("error") or {}).get("message", "")
                        except Exception:  # noqa: BLE001
                            neden = c.text[:120]
                        sonuc.append(f"{model}: hata ({c.status_code}) {ayarlar.sansurle(neden)[:160]}")
                ok = any("çalışıyor" in x for x in sonuc)
                acik = "" if yz.get("acik") else " ⚠️ “Yapay zekâyı kullan” kutusu işaretli değil, metinler şablondan üretilecek."
                return jsonify({"ok": ok, "mesaj": ("Anahtar geçerli ✓ " if ok else "Anahtar geçerli ama model çalışmadı. ")
                                + " · ".join(sonuc) + acik})
            except Exception as e:  # noqa: BLE001
                return jsonify({"ok": False, "mesaj": "OpenRouter'a ulaşılamadı: " + ayarlar.sansurle(str(e))[:200]})
        return jsonify({"ok": False, "mesaj": "Bilinmeyen test."}), 400

    @app.post("/api/youtube/kes")
    def yt_kes():
        youtube.baglantiyi_kes(pid())
        return jsonify({"tamam": True})

    # ---------------------------------------------------------------- kuyruk
    @app.get("/api/kuyruk")
    def kuyruk():
        p = pid()
        profil = ayarlar.profil_yukle(p)
        tz = motor.tz(profil)
        k = motor.kuyruk(p)
        isler = sorted(k["isler"], key=lambda i: (i.get("slot") or "9999", i["platform"]))
        for i in isler:
            i["slot_yerel"], i["slot_giris"] = yerel_metin(i.get("slot"), tz)
            i["ilerleme"] = motor.ilerleme.get(i["kimlik"])
            i["dosya_adi"] = Path(i["dosya"]).name
        simdi = motor.saat()
        return jsonify({
            "isler": isler, "eslesmeyenler": k["eslesmeyenler"], "atlananlar": k["atlananlar"],
            "son_tarama": yerel_metin(k.get("son_tarama"), tz)[0],
            "kota": {"kalan_yukleme": zm.kalan_yukleme(profil.get("kota", {}), motor.kota_sayaci(p), simdi),
                     "sayac": motor.kota_sayaci(p)},
            "mesaj": motor.durum_mesaji.get(p, ""),
            "secenekler": motor.katalog(profil).secenekler(),
        })

    @app.post("/api/planla")
    def planla():
        veri = request.get_json(force=True)
        try:
            return jsonify(motor.planla(pid(), yz=bool(veri.get("yz", True))))
        except Exception as e:  # noqa: BLE001
            ayarlar.gunluk_kur().exception("Planlama hatası")
            return jsonify({"hata": str(e)}), 500

    @app.post("/api/calistir")
    def calistir():
        p = pid()
        threading.Thread(target=lambda: motor.bir_tur(p), daemon=True).start()
        return jsonify({"tamam": True, "mesaj": "Tur başlatıldı; ilerlemeyi bu sayfada görebilirsiniz."})

    @app.post("/api/is")
    def is_islem():
        veri = request.get_json(force=True)
        p, kimlik, islem = pid(), veri.get("kimlik"), veri.get("islem")
        try:
            if islem == "sil":
                motor.is_sil(p, kimlik)
                return jsonify({"tamam": True})
            if islem == "yenile":
                return jsonify(motor.meta_yenile(p, kimlik))
            alanlar = {}
            if "meta" in veri:
                alanlar["meta"] = veri["meta"]
            if "ana_url_elle" in veri:
                url = (veri["ana_url_elle"] or "").strip()
                if url and not url.startswith(("https://www.youtube.com/", "https://youtube.com/", "https://youtu.be/")):
                    return jsonify({"hata": "Ana video adresi bir YouTube adresi olmalı."}), 400
                alanlar["ana_url_elle"] = url
            if islem == "onayla":
                alanlar["durum"] = "hazir"
            if islem == "beklet":
                alanlar["durum"] = "onay_bekliyor"
            if "slot_giris" in veri:
                tz = motor.tz(ayarlar.profil_yukle(p))
                if veri["slot_giris"]:
                    yerel = datetime.fromisoformat(veri["slot_giris"]).replace(tzinfo=tz)
                    alanlar["slot"] = yerel.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")
                else:
                    alanlar["slot"] = None
            return jsonify(motor.is_guncelle(p, kimlik, alanlar))
        except KeyError:
            return jsonify({"hata": "İş bulunamadı."}), 404
        except ValueError as e:
            return jsonify({"hata": f"Geçersiz değer: {e}"}), 400

    @app.post("/api/hepsini_onayla")
    def hepsini_onayla():
        return jsonify({"onaylanan": motor.hepsini_onayla(pid())})

    @app.post("/api/eslestir")
    def eslestir():
        veri = request.get_json(force=True)
        try:
            yeni = motor.elle_eslestir(pid(), veri["dosya"], veri["anahtar"], veri.get("tur") or None,
                                       bool(veri.get("yeniden_adlandir")))
        except (FileNotFoundError, FileExistsError, OSError, KeyError) as e:
            return jsonify({"hata": str(e)}), 400
        return jsonify({"tamam": True, "dosya": yeni})

    @app.post("/api/onizleme")
    def onizleme():
        """Kataloğdaki bir bölüm için şablon metinlerini gösterir (yapay zekâsız)."""
        veri = request.get_json(force=True)
        profil = ayarlar.profil_yukle(pid())
        bolum = motor.katalog(profil).bolum(veri.get("anahtar"))
        if not bolum:
            return jsonify({"hata": "Bölüm bulunamadı."}), 404
        return jsonify(metadata.uret(bolum, veri.get("tur", "uzun"), profil, yz_kullan=bool(veri.get("yz"))))

    # ---------------------------------------------------------------- yüklenenler
    @app.get("/api/yuklenenler")
    def yuklenenler():
        p = pid()
        tz = motor.tz(ayarlar.profil_yukle(p))
        yt = list(reversed(motor.yt_defter(p).kayitlar()))
        ig = list(reversed(motor.ig_defter(p).kayitlar()))
        for k in yt:
            k["yayin_yerel"] = yerel_metin(k.get("yayin_zamani"), tz)[0]
        for k in ig:
            k["planlanan_yerel"] = yerel_metin(k.get("planlanan"), tz)[0]
        return jsonify({"youtube": yt, "instagram": ig})

    @app.post("/api/instagram/paylasildi")
    def ig_paylasildi():
        veri = request.get_json(force=True)
        motor.ig_paylasildi_isaretle(pid(), veri.get("dosya_adi", ""), veri["anahtar"], veri["tur"])
        return jsonify({"tamam": True})

    # ---------------------------------------------------------------- günlük
    @app.get("/api/gunluk")
    def gunluk_oku():
        yol = ayarlar.veri_dizini() / "gunluk.log"
        if not yol.is_file():
            return jsonify({"satirlar": []})
        with open(yol, encoding="utf-8", errors="replace") as f:
            satirlar = list(deque(f, maxlen=400))
        return jsonify({"satirlar": [ayarlar.sansurle(s.rstrip("\n")) for s in satirlar]})

    return app
