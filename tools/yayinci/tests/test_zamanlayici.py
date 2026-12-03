import copy
from datetime import date, datetime, timezone
from zoneinfo import ZoneInfo

import ayarlar
import zamanlayici as zm

IST = ZoneInfo("Europe/Istanbul")
TAKVIM = ayarlar.PROFIL_VARSAYILAN["takvim"]


def ist(y, a, g, s, d=0):
    return datetime(y, a, g, s, d, tzinfo=IST)


def test_rfc3339_utc():
    assert zm.rfc3339_utc(ist(2026, 12, 7, 17, 0)) == "2026-12-07T14:00:00Z"
    assert zm.rfc3339_utc(ist(2026, 12, 7, 1, 30)) == "2026-12-06T22:30:00Z"


def test_gun_saatleri_ve_gunde_en_fazla():
    plan = {"gunler": {"0": ["19:00", "12:30", "bozuk", "08:00"]}, "gunde_en_fazla": 2}
    assert [t.strftime("%H:%M") for t in zm.gun_saatleri(plan, date(2026, 12, 7))] == ["08:00", "12:30"]  # pazartesi
    assert zm.gun_saatleri(plan, date(2026, 12, 8)) == []


def _isler(konular, shortlar=("short-1", "sarki", "short-2")):
    uzun = [zm.PlanIsi(f"y:{k}:uzun", k, "uzun", (0, n, k)) for n, k in enumerate(konular)]
    short = [zm.PlanIsi(f"y:{k}:{t}", k, t, (0, n, k)) for n, k in enumerate(konular) for t in shortlar]
    return uzun, short


def test_varsayilan_ritim_gunde_bir_uzun_bir_short_ayni_konu():
    simdi = ist(2026, 12, 7, 9, 0)  # pazartesi sabah
    uzun, short = _isler(["a", "b", "c"])
    s = zm.takvim_ata(uzun, short, [], TAKVIM, IST, simdi)
    at = s.atamalar
    assert at["y:a:uzun"] == ist(2026, 12, 7, 17, 0)
    assert at["y:a:short-1"] == ist(2026, 12, 7, 19, 0)  # uzundan 2 saat sonra, aynı konu
    assert at["y:b:uzun"] == ist(2026, 12, 8, 17, 0)
    assert at["y:b:short-1"] == ist(2026, 12, 8, 19, 0)
    assert at["y:c:uzun"] == ist(2026, 12, 9, 17, 0)
    # uzun videolar bitince kalan Short'lar en yeni konudan başlayarak sabit saatlere yerleşir
    assert at["y:c:sarki"] == ist(2026, 12, 10, 19, 0)
    assert at["y:c:short-2"] == ist(2026, 12, 11, 19, 0)
    assert at["y:b:sarki"] == ist(2026, 12, 12, 12, 30)  # cumartesi sabit saat
    assert not s.atanamayanlar


def test_hafta_sonu_saatleri():
    simdi = ist(2026, 12, 12, 8, 0)  # cumartesi
    uzun, short = _isler(["a"], shortlar=("short-1",))
    s = zm.takvim_ata(uzun, short, [], TAKVIM, IST, simdi)
    assert s.atamalar["y:a:uzun"] == ist(2026, 12, 12, 10, 30)
    assert s.atamalar["y:a:short-1"] == ist(2026, 12, 12, 12, 30)


def test_gecmis_saat_atlanir_ve_en_erken_30_dk():
    simdi = ist(2026, 12, 7, 16, 45)  # 17:00'a 15 dk var -> bugünkü saat kaçtı
    uzun, short = _isler(["a"], shortlar=())
    s = zm.takvim_ata(uzun, short, [], TAKVIM, IST, simdi)
    assert s.atamalar["y:a:uzun"] == ist(2026, 12, 8, 17, 0)


def test_gunde_iki_short_ayni_konudan_once():
    takvim = copy.deepcopy(TAKVIM)
    takvim["shorts"]["gunde_en_fazla"] = 2
    uzun, short = _isler(["a", "b"])
    s = zm.takvim_ata(uzun, short, [], takvim, IST, ist(2026, 12, 7, 9, 0))
    assert s.atamalar["y:a:short-1"] == ist(2026, 12, 7, 19, 0)
    assert s.atamalar["y:a:sarki"] == ist(2026, 12, 7, 21, 0)
    assert s.atamalar["y:b:short-1"] == ist(2026, 12, 8, 19, 0)


def test_kalanlar_kapaliysa_yalniz_gunun_konusu():
    takvim = copy.deepcopy(TAKVIM)
    takvim["shorts"]["kalanlari_kullan"] = False
    uzun, short = _isler(["a", "b"])
    s = zm.takvim_ata(uzun, short, [], takvim, IST, ist(2026, 12, 7, 9, 0))
    assert set(s.atamalar) == {"y:a:uzun", "y:a:short-1", "y:b:uzun", "y:b:short-1"}
    assert "y:a:sarki" in s.atanamayanlar


def test_dolu_saatler_ve_yayinlanmis_konu():
    # 'a' konusu dün yayınlandı (defterde), bugün 17:00 'x' dolu
    dolular = [zm.Dolu("a", "uzun", ist(2026, 12, 6, 10, 30)), zm.Dolu("x", "uzun", ist(2026, 12, 7, 17, 0)),
               zm.Dolu("x", "short-1", ist(2026, 12, 7, 19, 0))]
    uzun = [zm.PlanIsi("y:b:uzun", "b", "uzun", (0, 2, "b"))]
    short = [zm.PlanIsi("y:a:sarki", "a", "sarki", (0, 1, "a"))]
    s = zm.takvim_ata(uzun, short, dolular, TAKVIM, IST, ist(2026, 12, 7, 9, 0))
    assert s.atamalar["y:b:uzun"] == ist(2026, 12, 8, 17, 0)
    # 'a'nın kalan Short'u ancak uzun videosuz bir günde ya da fazladan Short saatinde çıkar; burada
    # her gün bir uzun video olduğundan 8 Aralık'ta 'b'nin short'u olmadığı için kalan kullanılır
    assert s.atamalar["y:a:sarki"] == ist(2026, 12, 8, 19, 0)


def test_short_sabit_saat_uzundan_once_olamaz():
    takvim = copy.deepcopy(TAKVIM)
    takvim["shorts"]["mod"] = "sabit_saat"
    takvim["shorts"]["gunler"] = {str(g): ["12:30", "19:00"] for g in range(7)}
    takvim["shorts"]["gunde_en_fazla"] = 2
    uzun, short = _isler(["a"], shortlar=("short-1",))
    s = zm.takvim_ata(uzun, short, [], takvim, IST, ist(2026, 12, 7, 9, 0))
    assert s.atamalar["y:a:short-1"] == ist(2026, 12, 7, 19, 0)


def test_yetim_shortlar_uzun_video_yoksa_yayinlanir():
    short = [zm.PlanIsi("y:k:short", "k", "short", (1, 0, "k"))]
    s = zm.takvim_ata([], short, [], TAKVIM, IST, ist(2026, 12, 7, 9, 0))
    assert s.atamalar["y:k:short"] == ist(2026, 12, 7, 19, 0)


def test_basit_ata_instagram():
    plan = {"gunler": {str(g): ["19:30"] for g in range(7)}, "gunde_en_fazla": 1}
    isler = [zm.PlanIsi(f"i{n}", "a", "short-1") for n in range(3)]
    s = zm.basit_ata(isler, plan, [ist(2026, 12, 7, 19, 30)], IST, ist(2026, 12, 7, 9, 0))
    assert [s.atamalar[f"i{n}"].day for n in range(3)] == [8, 9, 10]


def test_yukleme_zamani():
    slot = datetime(2026, 12, 10, 14, 0, tzinfo=timezone.utc)
    assert zm.yukleme_zamani_mi(slot, "zamanli", datetime(2026, 12, 7, tzinfo=timezone.utc), 10)
    assert not zm.yukleme_zamani_mi(slot, "zamanli", datetime(2026, 11, 20, tzinfo=timezone.utc), 10)
    assert not zm.yukleme_zamani_mi(slot, "zamanli", datetime(2026, 12, 10, 13, 50, tzinfo=timezone.utc), 10)
    assert zm.gecikti_mi(slot, "zamanli", datetime(2026, 12, 10, 13, 50, tzinfo=timezone.utc))
    assert not zm.yukleme_zamani_mi(slot, "hemen", datetime(2026, 12, 10, 13, 0, tzinfo=timezone.utc), 10)
    assert zm.yukleme_zamani_mi(slot, "hemen", datetime(2026, 12, 10, 14, 1, tzinfo=timezone.utc), 10)


def test_kota_pasifik_gunu_ile_sifirlanir():
    ayar = {"gunluk_yukleme_kotasi": 10000, "yukleme_birim": 1600, "gunluk_en_fazla_yukleme": 20}
    simdi = datetime(2026, 12, 7, 12, 0, tzinfo=timezone.utc)  # Pasifik: 7 Aralık 04:00
    sayac = {}
    assert zm.kalan_yukleme(ayar, sayac, simdi) == 6
    for _ in range(6):
        sayac = zm.kota_harca(sayac, simdi, yukleme=1)
    assert zm.kalan_yukleme(ayar, sayac, simdi) == 0
    ertesi = datetime(2026, 12, 8, 8, 1, tzinfo=timezone.utc)  # Pasifik 8 Aralık 00:01
    assert zm.kalan_yukleme(ayar, sayac, ertesi) == 6
    yeni = {"gunluk_yukleme_kotasi": 100, "yukleme_birim": 1, "gunluk_en_fazla_yukleme": 6}
    assert zm.kalan_yukleme(yeni, {}, simdi) == 6
