"""YouTube Data API v3: hesap bağlama (OAuth), devam ettirilebilir yükleme, yorum, kanal bilgisi.

Google kütüphaneleri yalnızca gerektiğinde yüklenir; böylece testler ve katalog araçları
bu paketler olmadan da çalışır.
"""
from __future__ import annotations

import json
import logging
import random
import time
from pathlib import Path
from typing import Callable

import ayarlar

gunluk = logging.getLogger("yayinci")

KAPSAM_YUKLE = "https://www.googleapis.com/auth/youtube.upload"
KAPSAM_OKU = "https://www.googleapis.com/auth/youtube.readonly"
KAPSAM_YORUM = "https://www.googleapis.com/auth/youtube.force-ssl"
TEKRAR_EDILECEK_DURUMLAR = {500, 502, 503, 504}
EN_FAZLA_DENEME = 8
PARCA_BOYUTU = 8 * 1024 * 1024


class YouTubeHatasi(Exception):
    """Kullanıcıya gösterilecek Türkçe açıklamalı hata."""


class KotaHatasi(YouTubeHatasi):
    pass


def kapsamlar(profil: dict) -> list[str]:
    liste = [KAPSAM_YUKLE, KAPSAM_OKU]
    if profil.get("youtube", {}).get("short_yorum"):
        liste.append(KAPSAM_YORUM)
    return liste


def token_yolu(profil_id: str) -> Path:
    return ayarlar.profil_dizini(profil_id) / "token.json"


def bagli_mi(profil_id: str) -> bool:
    return token_yolu(profil_id).is_file()


def verilen_kapsamlar(profil_id: str) -> list[str]:
    veri = ayarlar.json_oku(token_yolu(profil_id), {}) or {}
    return veri.get("scopes") or []


def hesap_bagla(profil_id: str, profil: dict) -> str:
    """Tarayıcıda Google izin sayfasını açar ve jetonu veri/ içine kaydeder. Kanal adını döndürür."""
    from google_auth_oauthlib.flow import InstalledAppFlow

    yol = Path(profil["youtube"].get("client_secret") or "").expanduser()
    if not yol.is_file():
        raise YouTubeHatasi("client_secret.json dosyası bulunamadı. Ayarlar sekmesinde dosyanın yerini yazın.")
    try:
        bilgi = json.loads(yol.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as e:
        raise YouTubeHatasi(f"client_secret.json okunamadı: {e}") from e
    if "installed" not in bilgi:
        raise YouTubeHatasi("Bu dosya 'Masaüstü uygulaması' (Desktop app) türünde bir OAuth istemcisi değil. "
                            "Google Cloud'da yeni bir 'Desktop app' istemcisi oluşturun.")
    akis = InstalledAppFlow.from_client_secrets_file(str(yol), scopes=kapsamlar(profil))
    kimlik = akis.run_local_server(
        host="localhost", port=0, open_browser=True,
        authorization_prompt_message="Tarayıcıda Google hesabınızı seçip izin verin...",
        success_message="Bağlantı tamam! Bu sekmeyi kapatıp yayıncıya dönebilirsiniz.",
        prompt="consent", access_type="offline",
    )
    ayarlar.json_yaz(token_yolu(profil_id), json.loads(kimlik.to_json()))
    try:
        return kanal_bilgisi(servis(profil_id)).get("ad", "")
    except Exception:  # noqa: BLE001
        return ""


def baglantiyi_kes(profil_id: str) -> None:
    yol = token_yolu(profil_id)
    if yol.exists():
        yol.unlink()


def servis(profil_id: str):
    from google.auth.transport.requests import Request
    from google.oauth2.credentials import Credentials
    from googleapiclient.discovery import build

    yol = token_yolu(profil_id)
    if not yol.is_file():
        raise YouTubeHatasi("YouTube hesabı bağlı değil. Ayarlar sekmesinde 'YouTube hesabını bağla' düğmesine basın.")
    kimlik = Credentials.from_authorized_user_file(str(yol))
    if not kimlik.valid:
        if kimlik.expired and kimlik.refresh_token:
            try:
                kimlik.refresh(Request())
            except Exception as e:  # noqa: BLE001
                raise YouTubeHatasi("Google oturumu yenilenemedi; hesabı yeniden bağlayın. "
                                    "(Test modundaki uygulamalarda izin 7 günde bir sona erebilir.)") from e
            ayarlar.json_yaz(yol, json.loads(kimlik.to_json()))
        else:
            raise YouTubeHatasi("Google oturumu geçersiz; hesabı yeniden bağlayın.")
    return build("youtube", "v3", credentials=kimlik, cache_discovery=False)


def kanal_bilgisi(yt) -> dict:
    yanit = yt.channels().list(part="snippet,contentDetails", mine=True).execute()
    ogeler = yanit.get("items") or []
    if not ogeler:
        return {}
    k = ogeler[0]
    return {"id": k["id"], "ad": k["snippet"].get("title", ""),
            "yuklemeler": k.get("contentDetails", {}).get("relatedPlaylists", {}).get("uploads")}


def son_yuklemeler(yt, adet: int = 50) -> list[dict]:
    """Kanalın son yüklemeleri (başlık + kimlik); yarıda kalmış yüklemeleri doğrulamak için."""
    kanal = kanal_bilgisi(yt)
    if not kanal.get("yuklemeler"):
        return []
    yanit = yt.playlistItems().list(part="snippet", playlistId=kanal["yuklemeler"], maxResults=min(adet, 50)).execute()
    return [{"video_id": o["snippet"]["resourceId"]["videoId"], "baslik": o["snippet"]["title"]}
            for o in yanit.get("items") or []]


def govde_olustur(meta: dict, profil: dict, publish_at: str | None) -> dict:
    yt = profil.get("youtube") or {}
    durum = {
        "privacyStatus": "private" if publish_at else "public",
        "selfDeclaredMadeForKids": bool(yt.get("cocuklar_icin", False)),
        "containsSyntheticMedia": bool(yt.get("yapay_icerik", False)),
        "embeddable": True,
    }
    if publish_at:
        durum["publishAt"] = publish_at
    return {
        "snippet": {
            "title": meta["baslik"],
            "description": meta["aciklama"],
            "tags": meta.get("etiketler") or [],
            "categoryId": str(yt.get("kategori") or "27"),
            "defaultLanguage": yt.get("dil") or "tr",
            "defaultAudioLanguage": yt.get("ses_dili") or "tr",
        },
        "status": durum,
    }


def _hata_nedeni(hata) -> tuple[int, str]:
    durum = getattr(getattr(hata, "resp", None), "status", 0) or 0
    neden = ""
    try:
        icerik = json.loads(hata.content.decode("utf-8"))
        neden = (icerik.get("error", {}).get("errors") or [{}])[0].get("reason", "") or icerik.get("error", {}).get("status", "")
    except Exception:  # noqa: BLE001
        pass
    return int(durum), neden


def yukle(yt, dosya: Path, govde: dict, ilerleme: Callable[[float], None] | None = None,
          bekle: Callable[[float], None] = time.sleep) -> str:
    """Dosyayı parça parça (devam ettirilebilir) yükler, ağ hatalarında bekleyip yeniden dener.
    Video kimliğini döndürür."""
    from googleapiclient.errors import HttpError
    from googleapiclient.http import MediaFileUpload
    import httplib2

    medya = MediaFileUpload(str(dosya), chunksize=PARCA_BOYUTU, resumable=True, mimetype="video/*")
    istek = yt.videos().insert(part="snippet,status", body=govde, media_body=medya, notifySubscribers=True)
    yanit, deneme = None, 0
    while yanit is None:
        try:
            durum, yanit = istek.next_chunk()
            if durum and ilerleme:
                ilerleme(durum.progress())
            deneme = 0
        except HttpError as e:
            kod, neden = _hata_nedeni(e)
            if kod in TEKRAR_EDILECEK_DURUMLAR:
                deneme += 1
            elif neden in ("quotaExceeded", "uploadLimitExceeded", "dailyLimitExceeded", "rateLimitExceeded"):
                raise KotaHatasi(f"YouTube kotası/yükleme sınırı doldu ({neden}). Yarın yeniden denenecek.") from e
            elif kod in (401, 403):
                raise YouTubeHatasi(f"YouTube izin hatası ({kod} {neden}). Hesabı yeniden bağlamayı deneyin.") from e
            else:
                raise YouTubeHatasi(f"YouTube yüklemeyi reddetti ({kod} {neden}).") from e
        except (httplib2.HttpLib2Error, ConnectionError, TimeoutError, OSError) as e:
            deneme += 1
            gunluk.warning("Ağ hatası (%s), yeniden denenecek.", type(e).__name__)
        if deneme:
            if deneme > EN_FAZLA_DENEME:
                raise YouTubeHatasi("Yükleme defalarca ağ hatası verdi; daha sonra yeniden denenecek.")
            sure = min(2 ** deneme, 120) + random.random()
            bekle(sure)
    if "id" not in yanit:
        raise YouTubeHatasi(f"Beklenmeyen yanıt: {yanit}")
    if ilerleme:
        ilerleme(1.0)
    return yanit["id"]


def kapak_yukle(yt, video_id: str, resim: Path) -> None:
    from googleapiclient.http import MediaFileUpload
    yt.thumbnails().set(videoId=video_id, media_body=MediaFileUpload(str(resim))).execute()


def yorum_ekle(yt, video_id: str, metin: str) -> str:
    """Videoya üst düzey yorum ekler (sabitleme API ile yapılamaz). Yorum kimliğini döndürür."""
    yanit = yt.commentThreads().insert(part="snippet", body={
        "snippet": {"videoId": video_id, "topLevelComment": {"snippet": {"textOriginal": metin}}}
    }).execute()
    return yanit.get("id", "")


def video_url(video_id: str, short: bool = False) -> str:
    return f"https://youtube.com/shorts/{video_id}" if short else f"https://www.youtube.com/watch?v={video_id}"


def studio_url(video_id: str) -> str:
    return f"https://studio.youtube.com/video/{video_id}/edit"
