# pqtls-collector 0.8.0

NGINX'in HTTPS istekleri için günlüğe yazdığı anahtar değişimi gruplarını gözlemlemeye yarayan, tek başına çalışan bir Rust çalıştırılabilir dosyası. Bu amaca ayrılmış yerel bir dosyanın sonunu izler ve Prometheus metriklerini HTTP üzerinden sunar. Python fixture'ı ve dağıtım yoklaması (deployment probe) bağımsız olarak kurulabilir.

## Bir Linux ana makinesinde çalıştırın

Arşivden çıkarılmış araç setinin kök dizininde, `bin/linux-x86_64/pqtls-collector` dosyasını x86-64 mimarili, glibc 2.34+ ve libgcc_s içeren bir Linux üzerinde kullanın. Arşiv açma aracı dosyanın çalıştırma bitini kaldırdıysa `chmod +x bin/linux-x86_64/pqtls-collector` komutunu çalıştırın. Diğer Unix hedeflerinde crate'i Rust 1.70+ ile yerel olarak derleyin.

1. `collector/examples/nginx-http.conf` dosyasını ve yanındaki `log-modes/` dizinini `/etc/nginx/pqtls/` dizinine (veya seçtiğiniz yapılandırma dizinine) kopyalayın. NGINX `http` bloğuna şunu ekleyin:

   ```nginx
   include /etc/nginx/pqtls/nginx-http.conf;
   ```

   Ölçmek istediğiniz her HTTPS sunucusunda, olağan erişim günlüklerinin yanına **tek bir** mod include satırı ekleyin. Varsayılan kurulum şunu kullanır:

   ```nginx
   include /etc/nginx/pqtls/log-modes/unbuffered.conf;
   ```

   Arabellekli moda geçmek için o satırda `unbuffered.conf` yerine `buffered.conf` yazın. Aynı TLS günlük yoluna yazan her sunucuda aynı modu kullanın. Mevcut bir kurulum, `buffer=4k flush=1s` parametrelerini bu amaca ayrılmış TLS `access_log` yönergesine ekleyerek de arabelleğe almayı etkinleştirebilir. O günlük için tek bir yönerge bulundurun.

   | Mod | Toplayıcının her kaydı okuyabildiği an |
   | --- | --- |
   | Arabelleksiz (varsayılan) | NGINX istek kaydını yazdıktan hemen sonra, toplayıcı dosyayı bir sonraki kez okuduğunda. |
   | Arabellekli (isteğe bağlı) | NGINX 4 KiB'lık arabelleğini boşalttıktan (flush) sonra. Hafif trafikte bu, toplayıcının bir sonraki sorgulamasından (poll) önce yaklaşık bir saniyelik gecikme ekler. Daha yoğun trafikte arabellek daha erken dolabilir. Bir işçi sürecinin (worker) aniden sonlanması, bekleyen kayıtların kaybına yol açabilir. |

   Geri dönmek için `unbuffered.conf` dosyasını seçin (veya iki arabellek parametresini kaldırın), ardından 2. adımdaki gibi doğrulayıp yeniden yükleyin. Her iki mod da aynı yolu, aynı toplayıcı komutunu ve aynı Prometheus sayaçlarını kullanır.

   Sunucu, erişim günlüklerini üst düzeyden devralıyorsa devralınan yönergeleri sunucuda yineleyin veya toplayıcı günlüğünü üst düzeyde bunların yanına ekleyin. Erişim günlüğünü location düzeyinde geçersiz kılan ayarlar olup olmadığını kontrol edin. Yazan taraf olan NGINX ile okuyan taraf olan toplayıcının aynı dosyayı göstermesini sağlayın. Kapsayıcılar (container) günlük dizinini bağlamalıdır (mount); böylece okuyan taraf, döndürmeden (rotation) sonra eskisinin yerini alan dosyaları görebilir.

2. `nginx -t` komutunu çalıştırın ve NGINX'i olağan dağıtım sürecinizle yeniden yükleyin. NGINX 1.21.5+, OpenSSL 3.0+ ile birlikte müzakere edilen grup değişkenini destekler. Gerçek bir hibrit müzakere için ayrıca hem istemcinin hem de sonlandırıcının desteklediği bir grup gerekir. Pakete dahil canlı testte NGINX 1.26.3, OpenSSL 3.5.9 üzerinde kullanıldı.

3. Toplayıcıyı, o günlüğü okuma izni olan bir kullanıcıyla başlatın.

   ```sh
   ./bin/linux-x86_64/pqtls-collector --log /var/log/nginx/pqtls-live.log
   ```

4. Bir HTTPS isteği gönderin ve sonucu ikinci bir terminalden inceleyin.

   ```sh
   curl -fsS http://127.0.0.1:9469/metrics
   ```

   `pqtls_live_log_source_up 1` satırı, dosyanın son sorgulamada erişilebilir olduğu anlamına gelir. Geçerli bir örnek `pqtls_live_requests_total{class="hybrid"} 1` biçimindedir. Prometheus'u, toplayıcı dizinindeki `examples/prometheus.yml` dosyasını kullanarak bağlayın. Varsayılan dinleyici yerel kazımaları (scrape) kabul eder. Uzaktan kazıma için güvenilir bir izleme ağında `--listen PRIVATE_IP:9469` seçeneğini kullanın. Uç nokta, kimlik doğrulaması olmadan düz HTTP sunar.

## Neler sayılır

Tamamlanan her erişim günlüğü girdisi, istek sayaçlarından birini artırır. Bağlantının yeniden kullanılması ve HTTP/2 çoğullaması, tek bir el sıkışma (handshake) için çok sayıda girdi üretebilir. Başarısız el sıkışmalar ve hiçbir erişim günlüğü girdisi oluşturmayan TLS trafiği bu metriğin dışındadır. Bu amaca ayrılmış günlüğün kapsamını, ilgilendiğiniz istemcilere hizmet veren TLS sonlandırıcıyla sınırlayın. Dışa açık TLS'yi bir CDN sonlandırıyorsa, kaynak sunucu (origin) tarafındaki bir toplayıcı kaynak sunucu ayağını gözlemler.

| Metrik veya sınıf | Anlamı |
| --- | --- |
| `hybrid` | İzin listesindeki X25519MLKEM768, SecP256r1MLKEM768 veya SecP384r1MLKEM1024; adıyla veya atanmış onaltılık TLS tanımlayıcısıyla. |
| `classical` | İzin listesindeki X25519, X448, NIST P-256/P-384/P-521 veya FFDHE grupları; yaygın takma adları ve onaltılık TLS tanımlayıcıları dahil. |
| `missing` | Günlükte boş bir grup veya NGINX'in eksik değer işareti yer alıyor. |
| `unknown` | Grup alanında bu listelerin dışında bir değer var. Eşlemeler eklenene kadar diğer hibrit, deneysel ve tek başına kullanılan PQ grupları da buna dahildir. |
| `pqtls_live_invalid_records_total` | Beklenmeyen bir şemaya, geçersiz bir kodlamaya veya 512 baytı aşan bir uzunluğa sahip tam satırlar. |
| `pqtls_live_log_source_up` | Son sorgulamadaki dosya izleme sağlığı. Kaynak eksik veya okunamaz olduğu sürece sıfırdır. |

Bu günlüğe özel biçim `pqtls1|$ssl_protocol|$ssl_curve` şeklindedir. İstemci adresi, URL, istek gövdesi veya kullanıcının sağladığı etiket içermez. NGINX, müzakere edilen grubu adıyla veya onaltılık olarak günlüğe yazabilir. Çoğul biçimli `$ssl_curves` değişkeni ise istemcinin teklif ettiği grupları tanımlar. [NGINX SSL değişkenleri](https://nginx.org/en/docs/http/ngx_http_ssl_module.html#var_ssl_curve) · [IANA TLS Supported Groups](https://www.iana.org/assignments/tls-parameters/tls-parameters.xhtml#tls-parameters-8)

## Uyarılar ve çalışma sınırları

[İsteğe bağlı Slack entegrasyonu](../monitoring/slack/README.md), canlı trafik ve toplayıcı sağlığı uyarılarını Alertmanager üzerinden yönlendirir.

Örnek politika, klasik trafik beş dakika boyunca sınıflandırılmış isteklerin %5'ini aştığında, kayan on dakikalık pencerede en az 100 sınıflandırılmış istek bulunması koşuluyla uyarı verir. Ayrı bir kural, grup kanıtındaki boşlukları izler. Eşikleri dağıtıma özgü ayarlar olarak ele alın. Günlükleri okunabilen ama tümüyle boşta olan bir uç nokta, grup payı uyarısı üretmez. Boşta geçen dönemlerde bağımsız bir sinyale ihtiyaç duyduğunuzda araç setinin etkin dağıtım yoklamasını kullanın.

Toplayıcı, boşta duran bir dosyayı 100 ms aralıklarla sorgular ve sabit bir seri kümesi sunar. NGINX günlüğünü eklemek, günlüğe yazılan her istek için biçimlendirilmiş bir ek kayıt ve buna bağlı G/Ç anlamına gelir. İş hacmi ve vekil sunucunuz (proxy) üzerindeki etki, iş yüküne özgü bir kıyaslama (benchmark) ile ölçülmelidir.

Yeniden adlandırıp yeni dosya oluşturarak yapılan döndürmede, NGINX'i yeni dosyayı yeniden açacak biçimde yapılandırın. Toplayıcı eski dosyayı sonuna kadar okur ve geç gelen yazmalar için önceki tek bir inode'u, beş saniye boyunca etkinlik olmayana ya da bir sonraki döndürme gerçekleşene kadar izler. Bu döndürme biçimini tercih edin. Tümüyle iki sorgulama arasında gerçekleşen bir kırpma ve yeniden büyüme, copytruncate kullanıldığında baytların atlanmasına neden olabilir. Varsayılan başlangıç konumu, mevcut bir günlüğün sonudur. Sayaçlar bellekte tutulur ve süreç yeniden başlatıldığında sıfırlanır. Kesinti sırasında yazılan girdiler kaçırılabilir. Bilinçli bir yeniden oynatma (replay) çalıştırması için `--from-start` seçeneğini kullanın; bu seçenek geçerli dosyayı sıfırıncı bayttan itibaren okur. Yeniden oynatma metriklerini canlı kazımalardan ayrı tutun.

## Derleyin ve denetimleri tekrarlayın

`collector` dizininden çalıştırılan Rust derlemesi ve birim testleri, üçüncü taraf crate gerektirmez.

```sh
cargo test --locked --offline
cargo build --release --locked --offline
python3 tests/smoke.py target/release/pqtls-collector
python3 tests/smoke.py target/release/pqtls-collector --nginx /usr/sbin/nginx
promtool test rules examples/pqtls-live.rules.test.yml
```

NGINX testi, paketle gelen iki günlük modunu da aynı toplayıcı ikili dosyasıyla sınar. Her mod bir hibrit HTTPS isteği ve 99 klasik HTTPS isteği alır; bunların 98'i tek bir keep-alive bağlantısı üzerinden gelir. Test ayrıca düz HTTP gönderir ve HTTP göndermeden bir TLS bağlantısı açar. NGINX çalışırken tam sayıya ulaşılmasını bekler; böylece arabellekli ön ayar, zamanlanmış boşaltmayı da sınar. Bu test için hem NGINX hem de OpenSSL komut satırı aracı (CLI) X25519MLKEM768 grubunu desteklemelidir.

Uç noktaya erişilebiliyor ama tüm istek sayıları sıfırsa dosya sağlığı göstergesini (gauge) kontrol edin, toplayıcı başladıktan sonra bir HTTPS isteği gönderin ve ilgili NGINX sunucusunun veya location bloğunun bu amaca ayrılmış günlüğü yazdığını doğrulayın. Yalnızca el sıkışma yapan bir yoklama, test edilen yapılandırmada istek örneği üretmez. Başlatma, yeniden oynatma ve uyarı durumları için [doğrulama kılavuzuna](../TESTING.md) bakın.

### Günlük kaynağı için yeniden denemeleri yapılandırın

Tek bir deneme için `--max-retries 0` seçeneğini, sınırlı bir kurtarma penceresi için `--max-retries 5 --retry-ms 100 --retry-max-ms 2000` seçeneklerini kullanın. Yeniden deneme sayısı verilmezse kurtarma denemeleri sınırsız olarak sürer. Başarılı bir sorgulama, art arda başarısızlık sayısını sıfırlar. Boştaki sorgulama aralığını değiştirmek için `--poll-ms` seçeneğini kullanın. Yeniden deneme bütçesi tükendiğinde metrik dinleyicisi erişilebilir kalır ve kaynak sağlığını sıfır olarak bildirir. Günlük kaynağını onardıktan sonra toplayıcıyı yeniden başlatın. [Yeniden deneme ve teslim seçenekleri](../execution/README.md)
