@echo off
rem ================================================================
rem  MuMa Library - YouTube Video Uretici ve Yukleyici
rem  Windows kurulumu: projeyi D:\YouTube-Video-Uretici-Yukleyici
rem  klasorune kurar, gereken programlari yukler, masaustune kisayol koyar.
rem  Tekrar calistirmak guvenlidir: kurulu olanlari atlar, kodu gunceller.
rem ================================================================
chcp 65001 >nul
setlocal EnableExtensions
set "HEDEF=D:\YouTube-Video-Uretici-Yukleyici"
set "REPO=https://github.com/borgatelefondeneme-arch/makaleci.git"
set "DAL=claude/amazing-curie-agnntv"
set "YENIDEN="

echo.
echo  MuMa Library - YouTube Video Uretici ve Yukleyici kurulumu
echo  Hedef klasor: %HEDEF%
echo.

if not exist D:\ (
  echo D: surucusu bulunamadi. Bu dosyanin icindeki HEDEF satirini degistirin.
  pause & exit /b 1
)

where winget >nul 2>nul
if errorlevel 1 (
  echo "winget" bulunamadi. Microsoft Store'dan "App Installer" uygulamasini guncelleyin
  echo ya da Git, Node.js LTS, Python 3.12 ve FFmpeg'i elle kurun, sonra bu dosyayi tekrar calistirin.
  pause & exit /b 1
)

rem ---- 1) Gerekli programlar ----
call :kur git    Git.Git
call :kur node   OpenJS.NodeJS.LTS
call :kur py     Python.Python.3.12
call :kur ffmpeg Gyan.FFmpeg
if defined YENIDEN (
  echo.
  echo Yeni programlar kuruldu. Windows'un bunlari gormesi icin
  echo BU PENCEREYI KAPATIP MuMa-Kur.bat dosyasini BIR KEZ DAHA calistirin.
  pause & exit /b 0
)

rem ---- 2) Kodu indir ya da guncelle ----
if exist "%HEDEF%\.git" (
  echo Kod guncelleniyor...
  git -C "%HEDEF%" fetch origin %DAL% && git -C "%HEDEF%" checkout %DAL% && git -C "%HEDEF%" merge --ff-only FETCH_HEAD
) else (
  echo Kod indiriliyor. GitHub giris penceresi acilirsa hesabinizla giris yapin...
  git clone --branch %DAL% %REPO% "%HEDEF%"
)
if errorlevel 1 (
  echo Kod indirilemedi/guncellenemedi. Internet ve GitHub girisini kontrol edin.
  pause & exit /b 1
)

rem ---- 3) Video uretici paketleri ----
cd /d "%HEDEF%"
echo Video uretici paketleri kuruluyor (ilk seferde birkac dakika)...
call npm install --no-fund --no-audit
if errorlevel 1 (
  echo npm paketleri kurulamadi.
  pause & exit /b 1
)
if not exist ".env" copy ".env.example" ".env" >nul

rem ---- 4) Klasorler ----
for %%K in (videolar\uzun videolar\short videolar\yedek) do if not exist "%HEDEF%\%%K" mkdir "%HEDEF%\%%K"

rem ---- 5) Masaustu kisayollari ----
powershell -NoProfile -ExecutionPolicy Bypass -Command ^
  "$d=[Environment]::GetFolderPath('Desktop'); $s=New-Object -ComObject WScript.Shell;" ^
  "$k=$s.CreateShortcut(($d+'\YouTube Yukleyici.lnk')); $k.TargetPath='%HEDEF%\tools\yayinci\baslat.bat'; $k.WorkingDirectory='%HEDEF%\tools\yayinci'; $k.Save();" ^
  "$k=$s.CreateShortcut(($d+'\Video Uretici Klasoru.lnk')); $k.TargetPath='%HEDEF%'; $k.Save();" ^
  "$k=$s.CreateShortcut(($d+'\Video Onizleme (Studio).lnk')); $k.TargetPath='cmd.exe'; $k.Arguments='/k npm run studio'; $k.WorkingDirectory='%HEDEF%'; $k.Save()"

echo.
echo ================================================================
echo  Kurulum tamam.
echo   - Masaustunde "YouTube Yukleyici" kisayolu ile yukleyiciyi acin.
echo     Eski ayarlarinizi korumak icin eski yayinci klasorundeki "veri"
echo     klasorunu %HEDEF%\tools\yayinci\ icine kopyalayin.
echo   - Videolarinizi %HEDEF%\videolar\uzun ve \short klasorlerine koyun,
echo     yukleyicinin ayarlarinda bu klasorleri secin.
echo   - ElevenLabs anahtarini %HEDEF%\.env dosyasina yazin (gerekirse).
echo   - Claude ile birlikte calismak icin Claude masaustu uygulamasinda
echo     Code sekmesinden %HEDEF% klasorunu acin.
echo ================================================================
pause
exit /b 0

:kur
where %1 >nul 2>nul
if not errorlevel 1 (
  echo [hazir] %1
  exit /b 0
)
echo [kuruluyor] %2 ...
winget install --id %2 -e --accept-source-agreements --accept-package-agreements
set "YENIDEN=1"
exit /b 0
