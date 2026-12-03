"""Instagram Reels: Graph API ile otomatik paylaşım ya da elle paylaşım için dışa aktarma.

Otomatik yol (Meta'nın belgelediği devam ettirilebilir yükleme):
  1. POST https://graph.facebook.com/<sürüm>/<IG_ID>/media   media_type=REELS, upload_type=resumable, caption
  2. POST https://rupload.facebook.com/ig-api-upload/<sürüm>/<KONTEYNER_ID>
        başlıklar: Authorization: OAuth <jeton>, offset: 0, file_size: <bayt>; gövde: dosyanın kendisi
  3. GET  /<KONTEYNER_ID>?fields=status_code   -> FINISHED olana kadar beklenir
  4. POST /<IG_ID>/media_publish  creation_id=<KONTEYNER_ID>
Bu yol gerçek hesapla burada denenemedi; hatalar açık Türkçe mesajlarla döner.
"""
from __future__ import annotations

import logging
import shutil
import time
from pathlib import Path
from typing import Callable

gunluk = logging.getLogger("yayinci")


class InstagramHatasi(Exception):
    pass


def yapilandirildi(profil: dict) -> bool:
    ig = profil.get("instagram") or {}
    return bool(ig.get("acik") and ig.get("hesap_id") and ig.get("erisim_anahtari"))


def _graph(profil: dict) -> str:
    ig = profil["instagram"]
    host = (ig.get("graph_host") or "graph.facebook.com").strip().strip("/")
    return f"https://{host}/{(ig.get('api_surumu') or 'v23.0').strip()}"


def _hata_metni(yanit) -> str:
    try:
        hata = yanit.json().get("error", {})
        return f"{hata.get('message', '')} (kod {hata.get('code')}, {hata.get('type', '')})"
    except Exception:  # noqa: BLE001
        return f"HTTP {yanit.status_code}"


def reels_yayinla(profil: dict, dosya: Path, aciklama: str, oturum=None,
                  bekle: Callable[[float], None] = time.sleep, en_fazla_bekleme_sn: int = 600,
                  ilerleme: Callable[[float], None] | None = None) -> dict:
    """Reels paylaşır; {'media_id', 'konteyner_id'} döndürür."""
    if oturum is None:
        import requests
        oturum = requests.Session()
    ig = profil["instagram"]
    jeton, hesap = ig["erisim_anahtari"], ig["hesap_id"]
    taban = _graph(profil)
    dosya = Path(dosya)
    boyut = dosya.stat().st_size

    # 1) konteyner
    y = oturum.post(f"{taban}/{hesap}/media", data={
        "media_type": "REELS", "upload_type": "resumable", "caption": aciklama,
        "share_to_feed": "true", "access_token": jeton,
    }, timeout=60)
    if y.status_code != 200 or "id" not in y.json():
        raise InstagramHatasi("Reels konteyneri oluşturulamadı: " + _hata_metni(y)
                              + ". Hesap kimliğini, jetonu ve 'instagram_content_publish' iznini kontrol edin.")
    konteyner = y.json()["id"]
    yukleme_adresi = y.json().get("uri") or f"https://rupload.facebook.com/ig-api-upload/{(ig.get('api_surumu') or 'v23.0')}/{konteyner}"

    # 2) dosyayı yükle
    if ilerleme:
        ilerleme(0.05)
    with open(dosya, "rb") as f:
        y = oturum.post(yukleme_adresi, data=f, timeout=600, headers={
            "Authorization": f"OAuth {jeton}", "offset": "0", "file_size": str(boyut),
            "Content-Type": "application/octet-stream",
        })
    if y.status_code != 200:
        raise InstagramHatasi("Video Instagram'a yüklenemedi: " + _hata_metni(y))
    if ilerleme:
        ilerleme(0.6)

    # 3) işlenmesini bekle
    gecen = 0
    while True:
        y = oturum.get(f"{taban}/{konteyner}", params={"fields": "status_code,status", "access_token": jeton}, timeout=60)
        durum = y.json().get("status_code") if y.status_code == 200 else None
        if durum == "FINISHED":
            break
        if durum in ("ERROR", "EXPIRED"):
            raise InstagramHatasi(f"Instagram videoyu işleyemedi ({durum}): {y.json().get('status', '')}. "
                                  "Reels için 9:16, 3–90 sn, MP4/H.264 önerilir.")
        if gecen >= en_fazla_bekleme_sn:
            raise InstagramHatasi("Instagram videoyu zamanında işlemedi; bir sonraki turda yeniden denenecek.")
        bekle(30)
        gecen += 30

    # 4) yayınla
    y = oturum.post(f"{taban}/{hesap}/media_publish", data={"creation_id": konteyner, "access_token": jeton}, timeout=60)
    if y.status_code != 200 or "id" not in y.json():
        raise InstagramHatasi("Reels yayınlanamadı: " + _hata_metni(y))
    if ilerleme:
        ilerleme(1.0)
    return {"media_id": y.json()["id"], "konteyner_id": konteyner}


def kalici_baglanti(profil: dict, media_id: str, oturum=None) -> str:
    if oturum is None:
        import requests
        oturum = requests
    try:
        y = oturum.get(f"{_graph(profil)}/{media_id}",
                       params={"fields": "permalink", "access_token": profil["instagram"]["erisim_anahtari"]}, timeout=30)
        return y.json().get("permalink", "")
    except Exception:  # noqa: BLE001
        return ""


def elle_disa_aktar(dosya: Path, aciklama: str, hedef_klasor: Path, ad: str) -> dict:
    """Elle paylaşım için: <hedef>/<ad>.mp4 kopyası + <ad>.txt açıklama dosyası."""
    hedef_klasor.mkdir(parents=True, exist_ok=True)
    video = hedef_klasor / f"{ad}{Path(dosya).suffix.lower()}"
    if not video.exists():
        shutil.copy2(dosya, video)
    metin = hedef_klasor / f"{ad}.txt"
    metin.write_text(aciklama + "\n", encoding="utf-8")
    return {"video": str(video), "metin": str(metin)}
