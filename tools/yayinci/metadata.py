"""Başlık, açıklama, etiket ve Instagram metni üretimi.

Önce her zaman çalışan, internetsiz bir ŞABLON üretilir. Yapay zekâ (OpenRouter) açıksa yalnızca
yaratıcı parçalar (başlık, kanca cümlesi, kısa özet, ek etiketler) yapay zekâdan istenir; bölümler,
kaynaklar ve sözlük gibi bilgiler her zaman katalogdan birebir gelir. Yapay zekâ çıktısı
doğrulamadan geçemezse o alan için şablon kullanılır.

Bu dosya yalnızca standart kütüphaneyle de içe aktarılabilir (disa_aktar.py depoda bunu kullanır);
`requests` yalnızca yapay zekâ çağrısında yüklenir.
"""
from __future__ import annotations

import json
import logging
import re
from pathlib import Path

gunluk = logging.getLogger("yayinci")

UZUN_BASLIK_SINIRI = 70
SHORT_BASLIK_SINIRI = 60          # " #Shorts" bunun dışında
YOUTUBE_ACIKLAMA_SINIRI = 5000
ETIKET_TOPLAM_SINIRI = 500
INSTAGRAM_SINIRI = 2200
INSTAGRAM_HASHTAG_EN_AZ, INSTAGRAM_HASHTAG_EN_COK = 10, 20

YASAK_IFADELER = ["mucize", "kesin kanıt", "kanıtladı", "devrim", "şok", "inanılmaz", "akıl almaz",
                  "kimse bilmiyor", "hayatını değiştirecek", "%100", "yüzde yüz"]
IZINLI_KISALTMALAR = {"NASA", "NOAA", "DART", "SCN", "REM", "ATP", "DNA", "SPF", "CDC", "NIH", "ESA", "TÜBİTAK"}

GENIS_HASHTAGLER = ["bilim", "çocuklariçinbilim", "eğitim", "fenbilimleri", "bilimsel", "merak",
                    "eğiticivideo", "çocukgelişimi", "evdeeğitim", "ilkokul", "ortaokul",
                    "bilimeğlencelidir", "öğreniyorum", "keşfet", "reels"]

_EMOJI = re.compile(
    "[\U0001F000-\U0001FAFF☀-➿⬀-⯿⌀-⏿←-⇿〰〽㊗㊙]")


# ---------------------------------------------------------------- küçük yardımcılar

def emoji_say(metin: str) -> int:
    """Birleşik emojileri (ZWJ dizileri) tek sayar."""
    sayi, onceki_zwj = 0, False
    for c in metin:
        if c == "‍":
            onceki_zwj = True
            continue
        if _EMOJI.match(c):
            if not onceki_zwj:
                sayi += 1
        onceki_zwj = False
    return sayi


def tr_kucuk(metin: str) -> str:
    return metin.replace("I", "ı").replace("İ", "i").lower()


def tr_buyuk_bas(metin: str) -> str:
    if not metin:
        return metin
    ilk = {"i": "İ", "ı": "I"}.get(metin[0], metin[0].upper())
    return ilk + metin[1:]


def hashtag(metin: str) -> str:
    return re.sub(r"[^\w]", "", tr_kucuk(metin))


def bagiriyor_mu(metin: str) -> bool:
    """TAMAMI BÜYÜK HARF bağırma kontrolü (bilinen kısaltmalar hariç)."""
    harfler = [c for c in metin if c.isalpha()]
    if harfler and sum(c.isupper() for c in harfler) / len(harfler) > 0.5 and len(harfler) > 6:
        return True
    for kelime in re.findall(r"\w+", metin):
        if len(kelime) >= 5 and kelime.isupper() and kelime not in IZINLI_KISALTMALAR:
            return True
    return False


def yasak_ifade(metin: str) -> str | None:
    kucuk = tr_kucuk(metin)
    for ifade in YASAK_IFADELER:
        if ifade in kucuk:
            return ifade
    return None


def kisalt(metin: str, sinir: int) -> str:
    metin = metin.strip()
    if len(metin) <= sinir:
        return metin
    kesik = metin[: sinir - 1].rsplit(" ", 1)[0].rstrip(" ,.;:–-|")
    return kesik + "…"


def cumleler(metin: str, en_cok: int) -> str:
    parcalar = re.split(r"(?<=[.!?])\s+", (metin or "").strip())
    return " ".join(p for p in parcalar[:en_cok] if p)


def etiket_uzunlugu(etiketler: list[str]) -> int:
    """YouTube'un saydığı biçimde: boşluklu etiket tırnakla sayılır, aralara virgül girer."""
    return sum(len(e) + (2 if " " in e else 0) for e in etiketler) + max(len(etiketler) - 1, 0)


def etiketleri_sigdir(etiketler: list[str], sinir: int = ETIKET_TOPLAM_SINIRI) -> list[str]:
    sonuc, gorulen = [], set()
    for e in etiketler:
        e = re.sub(r"[<>,#]", "", str(e)).strip()
        if not e or len(e) > 100 or tr_kucuk(e) in gorulen:
            continue
        if etiket_uzunlugu(sonuc + [e]) > sinir:
            continue
        sonuc.append(e)
        gorulen.add(tr_kucuk(e))
    return sonuc


def sure_metni(saniye: int) -> str:
    s = int(saniye)
    return f"{s // 3600}:{s % 3600 // 60:02d}:{s % 60:02d}" if s >= 3600 else f"{s // 60}:{s % 60:02d}"


def bolumleri_duzelt(bolumler: list[dict], toplam_sure: float | None) -> list[dict]:
    """YouTube bölüm kuralları: ilk bölüm 0:00, en az 3 bölüm, her bölüm en az 10 sn.
    10 sn'den kısa bölümler bir sonrakiyle birleştirilir (başlangıç zamanı korunur, sonraki başlık alınır).
    Kurallar sağlanamazsa boş liste döner (açıklamada bölüm gösterilmez)."""
    temiz = sorted(({"saniye": int(b["saniye"]), "baslik": str(b["baslik"]).strip()} for b in bolumler
                    if b.get("baslik")), key=lambda b: b["saniye"])
    if not temiz:
        return []
    temiz[0]["saniye"] = 0
    sonuc: list[dict] = []
    for b in temiz:
        if sonuc and b["saniye"] - sonuc[-1]["saniye"] < 10:
            sonuc[-1]["baslik"] = b["baslik"]
            continue
        sonuc.append(dict(b))
    if toplam_sure and len(sonuc) > 1 and toplam_sure - sonuc[-1]["saniye"] < 10:
        sonuc.pop()
    if len(sonuc) < 3:
        return []
    for b in sonuc:
        b["zaman"] = sure_metni(b["saniye"])
    return sonuc


# ---------------------------------------------------------------- doğrulama

def dogrula_baslik(baslik: str, sinir: int) -> list[str]:
    hatalar = []
    if not baslik or not baslik.strip():
        return ["başlık boş"]
    if len(baslik) > sinir:
        hatalar.append(f"başlık {len(baslik)} karakter (sınır {sinir})")
    if emoji_say(baslik) > 1:
        hatalar.append("başlıkta birden fazla emoji var")
    if bagiriyor_mu(baslik):
        hatalar.append("başlık büyük harflerle bağırıyor")
    if "<" in baslik or ">" in baslik:
        hatalar.append("başlıkta < ya da > olamaz")
    if (y := yasak_ifade(baslik)):
        hatalar.append(f"abartılı ifade: {y}")
    return hatalar


def dogrula_youtube(meta: dict, tur: str) -> list[str]:
    hatalar = []
    if tur == "uzun":
        hatalar += dogrula_baslik(meta.get("baslik", ""), UZUN_BASLIK_SINIRI)
    else:
        baslik = meta.get("baslik", "")
        if not baslik.endswith(" #Shorts"):
            hatalar.append("Short başlığı ' #Shorts' ile bitmeli")
        hatalar += dogrula_baslik(baslik[: -len(" #Shorts")] if baslik.endswith(" #Shorts") else baslik,
                                  SHORT_BASLIK_SINIRI)
    aciklama = meta.get("aciklama", "")
    if not aciklama.strip():
        hatalar.append("açıklama boş")
    if len(aciklama.encode("utf-8")) > YOUTUBE_ACIKLAMA_SINIRI:
        hatalar.append("açıklama 5000 baytı aşıyor")
    if "<" in aciklama or ">" in aciklama:
        hatalar.append("açıklamada < ya da > olamaz")
    if etiket_uzunlugu(meta.get("etiketler", [])) > ETIKET_TOPLAM_SINIRI:
        hatalar.append("etiketler 500 karakteri aşıyor")
    # açıklamada bölüm varsa ilki 0:00 olmalı
    zamanlar = re.findall(r"^(\d{1,2}:\d{2}(?::\d{2})?)\s", aciklama, re.M)
    if zamanlar and zamanlar[0] not in ("0:00", "00:00"):
        hatalar.append("bölümler 0:00 ile başlamalı")
    return hatalar


def dogrula_instagram(metin: str) -> list[str]:
    hatalar = []
    if not metin.strip():
        hatalar.append("Instagram metni boş")
    if len(metin) > INSTAGRAM_SINIRI:
        hatalar.append("Instagram metni 2200 karakteri aşıyor")
    sayi = len(re.findall(r"#\w+", metin))
    if not INSTAGRAM_HASHTAG_EN_AZ <= sayi <= INSTAGRAM_HASHTAG_EN_COK:
        hatalar.append(f"hashtag sayısı {sayi} (10–20 olmalı)")
    return hatalar


# ---------------------------------------------------------------- şablonlar

def _kanal(profil: dict) -> dict:
    return profil.get("kanal") or {}


def _konu_kelimesi(bolum: dict) -> str:
    kelimeler = bolum.get("anahtarKelimeler") or []
    if kelimeler:
        return kelimeler[0]
    return re.sub(r"\s+(nasıl|neden|ne|nedir|hangi)\b.*$", "", bolum.get("soru", ""), flags=re.I).strip() or "bilim"


def _hashtagler(bolum: dict, profil: dict, adet: int = 3) -> list[str]:
    liste = [hashtag(_konu_kelimesi(bolum))] + [hashtag(h) for h in _kanal(profil).get("varsayilan_hashtagler", [])]
    sonuc = []
    for h in liste:
        if h and h not in sonuc:
            sonuc.append(h)
    return sonuc[:adet]


def _kanca(bolum: dict) -> str:
    soru, emoji = bolum.get("soru", ""), bolum.get("emoji", "")
    secenek = (bolum.get("bolumNo") or 0) % 3
    if secenek == 0:
        return f"{soru} Gel, birlikte keşfedelim! {emoji}".strip()
    if secenek == 1:
        return f"{emoji} {soru} Cevabı bu videoda!".strip()
    return f"Bugünün sorusu: {soru} {emoji}".strip()


def uzun_baslik_sablon(bolum: dict, profil: dict) -> str:
    soru, emoji = bolum.get("soru", "").strip(), bolum.get("emoji", "")
    kanal = _kanal(profil).get("ad", "")
    adaylar = []
    if emoji:
        adaylar += [f"{soru} {emoji} | Çocuklar İçin Bilim | {kanal}", f"{soru} {emoji} | Çocuklar İçin Bilim",
                    f"{soru} {emoji} | {kanal}", f"{soru} {emoji}"]
    adaylar += [f"{soru} | Çocuklar İçin Bilim", soru]
    for a in adaylar:
        a = a.replace("|  |", "|").strip(" |")
        if not dogrula_baslik(a, UZUN_BASLIK_SINIRI):
            return a
    return kisalt(soru, UZUN_BASLIK_SINIRI)


def uzun_aciklama(bolum: dict, profil: dict, kanca: str | None = None, ozet: str | None = None) -> str:
    kanal = _kanal(profil)
    parcalar = [kanca or _kanca(bolum), ozet or cumleler(bolum.get("aciklama", ""), 3)]
    if bolum.get("ogrendiklerimiz"):
        parcalar.append("Bu videoda öğrendiklerimiz:\n" + "\n".join(f"✓ {t}" for t in bolum["ogrendiklerimiz"]))
    bolumler = bolumleri_duzelt(bolum.get("bolumler") or [], bolum.get("sureSn"))
    if bolumler:
        parcalar.append("⏱️ Bölümler\n" + "\n".join(f"{b['zaman']} {b['baslik']}" for b in bolumler))
    sozluk_bolumu = ""
    if bolum.get("sozluk"):
        sozluk_bolumu = "📖 Sözlük\n" + "\n".join(f"• {s['terim']}: {s['anlam']}" for s in bolum["sozluk"])
        parcalar.append(sozluk_bolumu)
    kaynak_bolumu = ""
    if bolum.get("kaynaklar"):
        kaynak_bolumu = "📚 Kaynaklar\n" + "\n".join(
            f"• {k['kurum']} — {k['baslik']}: {k['url']}" for k in bolum["kaynaklar"])
        parcalar.append(kaynak_bolumu)
    if kanal.get("abone_cagri"):
        parcalar.append(kanal["abone_cagri"])
    parcalar.append(" ".join("#" + h for h in _hashtagler(bolum, profil)))
    metin = "\n\n".join(p for p in parcalar if p).replace("<", "‹").replace(">", "›")
    # Çok uzunsa önce sözlük, sonra kaynak adresleri kısaltılır.
    if len(metin.encode("utf-8")) > YOUTUBE_ACIKLAMA_SINIRI and sozluk_bolumu:
        metin = metin.replace("\n\n" + sozluk_bolumu, "")
    if len(metin.encode("utf-8")) > YOUTUBE_ACIKLAMA_SINIRI and kaynak_bolumu:
        kisa = "📚 Kaynaklar: " + ", ".join(k["kurum"] for k in bolum["kaynaklar"])
        metin = metin.replace(kaynak_bolumu, kisa)
    return metin


def uzun_etiketler(bolum: dict, profil: dict, ek: list[str] | None = None) -> list[str]:
    soru = bolum.get("soru", "").rstrip("?").strip()
    liste = [soru] + list(bolum.get("anahtarKelimeler") or []) + list(ek or []) \
        + list(_kanal(profil).get("varsayilan_etiketler") or []) \
        + [s["terim"] for s in (bolum.get("sozluk") or [])][:6]
    if bolum.get("sarkiAdi"):
        liste.append("bilim şarkısı")
    return etiketleri_sigdir(liste)


def short_baslik_sablon(bolum: dict, tur: str) -> str:
    bilgi = (bolum.get("shorts") or {}).get(tur) or {}
    konu = tr_buyuk_bas(_konu_kelimesi(bolum))
    emoji = bolum.get("emoji", "")
    if tur == "sarki":
        adaylar = []
        if bolum.get("sarkiAdi"):
            adaylar += [f"🎵 {bolum['sarkiAdi']} | {konu} şarkısı", f"🎵 {bolum['sarkiAdi']}"]
        adaylar += [f"🎵 {konu} şarkısı", "🎵 Bilim şarkısı"]
    else:
        adaylar = [bilgi.get("baslik", "")] if bilgi.get("baslik") else []
        if tur in ("short-1", "short"):
            adaylar += [f"{bolum.get('soru', '')} {emoji}".strip(), bolum.get("soru", "")]
        adaylar += [f"{konu} hakkında kısa bilgi {emoji}".strip(), f"{konu} hakkında kısa bilgi"]
    for a in adaylar:
        if a and not dogrula_baslik(a, SHORT_BASLIK_SINIRI):
            return a + " #Shorts"
    return kisalt(adaylar[-1], SHORT_BASLIK_SINIRI) + " #Shorts"


def short_aciklama(bolum: dict, tur: str, profil: dict, kanca: str | None = None, ozet: str | None = None) -> str:
    kanal = _kanal(profil)
    bilgi = (bolum.get("shorts") or {}).get(tur) or {}
    if not kanca:
        if tur == "sarki" and bolum.get("sarkiAdi"):
            kanca = f"🎵 {bolum['sarkiAdi']}: {bolum.get('soru', '')} sorusunun şarkısı!"
        else:
            kanca = bilgi.get("baslik") or bolum.get("soru", "")
    if not ozet:
        tekler = bolum.get("ogrendiklerimiz") or []
        ozet = (tekler[0].rstrip(".") + ".") if tekler else cumleler(bolum.get("aciklama", ""), 1)
    parcalar = [kanca, ozet]
    if kanal.get("ad"):
        parcalar.append(f"Konunun tamamı kanalımızda: {kanal['ad']}")
    if kanal.get("abone_cagri"):
        parcalar.append(kanal["abone_cagri"])
    parcalar.append(" ".join(["#Shorts"] + ["#" + h for h in _hashtagler(bolum, profil)]))
    return "\n\n".join(p for p in parcalar if p).replace("<", "‹").replace(">", "›")


def instagram_metni(bolum: dict, tur: str, profil: dict, kanca: str | None = None, ozet: str | None = None,
                    ek_hashtagler: list[str] | None = None) -> str:
    kanal = _kanal(profil)
    bilgi = (bolum.get("shorts") or {}).get(tur) or {}
    kanca = kanca or (bilgi.get("baslik") or f"{bolum.get('soru', '')} {bolum.get('emoji', '')}").strip()
    if not ozet:
        ozet = " ".join(t.rstrip(".") + "." for t in (bolum.get("ogrendiklerimiz") or [])[:2]) \
            or cumleler(bolum.get("aciklama", ""), 2)
    cagri = f"Tamamı YouTube'da: {kanal.get('ad')} 🎬" if kanal.get("ad") else "Tamamı YouTube kanalımızda 🎬"
    etiketler: list[str] = []
    for h in ([hashtag(k) for k in bolum.get("anahtarKelimeler") or []]
              + [hashtag(h) for h in ek_hashtagler or []]
              + [hashtag(s["terim"]) for s in (bolum.get("sozluk") or [])[:4]]
              + [hashtag(h) for h in kanal.get("varsayilan_hashtagler") or []]
              + GENIS_HASHTAGLER):
        if h and len(h) <= 40 and h not in etiketler:
            etiketler.append(h)
    etiketler = etiketler[:INSTAGRAM_HASHTAG_EN_COK]
    return f"{kanca}\n\n{ozet}\n\n{cagri}\n\n" + " ".join("#" + h for h in etiketler)


# ---------------------------------------------------------------- katalogsuz (genel) şablon

def dosyadan_bolum(dosya_adi: str, yan: dict | None, profil: dict) -> dict:
    """Katalog yoksa dosya adından (ve yan dosyadan) şablonların kullanacağı bir 'bölüm' kurar."""
    from katalog import normalize  # yerel içe aktarma
    import unicodedata
    govde = unicodedata.normalize("NFC", Path(dosya_adi).stem)  # macOS dosya adları ayrışık (NFD) gelir
    govde = re.sub(r"\s*\(\d+\)\s*$", "", govde)
    govde = re.sub(r"[_\s-]*(short[_\s-]?[12]|sarki|şarkı|shorts?)$", "", govde, flags=re.I)
    if re.search(r"[^\x00-\x7f]|\s", govde):
        soru = govde.strip()
    else:
        soru = tr_buyuk_bas(govde.replace("-", " ").replace("_", " ").strip())
    kelimeler = [w for w in re.findall(r"\w+", tr_kucuk(soru)) if len(w) > 3][:4]
    bolum = {"slug": normalize(govde), "soru": soru, "aciklama": "", "ogrendiklerimiz": [], "sozluk": [],
             "kaynaklar": [], "bolumler": [], "anahtarKelimeler": kelimeler, "emoji": "", "shorts": {}}
    if yan:
        if yan.get("baslik"):
            bolum["soru"] = yan["baslik"]
        if yan.get("aciklama"):
            bolum["aciklama"] = yan["aciklama"]
    return bolum


# ---------------------------------------------------------------- yapay zekâ (OpenRouter)

OPENROUTER_URL = "https://openrouter.ai/api/v1/chat/completions"

SISTEM_ISTEMI = """Sen bir YouTube kanalı için başlık ve açıklama yazan yardımcısın.
Kanal tanımı ve üslup: {tanim}
Yazı dili: {dil}

KURALLAR (hepsine uy):
- Yalnızca sana verilen KAYNAK BİLGİ içindeki olguları kullan. Yeni bilgi, sayı, tarih, isim, rekor UYDURMA.
- KAYNAK BİLGİDE olmayan hiçbir rakam yazma.
- Merak uyandır ama yanıltma: tık tuzağı, abartı ("mucize", "şok", "inanılmaz", "kesin kanıtladı", "devrim") yok.
- TAMAMI BÜYÜK HARF kelime kullanma. Başlıkta en fazla 1 emoji.
- İzleyici çocuk olabilir: dil sıcak, saygılı, korkutmayan ve yaşa uygun olsun; kimseyle alay etme.
- Başlık sınırı: {baslik_siniri} karakter. "#Shorts" yazma, onu biz ekleriz.
- Yanıtın YALNIZCA şu alanları içeren tek bir JSON nesnesi olsun, başka metin yok:
  {{"baslik": "...", "kanca": "tek cümlelik merak uyandıran giriş", "ozet": "{ozet_cumle} cümlelik özet",
    "etiketler": ["en fazla 10 kısa arama etiketi"], "hashtagler": ["en fazla 8 hashtag, # işaretsiz"]}}
"""


def _kaynak_metni(bolum: dict) -> str:
    alanlar = {k: bolum.get(k) for k in ("soru", "aciklama", "ogrendiklerimiz", "sozluk", "sarkiAdi",
                                          "anahtarKelimeler") if bolum.get(k)}
    if bolum.get("shorts"):
        alanlar["shortBasliklari"] = {k: v.get("baslik") for k, v in bolum["shorts"].items() if v.get("baslik")}
    return json.dumps(alanlar, ensure_ascii=False)


def json_ayikla(metin: str) -> dict | None:
    metin = re.sub(r"^```(?:json)?|```$", "", (metin or "").strip(), flags=re.M).strip()
    bas, son = metin.find("{"), metin.rfind("}")
    if bas < 0 or son <= bas:
        return None
    try:
        veri = json.loads(metin[bas: son + 1])
    except json.JSONDecodeError:
        return None
    return veri if isinstance(veri, dict) else None


_SAYI = re.compile(r"\d+(?:[.,]\d+)*")


def uydurma_sayi_var(metin: str, kaynak: str) -> bool:
    """Metindeki her sayı kaynakta da (tam sayı olarak) geçmeli."""
    kaynaktakiler = set(_SAYI.findall(kaynak))
    return any(s not in kaynaktakiler for s in _SAYI.findall(metin))


def yz_alanlarini_dogrula(veri: dict, tur: str, kaynak: str) -> dict:
    """Geçerli alanları döndürür; geçersiz alanlar atılır (yerine şablon kullanılır)."""
    temiz: dict = {}
    sinir = UZUN_BASLIK_SINIRI if tur == "uzun" else SHORT_BASLIK_SINIRI
    baslik = str(veri.get("baslik") or "").replace("#Shorts", "").strip()
    if baslik and not dogrula_baslik(baslik, sinir) and not uydurma_sayi_var(baslik, kaynak):
        temiz["baslik"] = baslik
    for alan, sinir_k in (("kanca", 200), ("ozet", 600)):
        deger = str(veri.get(alan) or "").strip()
        if (deger and len(deger) <= sinir_k and not bagiriyor_mu(deger) and not yasak_ifade(deger)
                and not uydurma_sayi_var(deger, kaynak) and "<" not in deger and ">" not in deger
                and emoji_say(deger) <= 2):
            temiz[alan] = deger
    for alan in ("etiketler", "hashtagler"):
        liste = veri.get(alan)
        if isinstance(liste, list):
            iyi = [str(x).strip().lstrip("#") for x in liste
                   if isinstance(x, (str, int)) and str(x).strip() and len(str(x)) <= 40
                   and not yasak_ifade(str(x)) and not uydurma_sayi_var(str(x), kaynak)]
            if iyi:
                temiz[alan] = iyi[:10]
    return temiz


def yz_iste(bolum: dict, tur: str, profil: dict, post=None) -> dict:
    """OpenRouter'dan yaratıcı alanları ister. Anahtar yoksa ya da hata olursa {} döner."""
    yz = profil.get("yz") or {}
    if not yz.get("acik") or not yz.get("anahtar"):
        return {}
    if post is None:
        import requests  # yalnızca burada gerekli
        post = requests.post
    kaynak = _kaynak_metni(bolum)
    sistem = SISTEM_ISTEMI.format(
        tanim=_kanal(profil).get("tanim") or "Genel bir YouTube kanalı.",
        dil=profil.get("dil", "tr"),
        baslik_siniri=UZUN_BASLIK_SINIRI if tur == "uzun" else SHORT_BASLIK_SINIRI,
        ozet_cumle="2-3" if tur == "uzun" else "1",
    )
    tur_adi = {"uzun": "uzun YouTube videosu", "sarki": "konuyu özetleyen şarkının YouTube Shorts klibi"}.get(
        tur, "YouTube Shorts kısa videosu")
    kullanici = f"Video türü: {tur_adi}\nKAYNAK BİLGİ (JSON):\n{kaynak}"
    modeller = [m for m in (yz.get("model"), yz.get("yedek_model")) if m]
    for model in dict.fromkeys(modeller):
        for json_modu in (True, False):
            govde = {"model": model, "temperature": 0.6,
                     "messages": [{"role": "system", "content": sistem}, {"role": "user", "content": kullanici}]}
            if json_modu:
                govde["response_format"] = {"type": "json_object"}
            try:
                yanit = post(OPENROUTER_URL, json=govde, timeout=yz.get("zaman_asimi", 60), headers={
                    "Authorization": f"Bearer {yz['anahtar']}",
                    "X-Title": "Yayinci",
                })
            except Exception as e:  # noqa: BLE001 - ağ hatası: şablona düş
                gunluk.warning("Yapay zekâya ulaşılamadı (%s): %s", model, type(e).__name__)
                break
            if yanit.status_code == 400 and json_modu:
                continue  # model JSON modunu desteklemiyor olabilir; düz istemle dene
            if yanit.status_code != 200:
                gunluk.warning("Yapay zekâ yanıtı %s (%s); şablon kullanılacak.", yanit.status_code, model)
                break
            try:
                icerik = yanit.json()["choices"][0]["message"]["content"]
            except (KeyError, IndexError, TypeError, ValueError):
                gunluk.warning("Yapay zekâ yanıtı okunamadı (%s).", model)
                break
            veri = json_ayikla(icerik)
            if veri is None:
                gunluk.warning("Yapay zekâ JSON döndürmedi (%s).", model)
                break
            temiz = yz_alanlarini_dogrula(veri, tur, kaynak)
            if temiz:
                temiz["model"] = model
                return temiz
            gunluk.warning("Yapay zekâ çıktısı kurallara uymadı (%s); şablon kullanılacak.", model)
            break
    return {}


# ---------------------------------------------------------------- ana giriş

def uret(bolum: dict, tur: str, profil: dict, yan: dict | None = None, yz_kullan: bool = True, post=None) -> dict:
    """Bir video için YouTube + Instagram metinlerini üretir.

    Dönen sözlük: baslik, aciklama, etiketler, instagram, kaynak ("yan dosya" / "yapay zekâ" / "şablon"),
    uyarilar (liste).
    """
    yz = yz_iste(bolum, tur, profil, post=post) if yz_kullan else {}
    kaynak = "yapay zekâ + katalog" if yz else "şablon"
    if tur == "uzun":
        baslik = yz.get("baslik") or uzun_baslik_sablon(bolum, profil)
        aciklama = uzun_aciklama(bolum, profil, kanca=yz.get("kanca"), ozet=yz.get("ozet"))
        etiketler = uzun_etiketler(bolum, profil, ek=yz.get("etiketler"))
    else:
        baslik = (yz["baslik"] + " #Shorts") if yz.get("baslik") else short_baslik_sablon(bolum, tur)
        aciklama = short_aciklama(bolum, tur, profil, kanca=yz.get("kanca"), ozet=yz.get("ozet"))
        etiketler = uzun_etiketler(bolum, profil, ek=(yz.get("etiketler") or []) + ["Shorts"])
    instagram = instagram_metni(bolum, tur, profil, kanca=yz.get("kanca"),
                                ek_hashtagler=yz.get("hashtagler"))
    meta = {"baslik": baslik, "aciklama": aciklama, "etiketler": etiketler, "instagram": instagram,
            "kaynak": kaynak, "uyarilar": []}
    if yz.get("model"):
        meta["model"] = yz["model"]

    if yan and not yan.get("bolum"):  # elle yazılmış yan dosya her şeyin önüne geçer
        if yan.get("baslik"):
            b = str(yan["baslik"]).strip()
            if tur != "uzun" and "#shorts" not in b.lower():
                b = b + " #Shorts"
            meta["baslik"] = b
        if yan.get("aciklama"):
            meta["aciklama"] = str(yan["aciklama"]).strip()
        if yan.get("etiketler"):
            meta["etiketler"] = etiketleri_sigdir(list(yan["etiketler"]))
        if yan.get("instagram"):
            meta["instagram"] = str(yan["instagram"]).strip()
        meta["kaynak"] = "yan dosya"

    meta["uyarilar"] = dogrula_youtube(meta, tur) + dogrula_instagram(meta["instagram"])
    if meta["uyarilar"] and meta["kaynak"] != "yan dosya" and yz:
        # Yapay zekâ parçaları bir kuralı bozduysa tamamen şablona dön.
        return uret(bolum, tur, profil, yan=None, yz_kullan=False)
    return meta


def ana_link_ekle(aciklama: str, url: str, profil: dict) -> str:
    """Short açıklamasının en üstüne ana videonun bağlantısını koyar (bir kez)."""
    if not url or url in aciklama:
        return aciklama
    satir = (_kanal(profil).get("ana_video_satiri") or "▶ Tamamı: {url}").replace("{url}", url)
    yeni = f"{satir}\n\n{aciklama}"
    while len(yeni.encode("utf-8")) > YOUTUBE_ACIKLAMA_SINIRI and "\n\n" in yeni:
        yeni = yeni.rsplit("\n\n", 1)[0]
    return yeni
