# Yayıncı — YouTube ve Instagram için otomatik yayın aracı

Bilgisayarınızdaki video klasörlerini tarar, her video için başlık, açıklama ve etiket hazırlar,
videoları belirlediğiniz takvime göre YouTube'a (ve isterseniz Instagram Reels'e) yükler.
Aynı videoyu **asla iki kez yüklemez**. Yüklenen dosyayı yedek klasörüne taşır ya da kopyalar.

Araç yalnızca **sizin bilgisayarınızda** çalışır. Ayarlar, şifreler ve kayıtlar uygulamanın yanındaki
`veri/` klasöründe durur; hiçbir yere gönderilmez (YouTube, Instagram ve isterseniz OpenRouter dışında).

İçindekiler:
1. [Kurulum ve açma](#1-kurulum-ve-açma)
2. [İlk ayarlar: klasörler](#2-klasörler)
3. [YouTube bağlantısı (Google Cloud kurulumu)](#3-youtube-bağlantısı)
4. [Yapay zekâ ile metin üretimi (OpenRouter)](#4-yapay-zekâ-ile-metin-openrouter)
5. [Takvim nasıl çalışır?](#5-takvim-nasıl-çalışır)
6. [Kuyruk, onay ve yükleme](#6-kuyruk-onay-ve-yükleme)
7. [Short'ları ana videoya bağlamak](#7-shortları-ana-videoya-bağlamak)
8. [“Çocuklara özel” ayarı](#8-çocuklara-özel-ayarı)
9. [Instagram Reels](#9-instagram-reels)
10. [Dosya adları ve eşleştirme](#10-dosya-adları-ve-eşleştirme)
11. [Profiller ve başka kanallar](#11-profiller-ve-başka-kanallar)
12. [Bilgisayar açılınca kendiliğinden çalıştırma](#12-arayüzsüz-çalıştırma-görev-zamanlayıcı--cron)
13. [YouTube kotası](#13-youtube-kotası)
14. [Sorun giderme](#14-sorun-giderme)
15. [Geliştiriciler için](#15-geliştiriciler-için)

---

## 1. Kurulum ve açma

**Gerekenler:** Python 3.10 veya üstü ve internet bağlantısı. `ffprobe` (FFmpeg) varsa adı belirsiz
dosyalar süreye göre önerilir; yoksa da araç çalışır.

### Windows
1. <https://www.python.org/downloads/> adresinden Python'u indirip kurun. Kurulumun ilk ekranında
   **“Add python.exe to PATH”** kutusunu işaretleyin.
2. `yayinci` klasöründeki **`baslat.bat`** dosyasına çift tıklayın.
   İlk açılışta gerekli paketler kurulur (birkaç dakika). Sonra tarayıcıda arayüz açılır.
3. Siyah pencere açık kaldığı sürece araç çalışır. Kapatırsanız yüklemeler durur
   (zamanlı modda önceden yüklenmiş videolar yine de YouTube tarafından yayınlanır).

### macOS
1. <https://www.python.org/downloads/> adresinden macOS yükleyicisini kurun.
2. **`baslat.command`** dosyasına çift tıklayın. “Tanımlanamayan geliştirici” uyarısı çıkarsa dosyaya
   sağ tıklayıp **Aç**'ı seçin. Açılmazsa Terminal'de bir kez şunu çalıştırın:
   `chmod +x baslat.command` (dosyayı Terminal penceresine sürükleyerek yolunu yazabilirsiniz).

### Linux
1. Python ve venv paketini kurun (Ubuntu/Debian: `sudo apt install python3 python3-venv`).
2. Terminal'de: `./baslat.sh`

Arayüz adresi: <http://127.0.0.1:8765>. Tarayıcı kendiliğinden açılmazsa bu adresi yazın.

---

## 2. Klasörler

**Ayarlar** sekmesinde üç klasörün tam yolunu yapıştırın ve her birinin yanındaki **Kontrol et**'e basın:

| Klasör | Ne konur? |
|---|---|
| Uzun videolar | Normal (yatay) videolar |
| Shorts | Dikey kısa videolar (`..._short-1.mp4`, `..._short-2.mp4`, `..._sarki.mp4`) |
| Yedek | Yüklenen dosyalar buraya taşınır ya da kopyalanır |

Yolu nasıl kopyalarım?
- **Windows:** Dosya Gezgini'nde klasöre Shift + sağ tık → **Yol olarak kopyala**. Başındaki ve sonundaki tırnakları silin.
- **macOS:** Finder'da klasörü seçin, **⌥ Option + ⌘ Cmd + C**.

**Taşı / kopyala:** “taşı” seçiliyse yüklenen video kaynak klasörden yedeğe gider (klasör kendiliğinden
temizlenir). “kopyala” seçiliyse asıl dosya yerinde kalır; araç onu yine tanır ve bir daha yüklemez.

---

## 3. YouTube bağlantısı

YouTube'a yükleme yapabilmek için Google'dan ücretsiz bir “uygulama kimliği” almanız gerekir.
Bir kez yapılır, yaklaşık 15 dakika sürer.

### 3.1 Google Cloud projesi
1. <https://console.cloud.google.com/> adresine **kanalın sahibi olan Google hesabıyla** girin.
2. Üstteki proje seçiciden **Yeni Proje** → bir ad verin (ör. `kanal-yayinci`) → **Oluştur**.

### 3.2 YouTube Data API v3'ü açın
1. Sol menü → **API'ler ve Hizmetler → Kitaplık**.
2. “YouTube Data API v3” arayın → **Etkinleştir**.

### 3.3 OAuth izin ekranı
1. **API'ler ve Hizmetler → OAuth izin ekranı** (yeni arayüzde “Google Auth Platform”).
2. Kullanıcı türü: **Harici (External)** → Oluştur.
3. Uygulama adı (ör. “Kanal Yayıncı”), destek e-postası ve geliştirici e-postası olarak kendi adresinizi yazın.
4. **Kapsamlar** adımını atlayabilirsiniz (araç izinleri kendisi ister).
5. **Test kullanıcıları (Audience → Test users)** bölümüne kanalın Google hesabını ekleyin.
6. Yayın durumu **Test (Testing)** olarak kalabilir.

> **Önemli — 7 günlük oturum:** Uygulama “Test” durumundayken Google'ın verdiği oturum 7 gün sonra
> geçersiz olur ve araç “hesabı yeniden bağlayın” der. Bundan kurtulmak için aynı sayfada
> **Uygulamayı yayınla (Publish app / In production)** düğmesine basabilirsiniz. Uygulama doğrulanmamış
> kalır; bağlanırken “Google bu uygulamayı doğrulamadı” uyarısı çıkar → **Gelişmiş → (uygulama adı)
> sayfasına git** diyerek devam edersiniz. Bu, kendi hesabınız için güvenlidir (uygulamayı yazan ve
> kullanan sizsiniz).

### 3.4 Masaüstü OAuth istemcisi
1. **API'ler ve Hizmetler → Kimlik bilgileri → Kimlik bilgisi oluştur → OAuth istemci kimliği**.
2. Uygulama türü: **Masaüstü uygulaması (Desktop app)** → Oluştur.
3. **JSON'u indir**. Dosyayı güvenli bir yere koyun (ör. `Belgeler/yayinci/client_secret.json`).
   Bu dosyayı kimseyle paylaşmayın.

### 3.5 Araca bağlayın
1. **Ayarlar → YouTube** bölümüne `client_secret.json` dosyasının tam yolunu yazın.
2. **YouTube hesabını bağla**'ya basın. Tarayıcıda Google sayfası açılır: hesabı seçin, izin verin.
   “Bağlantı tamam” yazısını görünce sekmeyi kapatın.
3. Ayarlar sayfasında “✅ YouTube bağlı: (kanal adı)” görünür.

İstenen izinler: video yükleme (`youtube.upload`), kanal bilgisini okuma (`youtube.readonly`) ve
“Short'a ana video yorumu ekle” açıksa yorum yazma (`youtube.force-ssl`). Yorum ayarını sonradan
açarsanız hesabı yeniden bağlayın.

### 3.6 “Doğrulanmamış API projeleri yalnızca gizli yükleyebilir” kuralı (audit)
Google 28 Temmuz 2020'de şu kuralı getirmişti: *2020'den sonra açılmış, denetimden (YouTube API
Services audit) geçmemiş projelerle yüklenen videolar “gizli” kalır.* Bu, kendi hesabı için araç yazan
herkesi etkiliyordu; çözümü “YouTube API Services – Audit and Quota Extension Form” ile denetim istemekti.

**Güncel durum (Aralık 2026'da kontrol edildi):** YouTube Data API'nin
[değişiklik geçmişine](https://developers.google.com/youtube/v3/revision_history) göre
**2 Kasım 2026** itibarıyla bu kısıtlama kaldırıldı: doğrulanmamış projelerden yüklenen videolar artık
gizliye kilitlenmiyor. Yine de:
- İlk yüklemeden sonra YouTube Studio'da videonun durumuna bakın. Video planlanan saatte herkese açık
  olmuyorsa ya da “kilitli/gizli” uyarısı varsa, Google'ın
  [denetim ve kota formu](https://support.google.com/youtube/contact/yt_api_form) ile başvurun.
- Google kuralları değiştirebilir; yukarıdaki sayfa en güncel kaynaktır.

---

## 4. Yapay zekâ ile metin (OpenRouter)

Araç, yapay zekâ olmadan da çalışır: her video için kuralları bilinen hazır bir **şablon** kullanır.
Yapay zekâ açıksa başlık ve giriş cümleleri biraz daha çeşitli olur.

1. <https://openrouter.ai/> → ücretsiz hesap açın.
2. Sağ üst menü → **Keys → Create Key** → anahtarı kopyalayın (`sk-or-...` ile başlar).
3. **Ayarlar → Metin üretimi** bölümüne yapıştırın.
4. **Model:** varsayılan `meta-llama/llama-3.3-70b-instruct:free`. **Yedek model:** `openrouter/free`
   (o an uygun bir ücretsiz modeli kendisi seçer). Ücretsiz modellerin adları zamanla değişebilir;
   güncel liste için openrouter.ai/models sayfasında “free” filtresini kullanın.

Güvenlik kuralları (yapay zekâya söylenir **ve** çıktısı denetlenir):
- Bölüm bilgilerinde olmayan hiçbir bilgi ve **sayı** kabul edilmez. Katalogda geçmeyen bir rakam yazarsa o metin atılır.
- Abartı (“mucize”, “şok”, “inanılmaz”, “kesin kanıtladı”…) ve TAMAMI BÜYÜK HARF yasak; başlıkta en fazla 1 emoji.
- Uzun başlık en çok 70, Short başlığı en çok 60 karakter (+ ` #Shorts`); etiketlerin toplamı 500 karakteri aşamaz.
- Bölümler (0:00 ile başlar), kaynaklar ve sözlük her zaman katalogdan **birebir** yazılır.
- Kurala uymayan çıktı olursa o video için şablon kullanılır. Anahtar yoksa ya da internet yoksa da şablon kullanılır.

---

## 5. Takvim nasıl çalışır?

Varsayılan günlük ritim:

| Gün | Ne yayınlanır? |
|---|---|
| 1. gün | 1. konunun **uzun videosu** (hafta içi 17:00, hafta sonu 10:30) + **2 saat sonra** aynı konunun **1. Short'u** |
| 2. gün | 2. konunun uzun videosu + aynı konunun Short'u |
| … | … |

- Konular, katalogdaki bölüm sırasına göre gider (katalog yoksa dosya adı sırasıyla).
- Bir konunun Short sırası: `short-1, sarki, short-2` (değiştirilebilir).
- “Günde en fazla Short” 2 ya da 3 yapılırsa fazladan saatlerde önce **aynı konunun** diğer Short'ları,
  sonra **en son yayınlanmış konuların** kalan Short'ları çıkar.
- Uzun video olmayan günlerde (ya da uzun videolar bitince) kalan Short'lar sabit Short saatlerinde
  (hafta içi 19:00, hafta sonu 12:30) yayınlanır.
- Uzun videosu hiç olmayan (ör. daha önce elle yayınlanmış konunun) Short'ları yalnızca uzun video
  olmayan günlerde çıkar.

**Bu saatler neden seçildi?** Türkiye'de 7–14 yaş için okul çıkışı (16:00–19:00) ve hafta sonu
öğleden önce izlenme yüksek olur. Bunlar yalnızca **başlangıç değerleridir**: birkaç hafta sonra
YouTube Studio → Analytics → **Kitle → İzleyicilerinizin YouTube'da olduğu zamanlar** grafiğine bakıp
saatleri değiştirin. Saat dilimi varsayılan olarak `Europe/Istanbul`.

### Yükleme biçimi
- **Zamanlı (varsayılan, önerilir):** video önceden **gizli** yüklenir ve `publishAt` (yayın saati)
  verilir; saati gelince **YouTube kendisi** yayınlar. Bilgisayarınız o saatte kapalı olsa da olur.
  Araç en fazla “kaç gün önceden” ayarı kadar ileriye yükler (varsayılan 10 gün).
- **Hemen:** saati gelince yüklenir ve hemen herkese açık olur. Bu modda bilgisayar o saatte açık olmalı.
- Bilgisayar kapalı kaldığı için saati kaçan işler **konu bütünlüğüyle** bir sonraki boş güne kaydırılır.

---

## 6. Kuyruk, onay ve yükleme

1. **Kuyruk / Takvim** sekmesi → **Planla**. Araç klasörleri tarar, daha önce yüklenmemiş videoları
   bulur, metinlerini hazırlar ve takvime yerleştirir. (“Yapay zekâsız, hızlı” düğmesi şablonla hemen hazırlar.)
2. Her satırda **Düzenle** ile başlık, açıklama, etiket ve yayın zamanını görebilir, değiştirebilirsiniz.
3. **Onayla** (ya da **Hepsini onayla**). Onaylanmayan iş yüklenmez. Ayarlarda **Otomatik onay**
   açıksa bu adım atlanır.
4. Uygulama açık kaldıkça her dakika saati gelen işlere bakılır. Hemen denemek için **Şimdi çalıştır**.
5. Yükleme sırasında ilerleme çubuğu görünür. Ağ koparsa araç bekleyip kaldığı yerden dener;
   tekrar tekrar hata olursa 15 dk, 30 dk, 1 saat… sonra yeniden dener, 5 hatadan sonra durur ve “hata”
   gösterir (Onayla ile yeniden başlatılır).
6. Başarılı yüklemeden sonra: **Yüklenenler** defterine yazılır (video kimliği, adres, zaman, dosya
   özeti, başlık), dosya yedek klasörüne taşınır/kopyalanır, Günlük'e kaydedilir.

**Neden iki kez yüklemez?** Her dosyanın içeriğinden bir “parmak izi” (SHA-256) çıkarılır ve konu +
türüyle birlikte deftere yazılır. Dosyanın adı değişse ya da başka klasöre kopyalansa da tanınır.
Uygulama yükleme sırasında kapanırsa, bir sonraki açılışta kanaldaki son yüklemelere bakılır; video
oradaysa deftere yazılır, yoksa yeniden yüklenir.

---

## 7. Short'ları ana videoya bağlamak

- Short'un açıklamasının **en üstüne** ana videonun adresi yazılır: `▶ Tamamı: https://…`
- Short yayına çıktıktan sonra ana videonun adresi **yorum olarak** eklenir (ayar; varsayılan açık).
  Yorumu **sabitlemek** API ile yapılamaz: isterseniz Studio'da yorumun yanındaki ⋮ → Sabitle.
- Short'un altında çıkan **“İlgili video”** bağlantısı YouTube Data API ile ayarlanamıyor
  (Google'ın video kaynak belgesinde böyle bir alan yok; Aralık 2026'da kontrol edildi). Bu yüzden
  **Yüklenenler** sekmesinde her Short için bir hatırlatma çıkar: **Studio'da aç** → “İlgili video”
  alanında ana videoyu seçin (ana video adresini **Kopyala** düğmesiyle alabilirsiniz).
- Ana video bu araçla yüklenmediyse (ör. önceden elle yayınladıysanız), Short'un **Düzenle**
  penceresine ana videonun adresini yazın.
- Ana video henüz yüklenmediyse Short bekler; ana videodan önce yüklenmez.

---

## 8. “Çocuklara özel” ayarı

Varsayılan: **kapalı** (`selfDeclaredMadeForKids: false`). Açarsanız YouTube o videoda yorumları,
kişiselleştirilmiş reklamları, bildirim zilini, mini oynatıcıyı, oynatma listesine kaydetmeyi ve bazı
başka özellikleri kapatır; Short'lara ana video yorumu da eklenemez. ABD'deki COPPA kuralları gereği
videolarınız asıl olarak çocuklara yönelikse bunu doğru beyan etmek **kanal sahibinin yasal
sorumluluğudur**. Karar sizindir; emin değilseniz YouTube Yardım'daki “Çocuklara özel içerik
belirleme” sayfasını okuyun. Bu ayar YouTube Studio'da kanal düzeyinde de yapılabilir.

“Değiştirilmiş/yapay içerik” beyanı (`containsSyntheticMedia`) da ayarlarda; gerçekçi görünen yapay
içerik için gerekir, çizgi film/animasyon için genelde gerekmez. Bu da sizin kararınızdır.

---

## 9. Instagram Reels

**Instagram** sekmesinde açın. Her Short için Instagram metni hazırlanır: giriş cümlesi, 1–2 cümle,
“Tamamı YouTube'da: (kanal adı)” ve 10–20 hashtag (genel + konuya özel karışık). Instagram'ın kendi
takvimi ve kendi “yüklenenler” defteri vardır; hiçbir Reels iki kez hazırlanmaz/paylaşılmaz.

### A) Elle paylaşım (kurulum gerekmez)
Hesap bilgileri boşsa araç, her Short'un kopyasını ve metnini (`.txt`) dışa aktarma klasörüne koyar
(boşsa `veri/profiller/<profil>/instagram_hazir/`). Dosya adının başındaki tarih-saat, paylaşmanız
önerilen zamandır (ör. `2026-12-07_1930_tsunami-nasil-olusur_short-1.mp4`). Telefona aktarıp paylaşın,
metni `.txt` dosyasından kopyalayın, sonra araçta **Paylaştım**'a basın.

### B) Otomatik paylaşım (Instagram Graph API)
Bu yol Meta'nın kuralları nedeniyle biraz uğraştırır ve bilgisayarın paylaşım saatinde açık olmasını
ister (Instagram API'si ileri tarihli paylaşım desteklemez). Adımlar:

1. **Profesyonel hesap:** Instagram → Ayarlar → Hesap türü ve araçlar → **Profesyonel hesaba geç**
   (İşletme ya da İçerik üreticisi). Kişisel hesaplar API ile paylaşım yapamaz.
2. **Facebook Sayfası:** Instagram hesabını bir Facebook Sayfasına bağlayın (Hesaplar Merkezi ya da
   Sayfa ayarları → Bağlı hesaplar → Instagram).
3. **Meta uygulaması:** <https://developers.facebook.com/> → **Uygulamalarım → Uygulama oluştur** →
   türü **İşletme** → ürün olarak **Instagram** ekleyin.
4. **Erişim anahtarı (token):** Araçlar → **Graph API Gezgini** → uygulamanızı seçin → izinler:
   `instagram_basic`, `instagram_content_publish`, `pages_read_engagement` (İşletme Yöneticisi
   kullanıyorsanız ayrıca `ads_management`, `ads_read`) → **Generate Access Token**.
   Bu kısa ömürlüdür: **Access Token Debugger** sayfasında **Extend Access Token** ile yaklaşık
   **60 günlük** anahtara çevirin. Süre dolmadan yenilemeniz gerekir.
5. **IG ID:** Graph API Gezgini'nde `me/accounts?fields=instagram_business_account` sorgusunu
   çalıştırın; çıkan `instagram_business_account.id` uzun bir sayıdır.
6. Araçta **Instagram** sekmesine IG ID'yi ve anahtarı yazıp **Kaydet**.

Araç Meta'nın belgelediği “devam ettirilebilir” Reels yüklemesini kullanır: konteyner oluşturma
(`media_type=REELS`, `upload_type=resumable`) → dosyayı `rupload.facebook.com`'a gönderme → işlenmesini
bekleme → `media_publish`. Meta hesapları 24 saatte en fazla 100 API paylaşımıyla sınırlar.

> Bu otomatik yol gerçek bir hesapla **denenemedi**. Hata olursa Günlük'te Meta'nın hata mesajı
> Türkçe açıklamayla görünür; en sık nedenler: süresi dolmuş anahtar, eksik izin, kişisel hesap,
> yanlış IG ID. Sorun çözülemezse elle paylaşım yoluna dönmek için anahtarı silmeniz yeter.

---

## 10. Dosya adları ve eşleştirme

Araç her dosyanın hangi konuya ait olduğunu şu sırayla bulur:

1. Videonun yanında aynı adlı `.json` / `.txt` **yan dosya** varsa ondaki “konu”.
2. Arayüzde elle yaptığınız eşleştirme.
3. **Dosya adı**: büyük/küçük harf, Türkçe harfler (ç→c, ğ→g, ı→i, ö→o, ş→s, ü→u, â→a), noktalama ve
   boşluklar yok sayılır. Hepsi aynı konuya gider:
   `tsunami-nasil-olusur.mp4`, `Tsunami nasıl oluşur.mp4`, `Tsunami nasıl oluşur?.mp4`,
   `2026-11-18-tsunami-nasil-olusur.mp4`.
4. **Aynı dosya:** katalogda videonun parmak izi varsa `video.mp4`, `video (1).mp4` gibi adlar da tanınır.
5. **Benzer ad:** küçük yazım hataları (%88 ve üstü benzerlik) kendiliğinden eşleşir; daha düşük
   benzerlikler yalnızca **öneri** olarak gösterilir.
6. **Süre:** `ffprobe` kuruluysa videonun süresi katalogdakiyle karşılaştırılıp öneri yapılır.

Short dosyalarının sonu türü belirtir: `_short-1`, `_short-2`, `_sarki` (şarkı klibi).

Tanınamayan dosyalar **Kuyruk / Takvim → Eşleşmeyen dosyalar** bölümünde çıkar: listeden konuyu ve
türü seçip **Eşleştir**'e basın. “Dosyayı konu adıyla yeniden adlandır” işaretliyse dosya
`<konu>.mp4` / `<konu>_short-1.mp4` olarak yeniden adlandırılır.

---

## 11. Profiller ve başka kanallar

Üstteki **Profil** menüsünden **+ Yeni profil** ile başka bir kanal/proje ekleyebilirsiniz. Her profilin
kendi klasörleri, YouTube hesabı, takvimi, dili, varsayılan etiketleri, metin üslubu ve (isteğe bağlı)
kataloğu vardır. Aynı `client_secret.json` dosyası birden çok profilde kullanılabilir.

Katalog olmayan profillerde metinler şuradan gelir:
- **Yan dosya** (önerilir): `video.mp4`'ün yanına `video.json` koyun:
  ```json
  {"baslik": "Fırında mercimek köftesi", "aciklama": "Tarif açıklaması…",
   "etiketler": ["tarif", "köfte"], "hashtagler": ["yemek"], "konu": "mercimek-koftesi",
   "tur": "uzun", "instagram": "İsteğe bağlı Instagram metni"}
  ```
  ya da `video.txt`: ilk satır başlık, `Etiketler: a, b` ve `Hashtagler: #x #y` satırları, gerisi açıklama.
  Elle yazılmış yan dosya her şeyin önüne geçer.
- Yan dosya yoksa **dosya adı** + profildeki **Kanal tanımı / üslup** metni (yapay zekâya verilir).
  Yapay zekâ yoksa dosya adından basit bir şablon kurulur.

Short'ları uzun videoyla eşleştirmek için aynı konu adını kullanın: `mercimek-koftesi.mp4` (uzun) ve
`mercimek-koftesi_short-1.mp4` (Short).

**MuMa Library** profili hazır gelir ve `katalog.json` dosyasını kullanır: 48 bölümün soruları,
özetleri, öğrendiklerimiz, sözlük, kaynaklar, bölüm zamanları, süreleri ve Short başlıkları buradadır.
#1 (Gökyüzü neden mavi?) taslak sesle üretildiği için `yayinla: false` olarak işaretlidir ve atlanır.

---

## 12. Arayüzsüz çalıştırma (Görev Zamanlayıcı / cron)

Uygulamayı açık tutmak istemiyorsanız, belirli saatlerde tek tur çalıştırabilirsiniz:

```
python yayinci.py --bir-kez            # saati gelenleri yükle, çık
python yayinci.py --bir-kez --planla   # önce klasörleri tara, sonra yükle
python yayinci.py --bir-kez --profil muma-library
```
(`.venv` içindeki Python'u kullanın: Windows'ta `.venv\Scripts\python.exe`, macOS/Linux'ta `.venv/bin/python`.)

- **Windows – Görev Zamanlayıcı:** Görev oluştur → Tetikleyici: “Her gün, 1 saatte bir yinele” →
  Eylem: Program `C:\...\yayinci\.venv\Scripts\python.exe`, bağımsız değişken
  `yayinci.py --bir-kez --planla`, **Başlangıç yeri** `C:\...\yayinci`.
  “Otomatik onay” açık değilse yeni videolar onayınızı bekler.
- **macOS / Linux – cron:** `crontab -e` ile:
  `17 * * * * cd /yol/yayinci && .venv/bin/python yayinci.py --bir-kez --planla >> veri/cron.log 2>&1`
- Zamanlı modda günde bir kez çalıştırmak yeterlidir; YouTube videoları saatinde kendisi yayınlar.

---

## 13. YouTube kotası

- Google'ın güncel belgelerine göre (1 Haziran 2026 değişikliği; Aralık 2026'da kontrol edildi)
  `videos.insert` (yükleme) **kendi kota kovasında**dır: yükleme başına 1 birim, varsayılan günde
  100 yükleme. Diğer işlemler (kanal bilgisi, yorum = 50 birim) günlük 10.000 birimlik genel kovadan düşer.
- Eski projelerde/eski belgelerde “günde 10.000 birim, yükleme başına ~1.600 birim” (yani günde
  ~6 yükleme) yazar. Kendi sınırınızı Google Cloud Console → **IAM ve Yönetici → Kotalar** sayfasında
  görün ve **Ayarlar → YouTube kotası**'na yazın.
- Ayrıca bir **güvenlik sınırı** vardır (varsayılan günde en fazla 6 yükleme). Kuyruk sayfası “bugün
  daha kaç yükleme yapılabilir” tahminini gösterir.
- Kota her gün **ABD Pasifik saatiyle gece yarısı** (Türkiye saatiyle 10:00 ya da 11:00) sıfırlanır.
  Kota dolarsa araç o gün durur, ertesi gün devam eder.

---

## 14. Sorun giderme

| Belirti | Ne yapmalı? |
|---|---|
| “client_secret.json bulunamadı” | Ayarlardaki yol doğru mu? Tırnak işareti kalmış olabilir. |
| “Desktop app türünde değil” | Google Cloud'da yeni bir **Masaüstü uygulaması** OAuth istemcisi oluşturun. |
| “access_denied” / “Erişim engellendi” | OAuth izin ekranında hesabınızı **Test kullanıcısı** olarak ekleyin. |
| Her hafta “hesabı yeniden bağlayın” | Uygulama “Test” durumunda; 3.3'teki notu okuyun. |
| “quotaExceeded” | Günlük kota doldu; ertesi gün kendiliğinden devam eder. |
| Video yüklendi ama gizli kaldı | Studio'da durumuna bakın; 3.6'daki audit notunu okuyun. |
| Dosya “Eşleşmeyen dosyalar”da | Konuyu listeden seçin ya da dosyayı konu adıyla yeniden adlandırın. |
| “Bu port kullanılamadı” | Uygulama zaten açık; tarayıcıda <http://127.0.0.1:8765> adresini açın. |
| Yapay zekâ metni gelmiyor | Anahtarı kontrol edin; ücretsiz model kaldırılmış olabilir (modeli `openrouter/free` yapın). Araç bu arada şablonla çalışır. |
| Instagram hatası | Günlük'teki Meta mesajına bakın; anahtar 60 günde bir yenilenmeli. |

Ayrıntılar için **Günlük (log)** sekmesine bakın. Günlükte şifreler ve anahtarlar yazılmaz.

Yedek/taşıma: `veri/` klasörü tüm ayarları, defterleri ve YouTube oturumunu içerir. Başka bilgisayara
geçerken bu klasörü de taşıyın; **kimseyle paylaşmayın**.

---

## 15. Geliştiriciler için

Modüller: `ayarlar.py` (profiller, JSON, günlük), `katalog.py` (dosya↔bölüm eşleştirme),
`metadata.py` (şablon + OpenRouter + doğrulama), `zamanlayici.py` (takvim, publishAt, kota),
`youtube.py`, `instagram.py`, `motor.py` (planlama/yükleme/yedekleme), `web.py` (Flask arayüzü),
`yayinci.py` (giriş). Arayüz tek sayfa: `arayuz/index.html`. Arayüz yalnızca `127.0.0.1`'de dinler;
POST isteklerinde `X-Yayinci: 1` başlığı aranır (başka sitelerden gelen isteklere karşı).

Depoda (makaleci) çalıştırılan yardımcılar:
- `python3 tools/yayinci/katalog_olustur.py` — `episodes/*/03_script.json`, `out/yayin.md`,
  `05_voice.json`, `tools/shorts/*.json` ve (varsa) videoların parmak izlerinden `katalog.json` üretir.
  `--hashsiz` ile parmak izi hesaplanmaz (hızlı). Yeni bölüm eklenince yeniden çalıştırın; yeni
  konuların anahtar kelimelerini betikteki `KONU` sözlüğüne ekleyin.
- `python3 tools/yayinci/disa_aktar.py <hedef>` — her bölümün videosunu `<hedef>/<konu>.mp4`, Short'larını
  `<hedef>/shorts/<konu>_short-1.mp4` olarak kopyalar ve yanına katalog bilgisini taşıyan `.json` yan
  dosyası yazar. `--deneme`, `--sadece <konu>`, `--yan-dosya-yok`, `--taslaklar-dahil` seçenekleri var.

Testler (ağ kullanmaz):
```
python -m pip install -r requirements-test.txt
python -m pytest -q tests
```
