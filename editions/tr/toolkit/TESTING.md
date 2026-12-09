# TLS araç seti doğrulama kılavuzu · 0.8.0

## Üç ölçüm nasıl okunur

| Araç | Gözlemin kaynağı | Olumlu bir sonucun anlamı | Ortaya koyamayacağı şeylere bir örnek |
| --- | --- | --- | --- |
| `pq_tls_server` | Geçici bir geri döngü (loopback) sunucusunda tamamlanan GET veya sabit uzunluklu POST isteklerinde sunucu tarafında görülen grup. | En az bir istek tamamlandı, gözlemlenen grupların tümü X25519MLKEM768 idi ve fixture hiçbir el sıkışma (handshake) hatası kaydetmedi. | Üretim ortamındaki CDN'nin bu grubu kullanıp kullanmadığı. |
| `pqtls-check` | Yoklamanın (probe) başlattığı, sertifikası ve ana makine adı doğrulanmış tek bir TLS 1.3 el sıkışması. | Uç nokta, o ağ yolunda yoklamanın teklifinden X25519MLKEM768 grubunu seçti. | Bir uygulamanın istemcisinin aynı teklifi yapıp yapmadığı veya HTTP isteğinin başarılı olup olmadığı. |
| `pqtls-collector` | NGINX TLS sonlandırıcıdaki, bu amaca ayrılmış erişim günlüğü kayıtları. | Her `hybrid` artışı, kaydedilen grubu toplayıcının hibrit izin listesiyle eşleşen bir HTTPS isteğini temsil eder. | Benzersiz istemcilerin veya el sıkışmaların sayısı ya da gözlemlenmeyen bir CDN ayağındaki trafik. |

**Örnek:** Toplayıcı klasik istekler sayarken fixture ve yoklamanın ikisi de hibrit bildirebilir. Her iki test de hibrit destekleyen istemciler kullanmıştır. Aynı sonlandırıcıya ulaşan başka istemciler X25519 müzakere edebilir. Ölçümleri çelişkili saymadan önce gözlemlenen ağ ayağını ve istemci kitlesini kontrol edin.

Fixture ve yoklama X25519MLKEM768 grubunu hedefler. Toplayıcı bunun yanında SecP256r1MLKEM768 ve SecP384r1MLKEM1024 gruplarını ve üç hibrit grubun her birinin onaltılık tanımlayıcısını da tanır. Eksik kanıt, Python araçlarında `inconclusive` olarak, toplayıcıda ise günlüğün içeriğine bağlı olarak ayrı `missing`, `unknown` veya geçersiz kayıt metrikleri olarak görünür kalır.

## Tekrarlayabileceğiniz durumlar

| Bileşen ve durum | Beklenen kanıt | Nasıl sınandı |
| --- | --- | --- |
| Fixture, sorgu içeren GET, boş POST ve 140.000 baytlık POST | Her durumda iki yeni bağlantı iki hibrit gözlem üretir. Büyük gövde birden çok okumaya yayılır. | Uygulama HTTP istemcisi → gerçek geri döngü TLS yardımcısı. |
| Fixture, HTTP reddi | PUT ve parçalı (chunked) yükleme 501 alır. Negatif bir Content-Length değeri 400 alır. Bunların hiçbiri tamamlanmış istek kanıtı bırakmaz. Ardından gelen geçerli bir yükleme bir gözlem ekler. | Standart kitaplığın HTTPS istemcisi ve yardımcı. |
| Fixture, başarısız veya boşta kalan TLS | Yalnızca TLS 1.2 destekleyen bir istemci bir el sıkışma hatası bırakır. HTTP isteği içermeyen başarılı bir el sıkışma hiçbir grup gözlemi eklemez. Fixture'ın boşta kaldığı bir pytest oturumu tek bir belirsiz sonuç dışa aktarır. | Gerçek TLS, ayrıca ayrı bir pytest çağrısı ve metrik dosyası denetimi. |
| Fixture, karışık gruplar ve paralel istemciler | HTTP başarısı, klasik bir grupla ve başarısız bir hibrit savlamasıyla (assertion) bir arada görülebilir. Paralel işçilerin (worker) gözlemleri bir kez birleştirilir. | Mevcut urllib/HTTPX ve pytest-xdist gerileme testleri. |
| Yoklama, klasik sunucu | Varsayılan mod klasik sonucu JSON olarak verir ve 0 koduyla çıkar. Zorunlu kılma modu aynı gözlemi verir ve 1 koduyla çıkar. Doğrulanmış başarılı yoklamalar, URL'de bir yol olsa bile hiçbir HTTP baytı göndermez. | Yerel bir TLS sunucusuna karşı CLI alt süreci. |
| Yoklama, yanlış ana makine adı, güvenilmeyen zincir, yalnızca TLS 1.2 destekleyen sunucu | Yanlış ad ve güvenilmeyen zincir `certificate_verification` bildirir. TLS sürüm uyuşmazlığı `tls_handshake` bildirir. Zorunlu kılma modu 2 koduyla çıkar. | Yerel sertifikalar, gerçek TLS el sıkışmaları ve bir metrik dosyası denetimi. |
| Yoklama, bağlantı reddi, takılıp kalan TLS, eksik CA dosyası | Sırasıyla `connection_error`, `timeout` veya `local_tls_configuration` bildirir. Anlık görüntü (snapshot) bir belirsiz ölçüm ve sıfır olumlu ölçüm içerir. | Ayrılmış geri döngü portu, sessiz yerel dinleyici veya var olmayan yerel CA dosyası. |
| Yoklama, geçersiz bağımsız değişkenler | Geçersiz URL, URL içinde kimlik bilgileri, geçersiz port, pozitif olmayan veya sonlu olmayan zaman aşımı ve geçersiz metrik etiketleri, bağlantı kurulmadan önce hata verir. Önceden var olan bir anlık görüntü korunur. | Bağlantı nöbetçisi (sentinel) içeren CLI ayrıştırıcısı. |
| Yoklama, DNS, IPv6 URL ayrıştırma ve daha eski yorumlayıcı | Çözümleyici hatası `dns` nedenine eşlenir. Köşeli parantezli bir IPv6 URL'si beklenen ana makineyi ve portu iletir. Grup inceleme desteğinin bulunmaması `unsupported_runtime` sonucunu üretir. | Deterministik testler için sahte çözümleyici ve bağlantı bileşenleri (stub). Python 3.12 ayrıca gerçek çalışma zamanı yetenek denetimini de sınar. IPv6 ağ iletişimi bu çalıştırmanın kapsamı dışındaydı. |
| Toplayıcı, kaynak yaşam döngüsü | Varsayılan olarak yeni girdileri izler, `--from-start` ile bir dosyayı baştan yeniden okur, yeniden başlatmada sayaçları sıfırlar, başlangıçtan sonra oluşturulan bir günlüğü okur ve döndürme (rotation) sırasında önceki günlüğe geç yazılanları sonuna kadar okur. | Sürümle gelen çalıştırılabilir dosya; gerçek geçici dosyalar ve HTTP kazımalarıyla (scrape). |
| Toplayıcı, ayrıştırma ve etiketler | Temsili bir bayt akışını mümkün olan her sınırda bölmek aynı toplamları verir. 512 baytlık bir kayıt kabul edilir, 513 baytlık bir kayıt geçersiz kayıt sayısını bir kez artırır ve sonraki geçerli satır sayılır. Bilinmeyen değerler tek bir seride kalır. | Bozuk biçimli kayıtları ve geçersiz UTF-8 verisini de içeren Rust birim testleri. |
| Toplayıcı, canlı NGINX | Her NGINX günlük ön ayarı (arabelleksiz ve arabellekli) 1 hibrit ve 99 klasik istek sayısı üretir. Bunlardan 98 klasik istek aynı TLS soketini kullanır. Arabellekli ön ayardaki sayı, NGINX hâlâ çalışırken arabellek boşaltıldıktan sonra kontrol edilir. Düz bir HTTP isteği ve yalnızca el sıkışma yapan bir bağlantı, bu yapılandırmada sıfır girdi ekler. | NGINX, OpenSSL, standart kitaplığın HTTPS istemcisi ve paketle gelen çalıştırılabilir dosyanın HTTP üzerinden kazınması. |
| Uyarı kuralları | Tam olarak %5 olan bir klasik pay, tetiklenme koşulunun altında kalır. Yalnızca grubu eksik isteklerden oluşan trafik kanıt uyarısını tetikleyebilir. Geçersiz kayıt uyarıları tetiklenir ve düzelir. Daha önceki denetimler sakin trafiği, kazıma hatalarını, güncelliğini yitirmiş anlık görüntüleri ve gerilemeleri kapsar. | Her iki Prometheus kural test paketi; `promtool` içinde sentetik zaman serileriyle. |

## Uç noktadaki zorunlu kılmayı doğrulayın

İsteğe bağlı iki NGINX profilinin ayrı bir geri döngü entegrasyon test paketi vardır. Hem RSA hem de ECDSA P-256 sertifikalarıyla, yalnızca hibrit bir istemci ile başlangıçta klasik bir anahtar payı (key share) gönderen ancak hibriti duyuran bir istemci X25519MLKEM768 grubunu müzakere etti. Hibriti tercih eden profil, test dinleyicisinde yalnızca klasik TLS 1.3 istemcisine ve TLS 1.2 istemcisine de hizmet verdi. Hibriti zorunlu tutan profil, herhangi bir HTTP isteği işleyiciye ulaşmadan önce her ikisini de reddetti. Uyumluluk ve kademeli dağıtım ayrıntıları için [politika kılavuzuna](nginx/README.md) bakın.

```sh
python3.15 nginx/test_policies.py --nginx /usr/sbin/nginx
```

## Disk ve çalışma zamanı kaymasını doğrulayın

`python nginx/test_drift.py --nginx /usr/sbin/nginx` komutunu, wheel paketinin kurulu olduğu ve grupları tanıyan bir Python bulunan bir ortamdan çalıştırın. Test, hibriti zorunlu tutan bir uç noktayla başlar, include satırıyla eklenen politikayı hibriti tercih edecek şekilde düzenler, yeniden yükler, bir kez daha yeniden yüklemeden önce katı dosyayı geri getirir ve disk ile çalışma zamanı sonuçlarının her birleşimini denetler. Ayrıca hibriti tercih eden bir referansı (baseline), okunamayan/geçersiz kanıtı, güvenilmeyen sertifika durumunu ve dışa aktarılan boyut başına metrikleri de denetler. [Sonuçları yorumlayın](nginx/DRIFT.md)

## Slack teslimini yerelde doğrulayın

[Slack entegrasyonu duman testi](monitoring/slack/README.md#verify-locally) (smoke test), Alertmanager'ın yerleşik Slack alıcısını (receiver) ve webhook yerine geçen bir geri döngü ikamesini kullanır. Test, dört tetiklenme (firing) ve dört çözülme (resolved) Slack bildirimi ile birlikte, önceden var olan bir alıcıya ayrı bir teslim bekler. İlgisiz bir kontrol uyarısı yalnızca mevcut alıcıya ulaşır.

## Test paketlerini çalıştırın

Sürüm arşivini açın ve `pytest-pqtls` dizininde başlayın. Aşağıdaki komutlar bir POSIX kabuğu ve OpenSSL 3.5+ ile bağlanmış, hibrit destekleyen bir Python 3.15+ bulunduğunu varsayar. Test bağımlılıklarının kurulması ağ erişimi gerektirebilir. TLS doğrulama testleri geri döngüyü kullanır.

```sh
python3.15 -m venv .venv
. .venv/bin/activate
python -m pip install './dist/pytest_pqtls-0.8.0-py3-none-any.whl[test]'
python -m pytest -q -n 2 tests examples
```

Daha eski bir uygulama yorumlayıcısını test etmek için aynı wheel paketini test ekleriyle (extras) birlikte ayrı bir Python 3.12 ortamına kurun. O ortamın pytest komutunu `--pqtls-python=/absolute/path/to/the/3.15/python` seçeneğiyle çalıştırın. İstemci yine Python 3.12 sürümünü ve kendi TLS yığınını kullanır. Bu ortamdaki olumlu hibrit durumları, hibrit destekleyen bir TLS kitaplığı gerektirir.

```sh
cargo test --manifest-path collector/Cargo.toml --locked --offline
python3 collector/tests/smoke.py bin/linux-x86_64/pqtls-collector --nginx /usr/sbin/nginx
promtool test rules monitoring/pqtls.rules.test.yml
promtool test rules collector/examples/pqtls-live.rules.test.yml
```

Duman testi düzeneği; geri döngü kullanabilen bir ana makine, OpenSSL komut satırı aracı (CLI) ve hibrit grubu destekleyen bir NGINX HTTP SSL derlemesi gerektirir. Dosya izleme senaryolarını çalıştırmak için `--nginx` seçeneğini vermeyin. Başka bir Unix mimarisi için `cargo build --manifest-path collector/Cargo.toml --release --locked --offline` komutuyla kaynaktan derleyin ve çalıştırılabilir dosya olarak `collector/target/release/pqtls-collector` yolunu kullanın.

## Doğrulama kapsamı

Python test paketi ayrıca yeniden deneme bütçelerini, kanıt saklamayı, akış ve toplu iş (batch) çıktısını, kuyruğa işlemsel (transactional) kabulü, olay kimliğini, yeniden başlatma sonrası kurtarmayı ve iş süre sınırlarını da kapsar. Toplayıcı çalıştırılabilir dosyasının test paketi, bu dosyanın yapılandırılabilir kaynak yeniden deneme sınırını sınar. [Yürütme kılavuzuna](execution/README.md) bakın.

Sürüm çalıştırmalarında x86-64 Linux, Python 3.15.2, ayrı bir 3.15.2 yardımcısıyla birlikte Python 3.12.16, OpenSSL 3.5.9, NGINX 1.26.3, Rust 1.85.1 ve promtool 2.53.3 kullanıldı. Test paketleri davranışı bu yapılandırmalarda doğrular. Üretim ortamındaki iş hacmi, günlük kaydının ek yükü, HTTP/2 veya HTTP/3 trafiği ve diğer TLS sonlandırıcılar ayrı ölçümler gerektirir.
