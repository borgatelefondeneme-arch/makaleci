"""Takvim hesapları: yayın saatleri, konu eşleştirmeli Shorts planı, publishAt ve kota.

Buradaki işlevler dosya ya da ağ kullanmaz; hepsi test edilebilir saf hesaplardır.

Günlük ritim (varsayılan):
  N. gün: N. konunun uzun videosu (ör. 17:00) + aynı konunun ilk Short'u (uzun videodan 2 saat sonra).
  Bir sonraki gün bir sonraki konu. Konunun diğer Short'ları yalnızca fazladan Short saati varsa
  ya da o gün uzun video yoksa ("kalanları kullan") yayınlanır; en yeni konudan başlanır.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo

PASIFIK = ZoneInfo("America/Los_Angeles")  # YouTube kotası Pasifik saatiyle gece yarısı sıfırlanır
EN_ERKEN_DK = 30           # şu andan en az bu kadar sonrası planlanır
GEC_KALMA_PAYI_DK = 15     # zamanlı modda publishAt en az bu kadar ileride olmalı


def saat_ayristir(metin: str) -> time | None:
    try:
        s, d = str(metin).strip().replace(".", ":").split(":")
        return time(int(s), int(d))
    except (ValueError, AttributeError):
        return None


def gun_saatleri(plan: dict, gun: date) -> list[time]:
    """Plana göre o günün yayın saatleri (gunde_en_fazla ile sınırlı, sıralı)."""
    ham = (plan.get("gunler") or {}).get(str(gun.weekday())) or []
    saatler = sorted({t for t in (saat_ayristir(x) for x in ham) if t is not None})
    return saatler[: max(int(plan.get("gunde_en_fazla", len(saatler)) or 0), 0)]


def yerel_zaman(gun: date, saat: time, tz: ZoneInfo) -> datetime:
    return datetime.combine(gun, saat, tzinfo=tz)


def rfc3339_utc(dt: datetime) -> str:
    """YouTube status.publishAt biçimi: 2026-12-03T14:00:00Z"""
    if dt.tzinfo is None:
        raise ValueError("Saat dilimi olmayan zaman kullanılamaz")
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def iso_oku(metin: str | None) -> datetime | None:
    if not metin:
        return None
    try:
        dt = datetime.fromisoformat(metin.replace("Z", "+00:00"))
    except ValueError:
        return None
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def pasifik_gunu(simdi: datetime) -> str:
    return simdi.astimezone(PASIFIK).date().isoformat()


# ---------------------------------------------------------------- konu eşleştirmeli plan

@dataclass
class PlanIsi:
    kimlik: str
    anahtar: str          # konu anahtarı
    tur: str              # uzun | short-1 | short-2 | sarki | short
    sira: tuple = ()      # konu sırası (küçük önce)


@dataclass
class Dolu:
    """Zaten planlanmış/yayınlanmış bir iş (kuyrukta ya da defterde)."""
    anahtar: str
    tur: str
    zaman: datetime


@dataclass
class PlanSonucu:
    atamalar: dict = field(default_factory=dict)      # kimlik -> datetime
    atanamayanlar: list = field(default_factory=list)  # kimlik listesi


def _short_mu(tur: str) -> bool:
    return tur != "uzun"


def takvim_ata(uzunlar: list[PlanIsi], shortlar: list[PlanIsi], dolular: list[Dolu], takvim: dict,
               tz: ZoneInfo, simdi: datetime, ufuk_gun: int = 400) -> PlanSonucu:
    """Bekleyen uzun videolara ve Shorts'a boş saatleri atar.

    uzunlar: konu sırasına göre sıralı. shortlar: konu sırası + takvim['shorts']['sira'] düzeninde.
    """
    sonuc = PlanSonucu()
    uzun_plan, short_plan = takvim.get("uzun") or {}, takvim.get("shorts") or {}
    short_sirasi = {t: i for i, t in enumerate(short_plan.get("sira") or ["short-1", "sarki", "short-2"])}
    kalanlari_kullan = bool(short_plan.get("kalanlari_kullan", True))
    mod = short_plan.get("mod", "uzundan_sonra")
    gecikme = timedelta(hours=float(short_plan.get("gecikme_saat", 2) or 0))
    short_en_fazla = int(short_plan.get("gunde_en_fazla", 1) or 0)
    en_erken = simdi + timedelta(minutes=EN_ERKEN_DK)

    bekleyen_uzun = list(uzunlar)
    bekleyen_short: list[PlanIsi] = sorted(shortlar, key=lambda s: (s.sira, short_sirasi.get(s.tur, 99)))

    # Konunun uzun videosunun zamanı (planlı/yayınlanmış ya da bu turda atanan)
    konu_zamani: dict[str, datetime] = {}
    uzun_gunleri: dict[date, list[tuple[datetime, str]]] = {}
    short_gunleri: dict[date, list[datetime]] = {}
    for d in dolular:
        yerel = d.zaman.astimezone(tz)
        if d.tur == "uzun":
            konu_zamani[d.anahtar] = min(konu_zamani.get(d.anahtar, d.zaman), d.zaman)
            uzun_gunleri.setdefault(yerel.date(), []).append((d.zaman, d.anahtar))
        else:
            short_gunleri.setdefault(yerel.date(), []).append(d.zaman)
    bekleyen_uzun_konular = {u.anahtar for u in bekleyen_uzun}

    def short_sec(gunun_konulari: list[str], slot: datetime) -> PlanIsi | None:
        # 1) günün konusunun sıradaki Short'u
        for anahtar in gunun_konulari:
            for s in bekleyen_short:
                if s.anahtar == anahtar and konu_zamani.get(anahtar, slot) <= slot:
                    return s
        if not kalanlari_kullan:
            return None
        # 2) uzun videosu daha önce yayınlanmış konuların kalanları (en yeni konu önce)
        adaylar = [s for s in bekleyen_short if s.anahtar in konu_zamani and konu_zamani[s.anahtar] <= slot]
        if adaylar:
            return max(adaylar, key=lambda s: (konu_zamani[s.anahtar], -short_sirasi.get(s.tur, 99)))
        # 3) uzun videosu hiç olmayan (yetim) Short'lar: yalnızca uzun videosuz günlerde, sırayla
        if gunun_konulari:
            return None
        for s in bekleyen_short:
            if s.anahtar not in konu_zamani and s.anahtar not in bekleyen_uzun_konular:
                return s
        return None

    gun = en_erken.astimezone(tz).date()
    for _ in range(ufuk_gun):
        if not bekleyen_uzun and not bekleyen_short:
            break
        # --- uzun videolar
        mevcut = uzun_gunleri.setdefault(gun, [])
        dolu_saatler = {z.astimezone(tz).time() for z, _ in mevcut}
        bos = int(uzun_plan.get("gunde_en_fazla", 1) or 0) - len(mevcut)
        for saat in gun_saatleri(uzun_plan, gun):
            if bos <= 0 or not bekleyen_uzun:
                break
            slot = yerel_zaman(gun, saat, tz)
            if saat in dolu_saatler or slot < en_erken:
                continue
            is_ = bekleyen_uzun.pop(0)
            sonuc.atamalar[is_.kimlik] = slot
            konu_zamani[is_.anahtar] = slot
            bekleyen_uzun_konular.discard(is_.anahtar)
            mevcut.append((slot, is_.anahtar))
            bos -= 1
        mevcut.sort()
        gunun_konulari = [a for _, a in mevcut]

        # --- Shorts
        if bekleyen_short and short_en_fazla > 0:
            mevcut_s = short_gunleri.setdefault(gun, [])
            if mod == "uzundan_sonra" and mevcut:
                ilk = mevcut[0][0].astimezone(tz)
                slotlar = [ilk + gecikme * (k + 1) for k in range(short_en_fazla)]
            else:
                slotlar = [yerel_zaman(gun, s, tz) for s in gun_saatleri(short_plan, gun)]
                if mevcut:  # Short, o günün uzun videosundan önce çıkmaz
                    sinir = mevcut[0][0] + timedelta(minutes=30)
                    slotlar = [s for s in slotlar if s >= sinir]
            dolu_s = {z.astimezone(tz).replace(second=0, microsecond=0) for z in mevcut_s}
            bos_s = short_en_fazla - len(mevcut_s)
            for slot in slotlar:
                if bos_s <= 0 or not bekleyen_short:
                    break
                if slot < en_erken or slot.replace(second=0, microsecond=0) in dolu_s:
                    continue
                secilen = short_sec(gunun_konulari, slot)
                if not secilen:
                    continue
                bekleyen_short.remove(secilen)
                sonuc.atamalar[secilen.kimlik] = slot
                mevcut_s.append(slot)
                bos_s -= 1
        gun += timedelta(days=1)

    sonuc.atanamayanlar = [i.kimlik for i in bekleyen_uzun + bekleyen_short]
    return sonuc


def basit_ata(isler: list[PlanIsi], plan: dict, dolu_zamanlar: list[datetime], tz: ZoneInfo,
              simdi: datetime, ufuk_gun: int = 400) -> PlanSonucu:
    """Sırayla boş saatlere yerleştirme (Instagram için)."""
    sonuc = PlanSonucu()
    bekleyen = list(isler)
    en_erken = simdi + timedelta(minutes=EN_ERKEN_DK)
    gunluk: dict[date, list[datetime]] = {}
    for z in dolu_zamanlar:
        gunluk.setdefault(z.astimezone(tz).date(), []).append(z)
    en_fazla = int(plan.get("gunde_en_fazla", 1) or 0)
    gun = en_erken.astimezone(tz).date()
    for _ in range(ufuk_gun):
        if not bekleyen:
            break
        mevcut = gunluk.setdefault(gun, [])
        dolu = {z.astimezone(tz).time().replace(second=0, microsecond=0) for z in mevcut}
        for saat in gun_saatleri(plan, gun):
            if not bekleyen or len(mevcut) >= en_fazla:
                break
            slot = yerel_zaman(gun, saat, tz)
            if slot < en_erken or saat in dolu:
                continue
            is_ = bekleyen.pop(0)
            sonuc.atamalar[is_.kimlik] = slot
            mevcut.append(slot)
        gun += timedelta(days=1)
    sonuc.atanamayanlar = [i.kimlik for i in bekleyen]
    return sonuc


# ---------------------------------------------------------------- yükleme zamanı ve kota

def yukleme_zamani_mi(slot: datetime, mod: str, simdi: datetime, ileri_gun: int) -> bool:
    """zamanli: slot yeterince ileride ve 'ileri_gun' içinde ise şimdi yüklenir (YouTube kendisi yayınlar).
    hemen: saati gelince yüklenir ve hemen herkese açık olur."""
    if mod == "hemen":
        return slot <= simdi
    return simdi + timedelta(minutes=GEC_KALMA_PAYI_DK) < slot <= simdi + timedelta(days=ileri_gun)


def gecikti_mi(slot: datetime, mod: str, simdi: datetime) -> bool:
    """Zamanlı modda yayın saati kaçırılmış (bilgisayar kapalıydı) ve yeniden planlanmalı mı?"""
    return mod != "hemen" and slot <= simdi + timedelta(minutes=GEC_KALMA_PAYI_DK)


def kalan_yukleme(kota_ayari: dict, sayac: dict, simdi: datetime) -> int:
    """Bugün (Pasifik günü) daha kaç yükleme yapılabilir."""
    bugun = pasifik_gunu(simdi)
    yapilan = sayac.get("yukleme", 0) if sayac.get("gun") == bugun else 0
    birim = max(int(kota_ayari.get("yukleme_birim", 1) or 1), 1)
    kotadan = (int(kota_ayari.get("gunluk_yukleme_kotasi", 100) or 0) - yapilan * birim) // birim
    siniri = int(kota_ayari.get("gunluk_en_fazla_yukleme", 6) or 0) - yapilan
    return max(min(kotadan, siniri), 0)


def kota_harca(sayac: dict, simdi: datetime, yukleme: int = 0, genel: int = 0) -> dict:
    bugun = pasifik_gunu(simdi)
    if sayac.get("gun") != bugun:
        sayac = {"gun": bugun, "yukleme": 0, "genel": 0}
    sayac["yukleme"] = sayac.get("yukleme", 0) + yukleme
    sayac["genel"] = sayac.get("genel", 0) + genel
    return sayac
