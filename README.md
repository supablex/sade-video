# Sade Video 1.8

Türkçe Brave/Chromium Manifest V3 video indirme uzantısı ve macOS native messaging yardımcısı.

Kullanım ve kurulum: **BASLA.html** dosyasını aç. Ardından **Kur.command** çalıştır.

## Mimari

- content.js: <video> üzerine gelince kapalı Shadow DOM içinde kalite menüsü. iframe desteği. Kaynak URL'si çözümlenemezse sayfa URL'sine geri dönüş.
- popup.js: bağlantıdan analiz, iş listesi, ilerleme, iptal ve Finder'da göster.
- background.js: yalnızca uzantı içi mesajlardan native messaging. Dışarıya açık web sunucusu yok.
- helper/host.py: uzunluk başlıklı JSON protokolü, yt-dlp analiz ve detached indirme işlemleri. İndirme isteği yerelde oluşturulan süreli token ve format sıra numarasıyla gönderilir. İstemciden komut/format ifadesi kabul edilmez; shell çalıştırılmaz.
- Her işin ayrı dosya adı vardır; JSON durum yazımı atomik, dosya izinleri kullanıcıya özeldir. Kaynak bağlantılarını içeren geçici istekler iş bitince silinir; analiz önbelleği yeni analizlerde bir saatten eski kayıtları temizler. Geçmiş son 30 işi gösterir, yerelde tutulur.
- Kurucu Homebrew’den python@3.13, ffmpeg ve deno kurar. yt-dlp[default,curl-cffi] kullanıcıya ait runtime venv ortamına yüklenir; Homebrew Python ortamına pip ile yazılmaz. Native host kaydı Brave ve Chrome kullanıcı profil dizinlerine yazılır. İndirme yalnızca kullanıcının Desktop dizinine yapılır.

## Sınırlar

DRM, canlı kayıt, oturum çerezleri, siteye özel erişim doğrulaması ve tüm oynatıcı türleri desteklenmez. webRequest ile başarılı medya yanıtları gözlemlenir; HLS/DASH/MP4/WebM kaynakları sekme ve çerçeveye göre session storage içinde tutulur. Cookie/Authorization alanları saklanmaz. UA/Referer/Origin, analiz ve indirme boyunca korunur. Segment dosyaları kaynak listesine alınmaz. Ana HLS listesinde yazılı video/ses bağlantıları seçili kaynakla veya gözlemlenen kaynak grubuyla eşleştirilir. Birden çok bağımsız video/reklam arasında belirsizlik varsa alternatif kaynağı kullanıcı seçer. Seçenekler kaynakta mevcut kalitelerdir; yapay çözünürlük artırma yapılmaz. Mac uyumluluğu için gerektiğinde H.264/yuv420p + AAC yeniden kodlaması uygulanır; tek sayılı boyutlar bir piksel dolgu alabilir. Bilinmeyen yükseklikler Orijinal kalite olarak gösterilir. Ses sunulmayan seçenek açıkça Sessiz olarak etiketlenir. Son çıktı MP4’tür; ara birleştirme MKV olabilir ve çalışma klasöründe kalır. macOS uykusu indirmeyi duraklatabilir/başarısız kılabilir.

Kaynak kodu dahildir. macOS GUI, Gatekeeper, TCC izinleri ve gerçek Brave native messaging uçtan uca doğrulaması bu üretim ortamında yapılamaz. Paket imzalı/noter onaylı .app veya Chrome Web Store uzantısı değildir; geliştirici modu ile yüklenir.

## Geliştirici doğrulaması

`python3 -m unittest discover -s tests -v`

Testler format/ses seçimi, DRM/canlı video elemesi, native mesaj çerçeveleme, yol ve parametre doğrulaması, ayrı süreçte indirme/ilerleme/iptal akışını denetler. test_host.py yerel sahte yt-dlp ile gerçek FFmpeg/FFprobe kullanır. test_hls.py, kurulu gerçek yt-dlp ve FFmpeg ile yerel HTTP sunucusunda iki kaliteli, özgün/dublaj sesli sentetik HLS yayını indirir; ayrıca dublajlı bir MP4’ün sesini ayrı özgün sesle değiştirir. Ses seçimi çıktıdaki frekansla doğrulanır. yt-dlp PATH üzerinde yoksa SADE_TEST_YTDLP ile yolu belirt; gerekirse PYTHONPATH ayarla. Bu testler gerçek sitelerde indirme garantisi değildir.


## 1.8 değişiklikleri

- IDM mantığı: webRequest ile video (mp4/m4v/webm/mov/mkv/flv…), ses (mp3/m4a/ogg/opus/wav/flac…), altyazı (vtt/srt/ttml/dfxp/ass) ve HLS/DASH listeleri yakalanır; boyut Content-Length/Content-Range’den okunur. Araç çubuğu rozetinde sayı, popup’ta “Bu sayfada bulunan medya” listesi. MSE parçaları (XHR 206), 50/100 KB altı dosyalar ve googlevideo.com istekleri listelenmez.
- Her kaynakta video kalitelerine ek “Yalnızca ses · M4A / MP3” seçenekleri (yt-dlp -x, 192 kbps). Yalnızca ses içeren kaynaklar artık hata vermez, ses seçenekleri sunar. Ağdan yakalanan altyazılar video analizine eklenir veya doğrudan indirilir.
- Çerezler: ilk deneme login/403/doğrulama/extractor hatası verirse, sayfa ve kaynak alan adlarının Brave çerezleri 0600 izinli Netscape dosyasıyla yalnızca yeniden denemede kullanılır; iş klasörüyle birlikte silinir, analiz kopyası en geç 1 saatte temizlenir.
- 3’ten fazla indirme reddedilmez, “Sırada” durumuyla bekler (en fazla 30).
- VP9/AV1 → H.264 dönüşümünde önce h264_videotoolbox, başarısız olursa libx264. Dönüşüm ilerlemesi yüzde olarak gösterilir.
- Aynı kalitede doğrudan HTTP biçimi HLS kopyasına tercih edilir (boyut bilinir); boyutu olmayan biçimlerde tbr × süre tahmini. DRC ses ikinci planda. Tek girdili playlist sonucu kabul edilir.
- Testler macOS’ta Homebrew FFmpeg’i bulur; `python3 tests/test_host.py` tüm sınıfları çalıştırır.

## 1.7 değişiklikleri

- Ses seçimi codec/bitrate öncesinde özgün ses etiketini ve language_preference bilgisini değerlendirir. Özgün Türkçe, yüksek bitrate İngilizce dublajdan önce gelir; kaynak özgün olarak İngilizce sunuyorsa İngilizce kalır. Sabit dil tercihi eklenmez. Sesli betimleme geri plana alınır. Özgün bilgisi yoksa eldeki kaynak öncelikleri kullanılır; dil uydurulmaz.
- Kalite başına karşılaştırmada ses önceliği de hesaba katılır. Görüntü+ayrı özgün ses çifti, dublajlı birleşik biçime tercih edilebilir. Yalnız dublajlı birleşik görüntü sunuluyorsa ayrı özgün ses --audio-multistreams ile eklenir, son MP4 hazırlanırken dublaj çıkarılır. Son dosyada tek seçili ses kalır; beklenen iki ara ses bulunmazsa başarı bildirilmez.
- Ses içeren seçilen biçimlerde geçerli language değeri format seçicisine sabitlenir. yt-dlp’nin sayısal biçim eki sonraki istekte başka dile atanırsa sessizce yanlış dili indirmek yerine yeniden tarama istenir.
- Hız menüsü, CSS’i, ayar okuma/yazma kodu kaldırılır. Eski hız tercihi kullanılmaz; native host istemciden gelen fragments alanına göre hız ayarlamaz.
- HLS/DASH parçalı indirmeler 8 paralel parçayla başlar. Normal motor tekrarları bittikten sonra geçici 429/502/503/504, zaman aşımı veya bağlantı kopması durumlarında en fazla 4 ve 1 paralel parçaya düşürülerek yeniden denenir. Bekleme 2/4 saniyedir; pause/cancel denetimi çalışır. 403/401/404/410, DRM ve değişmiş biçim hatasında bu tekrar yapılmaz. Eksik parça reddi korunur. --continue sayesinde motorun desteklediği mevcut parçalar kullanılır. İnternet hızının ölçülerek en uygun paralelliği arandığı veya sabit hız çarpanı olduğu iddia edilmez.
- 50 Python testi (46 regresyon + 4 gerçek motorlu yerel yayın testi) ve Node regresyonları. YouTube’a ait format alanları güncel yt-dlp kaynak koduyla karşılaştırıldı. Özgün/dublaj seçiminde çıktıdaki gerçek ses frekansı, birleşik dosyadaki dublajın kaldırılması ve otomatik bağlantı azaltmayla toparlanma doğrulandı. Bu turda belirli bir YouTube URL’si verilmedi; aynı kullanıcı videosu ve Mac/Brave GUI burada denenmedi.

## 1.6 değişiklikleri

- Kaynak seçimi artık aynı klasör veya tek DOM video öğesi koşuluna bağlı değildir. Gerçek HLS ana listesindeki EXT-X-STREAM-INF / EXT-X-MEDIA adresleri okunur; göreli adresler, alt klasörler, ayrı ses ve altyazılar ilişkilendirilir. Eşleşme tek bir ana listeyi gösteriyorsa sayfa analizinden önce o liste kullanılır. URL tahmin edilmez; belirsiz kaynaklar otomatik seçilmez.
- Adı master/multivariant olan listeler için önce yalnız ana listeler incelenir; bunlar yoksa en fazla üç HLS adayı incelenir. Uzantısız HLS kaynakları içerik türünden tanınır. İsteklerde gözlemlenen Referer/Origin/User-Agent korunur; ana sayfa adresiyle ezilmez. Çerez/Authorization aktarımı eklenmedi.
- Başarılı analizler 60 saniye (en fazla 24 kayıt), manifest ilişkileri 60 saniye (32 kayıt) önbelleğe alınır. Aynı anda gelen aynı analiz isteği paylaşılır. Hatalar önbelleğe alınmaz; Videoyu yeniden tara önbelleği atlar.
- Kaynak yazma kuyruğu analizden önce beklenir. 304 yanıtları yakalanır. documentId varsa eski iframe belgelerine ait kaynaklar ayrılır. Önemli kaynak hatası sonraki genel sayfa hatasıyla gizlenmez. Başarısız alternatif denemesinde diğer düğmeler korunur.
- İndirme takibi aktif işte 1,5 saniye, boşta/duraklatılmış işte 5 saniye aralıkla sorgulanır. Değişmeyen iş kartları yeniden çizilmez; üst üste durum sorgusu gönderilmez. Video öğesi taraması 500 ms önbellek kullanır, kaydırmada konum güncellemeleri animasyon karesine birleştirilir.
- Video ve ses birleştirmede mp4/mkv tercihi kullanılır. Gerçek kapsayıcı ve akışları doğrulanmış H.264/yuv420p + AAC MP4, yeniden paketlenmeden masaüstüne taşınır. Diğer biçimlerde dönüşüm ve görüntü/ses doğrulaması korunur. Her başarılı video için en az bir kare çözülür.
- --abort-on-unavailable-fragments ile eksik parça içeren video tamamlandı sayılmaz. 1/4/8 paralel parça ayarı, duraklatma, altyazı, geçmiş ve masaüstü temizliği korunur.
- 40 Python testi başarılı: 37 regresyon + gerçek yt-dlp/FFmpeg kullanan 3 yerel HLS testi. HLS sunucusu, test sırasında eşzamanlı parça istekleri ve video+ses içeren MP4 çıktısını doğruladı. Node hedefleme/kaynak testleri başarılı.
- Verilen Viraldizi bölüm adresine oturumsuz HTTP isteği Üye Girişi Gerekli HTML döndürdü; bu yanıtta oynatıcı veya CDN manifesti bulunmadı. Bu bölümün gerçek indirmesi ve Mac/Brave GUI burada doğrulanamadı. Gerçek CDN hızı ölçülmedi.

Önceki sürümlerin tarihsel değişiklikleri aşağıdadır.

## 1.1 değişiklikleri

- 403/cookies sözcüğü artık oturum hatası olarak genellenmez; erişim reddi, süre dolması, hız sınırı, doğrulama, oturum ve çözümleyici hataları ayrılır.
- Sayfa analizi ardından gerçek media URL'si denenir; yakalanan kaynaklar ayrıca seçilebilir. Sekme içindeki farklı frame kaynakları otomatik karıştırılmaz.
- Normal/otomatik altyazılar listelenir, dil seçilerek bağımsız indirilir. Extractor kaynakları SRT'ye dönüştürülür; HTML track kaynakları özgün biçimde indirilir (20 MB sınırı). Görüntüye gömülü altyazılarda OCR yok.
- Kur.command mevcut kurulu dosyaları günceller ve yt-dlp yükseltir. Uzantı kimliği aynıdır. Brave uzantı kartından Yenile ve video sayfası yenilemesi gerekir.
- Ek test: `node tests/test_background.cjs`. Tarayıcı API'leri test doubles ile doğrulanır; gerçek Brave/macOS testi değildir.


## 1.2 değişiklikleri

- Vimeo'nun ID/paylaşım kodu URL'leri player.vimeo.com/video/ID?h=HASH biçimine dönüştürülür; paylaşım kodu hiçbir adımda tahmin edilmez veya kaldırılmaz. Oynatıcı yolu önce, özgün URL ikinci denenir. API'nin oturum istemesi ile videonun oynatılabilmesi arasındaki fark ele alınır.
- curl-cffi transport kurulumu, Chrome hedefi kontrolü ve Vimeo'ya özel --impersonate chrome. Çakışan özel User-Agent bu transport kullanılırken kaldırılır; Referer korunur. HTTPS düşürülmez, sertifika kontrolü kapatılmaz, çerez aktarılmaz.
- HLS audio-only kaydında acodec bilinmiyor olsa da ses parçası korunur. Vimeo'nun subtitles grubunda döndürdüğü en-x-autogen etiketi otomatik olarak gösterilir, ancak doğru --write-subs anahtarıyla indirilir.
- Geçmiş toplu veya tek kayıt bazında silinebilir. Yalnızca done/error/cancelled kayıtları kaldırılır; dosya yolları silme işleminde kullanılmaz. Aktif işler korunur.
- Kaynak düğmeleri numara, kaynak türü ve dosya adıyla ayrıştırılır. Segment/range kaynakları elenir.
- 27 Python testi ve JavaScript background regresyonları. Gerçek Vimeo kaynağı üzerinde ek inceleme yapıldı; ayrıntılar DOGRULAMA.txt içindedir. macOS/Brave GUI testi bu Linux ortamında yapılamaz.


## 1.3 değişiklikleri

- target.js, seçilen X/Twitter video öğesinin en yakın kapsayıcısından durum bağlantısını bulur. Daha yakındaki açık /video/N bağlantısı, ardından tek zaman damgalı bağlantı veya tek durum bağlantısı kullanılır. Belirsiz alıntılarda tüm akışa çıkılmaz.
- video.poster içindeki twimg medya kimliği ile ağ istekleri eşleştirilir. Eşleşen manifestler otomatik denenir, ardından durum bağlantısı ve doğrudan medya kaynağı. X ana akış/profil adresi video çözümleyicisine gönderilmez.
- X'te ilgisiz gönderilerin kaynakları alternatif listesine alınmaz. Cache sınırı 64 kaynaktır; süre/sekme/frame sınırları korunur.
- Araç çubuğu penceresi seçili veya görünür oynayan videonun hedef bilgisini content script'ten okuyabilir.
- Test: `node tests/test_target.cjs`, `node tests/test_background.cjs`, 27 Python testi. Yeni X davranışı temsili DOM ve Chrome API verileriyle test edilir; belirli canlı gönderinin bağlantısı verilmemiştir.
- DRM ve tüm siteler için kesintisiz uyumluluk garantisi yoktur. Korumasız MP4/HLS/DASH kaynakları ve yt-dlp çözümleyicileri ortak işleyişte kullanılmaya devam eder.


## 1.4 değişiklikleri

- `DATA/work/<job-id>` altında indirme, birleştirme, dönüşüm ve kontrol. Masaüstüne yalnızca son dosya rename ile yayınlanır. Farklı dosya sisteminde gizli hedef kopyası tamamlandıktan sonra görünür ad verilir. İptal/hata/tamamlanmada çalışma alanı temizlenir; çökmüş işlerin kalıntıları geçmiş temizleme ile kaldırılır.
- FFprobe gerçek video boyutlarını ve akış türlerini kontrol eder. Tek belirsiz doğrudan kaynağın analizi gerekirse FFprobe ile tamamlanır; yalnız ses kaynağı video kabul edilmez. Bilinen ses dosyası uzantıları video listesinde yer almaz.
- H.264/yuv420p görüntü ve AAC ses uygun olduğunda kopyalanır; diğerleri libx264 CRF 20/fast + AAC 192k ile MP4’e çevrilir. Son dosyanın en az bir görüntü karesi FFmpeg ile çözülerek doğrulanır. Beklenen ses akışı eksikse başarı bildirilmez.
- Duraklat/Devam et: worker kendi child process grubunu SIGSTOP/SIGCONT ile denetler; native host yalnızca istek işaretleyicisi yazar, dışarıdan PID kabul etmez. Worker heartbeat çalışır. İptal, durmuş grubu önce sürdürüp sonlandırır; gerektiğinde SIGKILL ile temizler. Pause sırasında indirme, ffmpeg ve kontrol aşamaları korunur.
- `paused`, `converting`, `verifying` aktif iş sayılır; geçmiş temizleme bunları kaldırmaz. Eski sürümde başlamış işlere pause düğmesi gösterilmez.
- Uzun duraklamada uzak sunucunun oturum/süreli URL zaman aşımı olabilir. İşlemler Mac yeniden başlatıldıktan sonra kalıcı olarak devam ettirilmez. Doğrudan HTTP altyazı okumasında pause uygulanması en fazla mevcut ağ okuması süresi kadar gecikebilir.
- 31 Python testi, X hedefleme ve background regresyonları. Yeni entegrasyon testlerinde gerçek FFmpeg/FFprobe ve üretilmiş video/ses dosyaları kullanılır; ağ indirme aracı taklittir. Detaylar DOGRULAMA.txt.


## 1.5 değişiklikleri

- General HLS kaynak planı: gözlemlenmiş master/multivariant.m3u8 adresleri önceliklendirilir. Hiçbir URL uydurulmaz. Tam currentSrc eşleşmesinin dizinindeki tek master veya tek video öğesiyle aynı dizindeki tek kaynak grubu otomatik denenir. Hostname benzerliği tek başına yeterli değildir; çoklu oynatıcı/kaynak belirsizliği korunur.
- audio-/sound- adlı ve kesin ses uzantılı kaynaklar video seçim listesinden çıkarılır. Ana manifest içindeki ses akışları normal video/ses birleştirmesinde kullanılmaya devam eder.
- Native indirme komutuna --concurrent-fragments eklenir. Varsayılan 4; popup menüsünden 1/4/8 seçimi chrome.storage.local içinde tutulur ve yeni işin değişmez isteğine kaydedilir. Host tipi ve aralığı doğrular.
- Hız ayarı HLS-native/DASH parçalı indirmelere etki eder; düz HTTP MP4 için aralıklı çok bağlantılı indirme uygulanmaz. Dönüşüm hızlandırma veya sabit hız çarpanı garantisi yoktur.
- 33 Python testi ve HLS/X/Chrome background regresyonları başarılı. Kullanıcı yalnız kısaltılmış CDN kaynak isimlerini paylaştı; gerçek videonun erişimi ve hız ölçümü yapılmadı.
