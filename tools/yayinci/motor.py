"""Yayın motoru: klasörleri tarar, kuyruğu planlar, saati gelenleri yükler, yedekler.

Hiçbir video iki kez yüklenmez: her platformun kendi defteri (yuklenenler.json /
instagram_yuklenenler.json) vardır; bir dosya hem içerik özeti (SHA-256) hem de
konu+tür anahtarıyla aranır, bu yüzden dosyanın adı değişse de tanınır.
"""
from __future__ import annotations

import logging
import shutil
import threading
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

import ayarlar
import instagram
import katalog as kat
import metadata
import youtube
import zamanlayici as zm

gunluk = logging.getLogger("yayinci")

BEKLEYEN_DURUMLAR = {"onay_bekliyor", "hazir", "yukleniyor", "kontrol_gerekli", "hata"}
EN_FAZLA_HATA = 5


def simdi_utc() -> datetime:
    return datetime.now(timezone.utc)


def iso(dt: datetime | None) -> str | None:
    return dt.astimezone(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z") if dt else None


class Defter:
    """Yüklenenler defteri (platform başına bir dosya)."""

    def __init__(self, yol: Path):
        self.yol = yol

    def kayitlar(self) -> list[dict]:
        return ayarlar.json_oku(self.yol, []) or []

    def bul(self, anahtar: str | None = None, tur: str | None = None, sha256: str | None = None) -> dict | None:
        for k in self.kayitlar():
            if sha256 and k.get("sha256") == sha256:
                return k
            if anahtar and tur and k.get("anahtar") == anahtar and k.get("tur") == tur:
                return k
        return None

    def ekle(self, kayit: dict) -> None:
        with ayarlar.KILIT:
            liste = self.kayitlar()
            liste.append(kayit)
            ayarlar.json_yaz(self.yol, liste)

    def guncelle(self, eslesme: dict, alanlar: dict) -> None:
        with ayarlar.KILIT:
            liste = self.kayitlar()
            for k in liste:
                if all(k.get(a) == v for a, v in eslesme.items()):
                    k.update(alanlar)
            ayarlar.json_yaz(self.yol, liste)


class Motor:
    def __init__(self):
        self.kilit = threading.RLock()
        self.ilerleme: dict[str, float] = {}
        self.durum_mesaji: dict[str, str] = {}
        self.durdur = threading.Event()
        self.calisiyor = threading.Lock()
        # testlerde değiştirilebilen dış bağımlılıklar
        self.saat = simdi_utc
        self.yt_servis = youtube.servis
        self.yt_yukle = youtube.yukle
        self.yt_yorum = youtube.yorum_ekle
        self.yt_son_yuklemeler = youtube.son_yuklemeler
        self.ig_yayinla = instagram.reels_yayinla
        self.sure_al = kat.ffprobe_sure
        self.yz_post = None

    # ------------------------------------------------------------ dosyalar
    def profil(self, pid: str) -> dict:
        p = ayarlar.profil_yukle(pid)
        ayarlar.gizlileri_tani(p)
        return p

    def dizin(self, pid: str) -> Path:
        return ayarlar.profil_dizini(pid)

    def yt_defter(self, pid: str) -> Defter:
        return Defter(self.dizin(pid) / "yuklenenler.json")

    def ig_defter(self, pid: str) -> Defter:
        return Defter(self.dizin(pid) / "instagram_yuklenenler.json")

    def kuyruk(self, pid: str) -> dict:
        k = ayarlar.json_oku(self.dizin(pid) / "kuyruk.json", {}) or {}
        k.setdefault("isler", [])
        k.setdefault("elle_eslesmeler", {})
        k.setdefault("eslesmeyenler", [])
        k.setdefault("atlananlar", [])
        return k

    def kuyruk_yaz(self, pid: str, k: dict) -> None:
        ayarlar.json_yaz(self.dizin(pid) / "kuyruk.json", k)

    def katalog(self, profil: dict) -> kat.Katalog:
        try:
            return kat.Katalog.yukle(ayarlar.katalog_yolu(profil))
        except (OSError, ValueError) as e:
            gunluk.error("Katalog okunamadı: %s", e)
            return kat.Katalog()

    def kota_sayaci(self, pid: str) -> dict:
        return ayarlar.json_oku(self.dizin(pid) / "kota.json", {}) or {}

    def kota_yaz(self, pid: str, sayac: dict) -> None:
        ayarlar.json_yaz(self.dizin(pid) / "kota.json", sayac)

    def tz(self, profil: dict) -> ZoneInfo:
        try:
            return ZoneInfo(profil.get("saat_dilimi") or "Europe/Istanbul")
        except Exception:  # noqa: BLE001
            return ZoneInfo("Europe/Istanbul")

    # ------------------------------------------------------------ tarama
    def tara(self, pid: str) -> dict:
        """Klasörleri tarar; eşleşen / eşleşmeyen / atlanan dosyaları döndürür (kuyruğa dokunmaz)."""
        profil = self.profil(pid)
        katalog = self.katalog(profil)
        k = self.kuyruk(pid)
        onbellek = kat.HashOnbellek(self.dizin(pid) / "ozet_onbellek.json")
        yt_defter, ig_defter = self.yt_defter(pid), self.ig_defter(pid)
        yan = bool(profil.get("meta_kaynagi", {}).get("yan_dosya", True))
        sonuc = {"eslesenler": [], "eslesmeyenler": [], "atlananlar": []}
        gorulen: set[tuple] = set()
        klasorler = profil.get("klasorler", {})
        for klasor_turu, klasor in (("uzun", klasorler.get("uzun")), ("shorts", klasorler.get("shorts"))):
            if klasor and not Path(klasor).expanduser().is_dir():
                gunluk.warning("[%s] Klasör bulunamadı: %s", pid, klasor)
            for dosya in kat.dosyalari_bul(klasor):
                try:
                    e = kat.eslestir(dosya, klasor_turu, katalog, elle=k["elle_eslesmeler"], hash_al=onbellek.al,
                                     sure_al=self.sure_al, yan_dosya_kullan=yan)
                    e.sha256 = e.sha256 or onbellek.al(dosya)
                except OSError as hata:
                    gunluk.warning("[%s] Dosya okunamadı: %s (%s)", pid, dosya, hata)
                    continue
                kayit = e.sozluk()
                if e.guven in ("yok", "oneri"):
                    if yt_defter.bul(sha256=e.sha256):
                        kayit["neden"] = "zaten yüklendi"
                        sonuc["atlananlar"].append(kayit)
                    else:
                        sonuc["eslesmeyenler"].append(kayit)
                    continue
                bolum = katalog.bolum(e.anahtar)
                if bolum is not None and not bolum.get("yayinla", True):
                    kayit["neden"] = bolum.get("yayinlamaNedeni") or "katalogda yayınlanmayacak olarak işaretli"
                    sonuc["atlananlar"].append(kayit)
                    continue
                if (e.anahtar, e.tur) in gorulen:
                    kayit["neden"] = "aynı konu ve türde başka bir dosya zaten var"
                    sonuc["atlananlar"].append(kayit)
                    continue
                gorulen.add((e.anahtar, e.tur))
                kayit["youtube_yuklendi"] = bool(yt_defter.bul(e.anahtar, e.tur, e.sha256))
                kayit["instagram_yuklendi"] = bool(ig_defter.bul(e.anahtar, e.tur, e.sha256))
                sonuc["eslesenler"].append(kayit)
        onbellek.kaydet()
        return sonuc

    # ------------------------------------------------------------ planlama
    def _bolum(self, katalog: kat.Katalog, anahtar: str, dosya: str, yan: dict | None, profil: dict) -> dict:
        return (katalog.bolum(anahtar) or (yan or {}).get("bolum")
                or metadata.dosyadan_bolum(Path(dosya).name, yan, profil))

    def meta_uret(self, profil: dict, katalog: kat.Katalog, is_: dict, yz: bool = True) -> dict:
        bolum = self._bolum(katalog, is_["anahtar"], is_["dosya"], is_.get("yan_dosya"), profil)
        return metadata.uret(bolum, is_["tur"], profil, yan=is_.get("yan_dosya"), yz_kullan=yz, post=self.yz_post)

    def planla(self, pid: str, yz: bool = True) -> dict:
        """Tara -> deftere/kuyruğa olmayanları ekle -> metin üret -> boş saatlere yerleştir."""
        with self.kilit:
            profil = self.profil(pid)
            katalog = self.katalog(profil)
            tarama = self.tara(pid)
            k = self.kuyruk(pid)
            yt_defter, ig_defter = self.yt_defter(pid), self.ig_defter(pid)
            mevcut = {i["kimlik"] for i in k["isler"]}
            mevcut_ozet = {(i["platform"], i.get("sha256")) for i in k["isler"]}
            ig_acik = bool(profil.get("instagram", {}).get("acik"))
            otomatik = bool(profil.get("onay", {}).get("otomatik"))
            simdi = self.saat()
            eklenen = 0
            for e in tarama["eslesenler"]:
                platformlar = ["youtube"] + (["instagram"] if ig_acik and e["tur"] != "uzun" else [])
                for platform in platformlar:
                    defter = yt_defter if platform == "youtube" else ig_defter
                    kimlik = f"{platform}:{e['anahtar']}:{e['tur']}"
                    if kimlik in mevcut or (platform, e["sha256"]) in mevcut_ozet:
                        continue
                    if defter.bul(e["anahtar"], e["tur"], e["sha256"]):
                        continue
                    is_ = {
                        "kimlik": kimlik, "platform": platform, "anahtar": e["anahtar"], "tur": e["tur"],
                        "dosya": e["dosya"], "sha256": e["sha256"], "boyut": e["boyut"],
                        "yan_dosya": e.get("yan_dosya"), "eslesme": {"guven": e["guven"], "yontem": e["yontem"]},
                        "slot": None, "durum": "hazir" if otomatik else "onay_bekliyor",
                        "deneme": 0, "hata": "", "olusturma": iso(simdi),
                    }
                    is_["meta"] = self.meta_uret(profil, katalog, is_, yz=yz)
                    k["isler"].append(is_)
                    mevcut.add(kimlik)
                    eklenen += 1
            k["eslesmeyenler"] = tarama["eslesmeyenler"]
            k["atlananlar"] = tarama["atlananlar"]
            k["son_tarama"] = iso(simdi)
            atanamayan = self._saatleri_ata(pid, profil, katalog, k, simdi)
            self.kuyruk_yaz(pid, k)
            gunluk.info("[%s] Planlandı: %d yeni iş, %d eşleşmeyen dosya, %d atanamayan.", pid, eklenen,
                        len(tarama["eslesmeyenler"]), len(atanamayan))
            return {"eklenen": eklenen, "eslesmeyen": len(tarama["eslesmeyenler"]),
                    "atlanan": len(tarama["atlananlar"]), "atanamayan": len(atanamayan)}

    def _saatleri_ata(self, pid: str, profil: dict, katalog: kat.Katalog, k: dict, simdi: datetime) -> list:
        tz = self.tz(profil)
        takvim = profil.get("takvim", {})
        dolular: list[zm.Dolu] = []
        for kayit in self.yt_defter(pid).kayitlar():
            z = zm.iso_oku(kayit.get("yayin_zamani"))
            if z:
                dolular.append(zm.Dolu(kayit.get("anahtar", ""), kayit.get("tur", ""), z))
        uzunlar, shortlar, ig_isler, ig_dolu = [], [], [], []
        for i in k["isler"]:
            slot = zm.iso_oku(i.get("slot"))
            if i["platform"] == "youtube":
                if slot:
                    dolular.append(zm.Dolu(i["anahtar"], i["tur"], slot))
                else:
                    pi = zm.PlanIsi(i["kimlik"], i["anahtar"], i["tur"], katalog.sira(i["anahtar"]))
                    (uzunlar if i["tur"] == "uzun" else shortlar).append(pi)
            else:
                if slot:
                    ig_dolu.append(slot)
                else:
                    ig_isler.append(zm.PlanIsi(i["kimlik"], i["anahtar"], i["tur"], katalog.sira(i["anahtar"])))
        for kayit in self.ig_defter(pid).kayitlar():
            z = zm.iso_oku(kayit.get("planlanan"))
            if z:
                ig_dolu.append(z)
        uzunlar.sort(key=lambda p: p.sira)
        sonuc = zm.takvim_ata(uzunlar, shortlar, dolular, takvim, tz, simdi)
        sira = {t: n for n, t in enumerate(takvim.get("shorts", {}).get("sira") or [])}
        ig_isler.sort(key=lambda p: (p.sira, sira.get(p.tur, 99)))
        ig_sonuc = zm.basit_ata(ig_isler, takvim.get("instagram", {}), ig_dolu, tz, simdi)
        atamalar = {**sonuc.atamalar, **ig_sonuc.atamalar}
        for i in k["isler"]:
            if i["kimlik"] in atamalar:
                i["slot"] = iso(atamalar[i["kimlik"]])
        return sonuc.atanamayanlar + ig_sonuc.atanamayanlar

    # ------------------------------------------------------------ kuyruk işlemleri (arayüz)
    def is_guncelle(self, pid: str, kimlik: str, alanlar: dict) -> dict:
        with self.kilit:
            k = self.kuyruk(pid)
            for i in k["isler"]:
                if i["kimlik"] == kimlik:
                    if "meta" in alanlar:
                        meta = dict(i.get("meta") or {})
                        meta.update(alanlar["meta"])
                        if isinstance(meta.get("etiketler"), str):
                            meta["etiketler"] = [e.strip() for e in meta["etiketler"].split(",") if e.strip()]
                        meta["etiketler"] = metadata.etiketleri_sigdir(meta.get("etiketler") or [])
                        meta["kaynak"] = "elle düzenlendi"
                        if i["platform"] == "youtube":
                            meta["uyarilar"] = metadata.dogrula_youtube(meta, i["tur"])
                        else:
                            meta["uyarilar"] = metadata.dogrula_instagram(meta.get("instagram", ""))
                        i["meta"] = meta
                    if alanlar.get("durum") in ("hazir", "onay_bekliyor"):
                        i["durum"] = alanlar["durum"]
                        i["hata"], i["deneme"] = "", 0
                        i.pop("sonraki_deneme", None)
                    if "ana_url_elle" in alanlar:
                        i["ana_url_elle"] = (alanlar["ana_url_elle"] or "").strip() or None
                    if "slot" in alanlar:
                        i["slot"] = alanlar["slot"] or None
                        # Elle verilen saat sabittir: araç onu takvime göre yeniden kaydırmaz.
                        i["elle_zaman"] = bool(i["slot"])
                    self.kuyruk_yaz(pid, k)
                    return i
        raise KeyError(kimlik)

    def is_sil(self, pid: str, kimlik: str) -> None:
        with self.kilit:
            k = self.kuyruk(pid)
            k["isler"] = [i for i in k["isler"] if i["kimlik"] != kimlik or i["durum"] == "yukleniyor"]
            self.kuyruk_yaz(pid, k)

    def hepsini_onayla(self, pid: str) -> int:
        with self.kilit:
            k = self.kuyruk(pid)
            n = 0
            for i in k["isler"]:
                if i["durum"] == "onay_bekliyor":
                    i["durum"], n = "hazir", n + 1
            self.kuyruk_yaz(pid, k)
            return n

    def meta_yenile(self, pid: str, kimlik: str) -> dict:
        with self.kilit:
            profil = self.profil(pid)
            katalog = self.katalog(profil)
            k = self.kuyruk(pid)
            for i in k["isler"]:
                if i["kimlik"] == kimlik:
                    i["meta"] = self.meta_uret(profil, katalog, i)
                    self.kuyruk_yaz(pid, k)
                    return i
        raise KeyError(kimlik)

    def elle_eslestir(self, pid: str, dosya: str, anahtar: str, tur: str | None, yeniden_adlandir: bool) -> str:
        with self.kilit:
            k = self.kuyruk(pid)
            yol = Path(dosya)
            if not yol.is_file():
                raise FileNotFoundError(dosya)
            if yeniden_adlandir:
                yol = kat.yeniden_adlandir(yol, anahtar, tur or "uzun")
            ozet = kat.HashOnbellek(self.dizin(pid) / "ozet_onbellek.json")
            sha = ozet.al(yol)
            ozet.kaydet()
            kayit = {"anahtar": anahtar, "tur": tur}
            k["elle_eslesmeler"][str(yol)] = kayit
            k["elle_eslesmeler"][f"sha256:{sha}"] = kayit
            k["eslesmeyenler"] = [e for e in k["eslesmeyenler"] if e["dosya"] != dosya]
            self.kuyruk_yaz(pid, k)
            gunluk.info("[%s] Elle eşleştirildi: %s -> %s (%s)", pid, yol.name, anahtar, tur)
            return str(yol)

    # ------------------------------------------------------------ yedekleme
    def yedekle_gerekirse(self, pid: str, dosya: str) -> str | None:
        """Dosyayı kullanan bekleyen iş kalmadıysa yedek klasörüne taşır/kopyalar."""
        profil = self.profil(pid)
        kl = profil.get("klasorler", {})
        if not kl.get("yedek"):
            return None
        k = self.kuyruk(pid)
        if any(i["dosya"] == dosya for i in k["isler"]):
            return None  # örn. aynı Short Instagram'da daha paylaşılmadı
        kaynak = Path(dosya)
        if not kaynak.is_file():
            return None
        hedef_klasor = Path(kl["yedek"]).expanduser()
        hedef_klasor.mkdir(parents=True, exist_ok=True)
        hedef = hedef_klasor / kaynak.name
        n = 2
        while hedef.exists():
            hedef = hedef_klasor / f"{kaynak.stem} ({n}){kaynak.suffix}"
            n += 1
        tasi = kl.get("yedek_islem", "tasi") == "tasi"
        for yan in (kaynak.with_suffix(".json"), kaynak.with_suffix(".txt")):
            if yan.is_file():
                hedef_yan = hedef.with_suffix(yan.suffix)
                (shutil.move if tasi else shutil.copy2)(str(yan), str(hedef_yan))
        if tasi:
            shutil.move(str(kaynak), str(hedef))
        else:
            shutil.copy2(str(kaynak), str(hedef))
        gunluk.info("[%s] Yedeklendi (%s): %s -> %s", pid, "taşındı" if tasi else "kopyalandı", kaynak.name, hedef)
        return str(hedef)

    # ------------------------------------------------------------ bir tur
    def bir_tur(self, pid: str) -> dict:
        """Saati gelen işleri yürütür. Aynı anda yalnızca bir tur çalışır."""
        if not self.calisiyor.acquire(blocking=False):
            return {"atlandi": "başka bir tur sürüyor"}
        try:
            return self._bir_tur(pid)
        finally:
            self.calisiyor.release()

    def _bir_tur(self, pid: str) -> dict:
        profil = self.profil(pid)
        katalog = self.katalog(profil)
        simdi = self.saat()
        ozet = {"youtube": 0, "instagram": 0, "yorum": 0, "hata": 0}
        mod = profil["youtube"].get("yukleme_modu", "zamanli")

        with self.kilit:
            k = self.kuyruk(pid)
            # Yarıda kalan yüklemeler (uygulama kapandı): asla körlemesine yeniden yükleme yapma.
            for i in k["isler"]:
                if i["durum"] == "yukleniyor" and i["kimlik"] not in self.ilerleme:
                    i["durum"] = "kontrol_gerekli"
                    i["hata"] = "Yükleme yarıda kaldı; kanalda var mı diye kontrol edilecek."
            # Zamanlı modda saati kaçmış işleri yeniden planla (konu bütünlüğü için aynı konunun işleri de).
            gecikenler = {i["anahtar"] for i in k["isler"] if i["platform"] == "youtube" and i.get("slot")
                          and not i.get("elle_zaman")
                          and i["durum"] in ("hazir", "onay_bekliyor", "hata")
                          and zm.gecikti_mi(zm.iso_oku(i["slot"]), mod, simdi)}
            if gecikenler:
                for i in k["isler"]:
                    if (i["platform"] == "youtube" and i["anahtar"] in gecikenler and i["durum"] != "yukleniyor"
                            and not i.get("elle_zaman")):
                        i["slot"] = None
                gunluk.info("[%s] Saati kaçan işler yeniden planlandı: %s", pid, ", ".join(sorted(gecikenler)))
            if gecikenler or any(not i.get("slot") for i in k["isler"]):
                self._saatleri_ata(pid, profil, katalog, k, simdi)
            self.kuyruk_yaz(pid, k)

        yt = None
        if youtube.bagli_mi(pid):
            try:
                yt = self.yt_servis(pid)
            except Exception as e:  # noqa: BLE001
                gunluk.error("[%s] YouTube'a bağlanılamadı: %s", pid, e)
        if yt is not None:
            self._kontrol_gerekenler(pid, yt)
            ozet["youtube"], hata = self._youtube_yukle(pid, profil, yt, simdi, mod)
            ozet["hata"] += hata
            ozet["yorum"] = self._yorumlar(pid, profil, yt, simdi)
        ig, hata = self._instagram(pid, profil, simdi)
        ozet["instagram"], ozet["hata"] = ig, ozet["hata"] + hata
        self._yedek_taramasi(pid)
        return ozet

    def _kontrol_gerekenler(self, pid: str, yt) -> None:
        k = self.kuyruk(pid)
        bekleyen = [i for i in k["isler"] if i["durum"] == "kontrol_gerekli" and i["platform"] == "youtube"]
        if not bekleyen:
            return
        try:
            son = self.yt_son_yuklemeler(yt, 50)
        except Exception as e:  # noqa: BLE001
            gunluk.warning("[%s] Kanal listesi alınamadı, kontrol sonra yapılacak: %s", pid, e)
            return
        basliklar = {v["baslik"]: v["video_id"] for v in son}
        with self.kilit:
            k = self.kuyruk(pid)
            for i in k["isler"]:
                if i["durum"] != "kontrol_gerekli" or i["platform"] != "youtube":
                    continue
                vid = basliklar.get(i["meta"]["baslik"])
                if vid:
                    self._yt_deftere_yaz(pid, i, vid, i.get("slot"), None)
                    i["durum"] = "silinecek"
                    gunluk.info("[%s] Yarıda sanılan yükleme kanalda bulundu: %s", pid, vid)
                else:
                    i["durum"], i["hata"] = "hazir", ""
            k["isler"] = [i for i in k["isler"] if i["durum"] != "silinecek"]
            self.kuyruk_yaz(pid, k)

    def _ana_video(self, pid: str, k: dict, is_: dict) -> tuple[bool, dict | None]:
        """Short için ana (uzun) videoyu bulur. (bekle_mi, defter_kaydi)"""
        if is_["tur"] == "uzun":
            return False, None
        if is_.get("ana_url_elle"):  # ana video araç dışında (elle) yayınlanmışsa adresi arayüzden yazılır
            url = is_["ana_url_elle"].strip()
            return False, {"url": url, "video_id": url.rsplit("v=", 1)[-1].rsplit("/", 1)[-1][:11]}
        kayit = self.yt_defter(pid).bul(is_["anahtar"], "uzun")
        if kayit:
            return False, kayit
        kuyrukta = any(i["platform"] == "youtube" and i["anahtar"] == is_["anahtar"] and i["tur"] == "uzun"
                       for i in k["isler"])
        return kuyrukta, None

    def _yt_deftere_yaz(self, pid: str, is_: dict, video_id: str, yayin: str | None, ana: dict | None) -> None:
        profil = self.profil(pid)
        short = is_["tur"] != "uzun"
        yorum_durumu = "yok"
        if short and ana:
            if not profil["youtube"].get("short_yorum"):
                yorum_durumu = "kapali"
            elif profil["youtube"].get("cocuklar_icin"):
                yorum_durumu = "kapali (çocuklara özel videolarda yorum yok)"
            else:
                yorum_durumu = "bekliyor"
        self.yt_defter(pid).ekle({
            "anahtar": is_["anahtar"], "tur": is_["tur"], "sha256": is_.get("sha256"),
            "video_id": video_id, "url": youtube.video_url(video_id, short), "studio": youtube.studio_url(video_id),
            "baslik": is_["meta"]["baslik"], "yuklenme": iso(self.saat()), "yayin_zamani": yayin or iso(self.saat()),
            "dosya_adi": Path(is_["dosya"]).name, "dosya": is_["dosya"],
            "ana_video_id": ana.get("video_id") if ana else None, "ana_url": ana.get("url") if ana else None,
            "yorum": {"durum": yorum_durumu},
            "ilgili_video_hatirlatma": bool(short and ana),
        })

    def _youtube_yukle(self, pid: str, profil: dict, yt, simdi: datetime, mod: str) -> tuple[int, int]:
        yuklenen = hata = 0
        ileri_gun = int(profil["youtube"].get("ileri_gun", 10) or 10)
        while True:
            with self.kilit:
                k = self.kuyruk(pid)
                if zm.kalan_yukleme(profil.get("kota", {}), self.kota_sayaci(pid), simdi) <= 0:
                    self.durum_mesaji[pid] = "Bugünkü yükleme sınırına ulaşıldı."
                    break
                adaylar = []
                for i in sorted(k["isler"], key=lambda x: x.get("slot") or "9999"):
                    if i["platform"] != "youtube" or i["durum"] not in ("hazir",) or not i.get("slot"):
                        continue
                    if i.get("sonraki_deneme") and zm.iso_oku(i["sonraki_deneme"]) > simdi:
                        continue
                    slot_i = zm.iso_oku(i["slot"])
                    # Elle verilen saat geldiyse ya da çok yakınsa: hemen yükle (ve hemen yayınla).
                    elle_hemen = i.get("elle_zaman") and not zm.yukleme_zamani_mi(slot_i, mod, simdi, ileri_gun) \
                        and slot_i <= simdi + timedelta(minutes=zm.GEC_KALMA_PAYI_DK)
                    if not elle_hemen and not zm.yukleme_zamani_mi(slot_i, mod, simdi, ileri_gun):
                        continue
                    bekle, ana = self._ana_video(pid, k, i)
                    if bekle:
                        continue
                    adaylar.append((i, ana))
                    break
                if not adaylar:
                    break
                is_, ana = adaylar[0]
                is_["durum"] = "yukleniyor"
                self.kuyruk_yaz(pid, k)
            dosya = Path(is_["dosya"])
            if not dosya.is_file():
                self._hata_isle(pid, is_["kimlik"], f"Dosya bulunamadı: {dosya}", kalici=True)
                hata += 1
                continue
            meta = dict(is_["meta"])
            if ana and profil["youtube"].get("short_aciklamada_link", True):
                meta["aciklama"] = metadata.ana_link_ekle(meta["aciklama"], ana["url"], profil)
            slot_t = zm.iso_oku(is_["slot"])
            # zamanlı modda yayın saati yeterince ilerideyse YouTube kendisi yayınlar; değilse hemen herkese açık
            publish_at = (zm.rfc3339_utc(slot_t) if mod != "hemen"
                          and slot_t > simdi + timedelta(minutes=zm.GEC_KALMA_PAYI_DK) else None)
            govde = youtube.govde_olustur(meta, profil, publish_at)
            self.ilerleme[is_["kimlik"]] = 0.0
            gunluk.info("[%s] Yükleniyor: %s (%s)", pid, dosya.name, meta["baslik"])
            try:
                video_id = self.yt_yukle(yt, dosya, govde,
                                         lambda o, kim=is_["kimlik"]: self.ilerleme.__setitem__(kim, o))
            except youtube.KotaHatasi as e:
                self._hata_isle(pid, is_["kimlik"], str(e), kalici=False, durum="hazir")
                self.kota_yaz(pid, zm.kota_harca(self.kota_sayaci(pid), simdi, yukleme=10_000))
                gunluk.warning("[%s] %s", pid, e)
                self.ilerleme.pop(is_["kimlik"], None)
                break
            except Exception as e:  # noqa: BLE001
                self.ilerleme.pop(is_["kimlik"], None)
                self._hata_isle(pid, is_["kimlik"], str(e) or type(e).__name__)
                gunluk.error("[%s] Yükleme başarısız: %s — %s", pid, dosya.name, e)
                hata += 1
                continue
            with self.kilit:
                is_["meta"] = meta
                self._yt_deftere_yaz(pid, is_, video_id, publish_at or iso(simdi), ana)
                self.kota_yaz(pid, zm.kota_harca(self.kota_sayaci(pid), simdi, yukleme=1))
                k = self.kuyruk(pid)
                k["isler"] = [i for i in k["isler"] if i["kimlik"] != is_["kimlik"]]
                self.kuyruk_yaz(pid, k)
            self.ilerleme.pop(is_["kimlik"], None)
            yuklenen += 1
            gunluk.info("[%s] Yüklendi: %s -> %s (yayın: %s)", pid, dosya.name, youtube.video_url(video_id),
                        publish_at or "hemen")
            self.yedekle_gerekirse(pid, str(dosya))
        return yuklenen, hata

    def _hata_isle(self, pid: str, kimlik: str, mesaj: str, kalici: bool = False, durum: str | None = None) -> None:
        with self.kilit:
            k = self.kuyruk(pid)
            for i in k["isler"]:
                if i["kimlik"] == kimlik:
                    i["hata"] = mesaj
                    if durum:
                        i["durum"] = durum
                        break
                    i["deneme"] = i.get("deneme", 0) + 1
                    if kalici or i["deneme"] >= EN_FAZLA_HATA:
                        i["durum"] = "hata"
                    else:
                        i["durum"] = "hazir"
                        bekleme = timedelta(minutes=min(15 * 2 ** (i["deneme"] - 1), 360))
                        i["sonraki_deneme"] = iso(self.saat() + bekleme)
            self.kuyruk_yaz(pid, k)

    def _yorumlar(self, pid: str, profil: dict, yt, simdi: datetime) -> int:
        """Yayına çıkmış Short'lara ana videonun bağlantısını yorum olarak ekler."""
        defter = self.yt_defter(pid)
        sayi = 0
        izin_var = youtube.KAPSAM_YORUM in youtube.verilen_kapsamlar(pid)
        for kayit in defter.kayitlar():
            if (kayit.get("yorum") or {}).get("durum") != "bekliyor":
                continue
            z = zm.iso_oku(kayit.get("yayin_zamani"))
            if not z or z > simdi or not kayit.get("ana_url"):
                continue
            if not izin_var:
                defter.guncelle({"video_id": kayit["video_id"]}, {"yorum": {
                    "durum": "izin yok", "not": "Hesabı yeniden bağlayın (yorum izni gerekli)."}})
                continue
            metin = (profil["kanal"].get("short_yorum_metni") or "Tamamı: {url}").replace("{url}", kayit["ana_url"])
            try:
                yorum_id = self.yt_yorum(yt, kayit["video_id"], metin)
                defter.guncelle({"video_id": kayit["video_id"]}, {"yorum": {"durum": "eklendi", "id": yorum_id}})
                self.kota_yaz(pid, zm.kota_harca(self.kota_sayaci(pid), simdi, genel=50))
                gunluk.info("[%s] Short'a ana video yorumu eklendi: %s", pid, kayit["video_id"])
                sayi += 1
            except Exception as e:  # noqa: BLE001
                defter.guncelle({"video_id": kayit["video_id"]}, {"yorum": {"durum": "hata", "not": str(e)[:200]}})
                gunluk.warning("[%s] Yorum eklenemedi (%s): %s", pid, kayit["video_id"], e)
        return sayi

    def _instagram(self, pid: str, profil: dict, simdi: datetime) -> tuple[int, int]:
        if not profil.get("instagram", {}).get("acik"):
            return 0, 0
        api = instagram.yapilandirildi(profil)
        defter = self.ig_defter(pid)
        sayi = hata = 0
        k = self.kuyruk(pid)
        for is_ in sorted(k["isler"], key=lambda x: x.get("slot") or "9999"):
            if is_["platform"] != "instagram" or is_["durum"] != "hazir" or not is_.get("slot"):
                continue
            if is_.get("sonraki_deneme") and zm.iso_oku(is_["sonraki_deneme"]) > simdi:
                continue
            slot = zm.iso_oku(is_["slot"])
            dosya = Path(is_["dosya"])
            metin = is_["meta"].get("instagram", "")
            if not dosya.is_file():
                self._hata_isle(pid, is_["kimlik"], f"Dosya bulunamadı: {dosya}", kalici=True)
                hata += 1
                continue
            if api:
                if slot > simdi:
                    continue
                try:
                    self.ilerleme[is_["kimlik"]] = 0.0
                    sonuc = self.ig_yayinla(profil, dosya, metin,
                                            ilerleme=lambda o, kim=is_["kimlik"]: self.ilerleme.__setitem__(kim, o))
                except Exception as e:  # noqa: BLE001
                    self.ilerleme.pop(is_["kimlik"], None)
                    self._hata_isle(pid, is_["kimlik"], str(e))
                    gunluk.error("[%s] Instagram paylaşımı başarısız: %s — %s", pid, dosya.name, e)
                    hata += 1
                    continue
                self.ilerleme.pop(is_["kimlik"], None)
                kayit = {"yontem": "api", "media_id": sonuc.get("media_id"), "paylasildi": True}
            else:
                # Elle paylaşım: tarihli adla kopya + açıklama dosyası (saatini beklemeden hazırlanır).
                hedef = Path(profil["instagram"].get("disa_aktar_klasoru") or (self.dizin(pid) / "instagram_hazir"))
                ad = slot.astimezone(self.tz(profil)).strftime("%Y-%m-%d_%H%M") + f"_{is_['anahtar']}_{is_['tur']}"
                try:
                    yollar = instagram.elle_disa_aktar(dosya, metin, hedef.expanduser(), ad)
                except OSError as e:
                    self._hata_isle(pid, is_["kimlik"], f"Dışa aktarılamadı: {e}")
                    hata += 1
                    continue
                kayit = {"yontem": "elle", "paylasildi": False, **yollar}
            defter.ekle({"anahtar": is_["anahtar"], "tur": is_["tur"], "sha256": is_.get("sha256"),
                         "planlanan": is_["slot"], "zaman": iso(self.saat()), "dosya_adi": dosya.name,
                         "dosya": str(dosya), "aciklama": metin, **kayit})
            with self.kilit:
                k2 = self.kuyruk(pid)
                k2["isler"] = [i for i in k2["isler"] if i["kimlik"] != is_["kimlik"]]
                self.kuyruk_yaz(pid, k2)
            sayi += 1
            gunluk.info("[%s] Instagram: %s (%s)", pid, dosya.name, "paylaşıldı" if api else "elle paylaşım için hazırlandı")
            self.yedekle_gerekirse(pid, str(dosya))
        return sayi, hata

    def _yedek_taramasi(self, pid: str) -> None:
        """Yüklenmiş ama hâlâ kaynak klasörde duran dosyaları (ör. Instagram'ı bekleyenler) yedekler."""
        profil = self.profil(pid)
        if not profil["klasorler"].get("yedek") or profil["klasorler"].get("yedek_islem") != "tasi":
            return
        for kayit in self.yt_defter(pid).kayitlar():
            dosya = kayit.get("dosya")
            if dosya and Path(dosya).is_file():
                try:
                    self.yedekle_gerekirse(pid, dosya)
                except OSError as e:
                    gunluk.warning("[%s] Yedeklenemedi: %s (%s)", pid, dosya, e)

    def ig_paylasildi_isaretle(self, pid: str, dosya_adi: str, anahtar: str, tur: str) -> None:
        self.ig_defter(pid).guncelle({"anahtar": anahtar, "tur": tur}, {"paylasildi": True, "paylasim": iso(self.saat())})

    # ------------------------------------------------------------ arka plan döngüsü
    def dongu(self, aralik_sn: int = 60) -> None:
        gunluk.info("Arka plan döngüsü başladı (her %d sn).", aralik_sn)
        while not self.durdur.is_set():
            for p in ayarlar.profil_listesi():
                try:
                    if self.profil(p["id"]).get("acik", True):
                        self.bir_tur(p["id"])
                except Exception as e:  # noqa: BLE001
                    gunluk.exception("[%s] Tur hatası: %s", p["id"], e)
            self.durdur.wait(aralik_sn)
