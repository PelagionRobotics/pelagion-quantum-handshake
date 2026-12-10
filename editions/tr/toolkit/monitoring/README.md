# TLS geçişini izleyin

Paket, bir dağıtımdan sonra tek seferlik bir denetim çalıştırır veya mevcut bir pytest çalıştırmasının topladığı kanıtı dışa aktarır. İki kaynağın `check` etiketleri birbirinden farklıdır. Her biri, sabit bir hizmet ve ortam için bir anlık görüntü (snapshot) yayımlar. Uygulama süreçleri için izleme ajanı veya SDK gerekmez.

## Dağıtılmış bir HTTPS hizmetinde deneyin

Komutu, wheel paketinin kurulu olduğu ve Python 3.15+ yorumlayıcısının hibrit destekleyen OpenSSL 3.5+ ile bağlanmış olduğu ortamdan çalıştırın. Örnek URL'yi kendi hizmetinizinkiyle değiştirin. Özel bir güven kökü için `--ca-file` seçeneğini belirtin.

```sh
pqtls-check https://uploads.example.com \
  --service uploads-api --environment staging --metrics-file uploads.prom
```

Komut tek bir TLS 1.3 el sıkışması (handshake) yapar, sertifika zincirini ve ana makine adını (hostname) doğrular; müzakere edilen grubu, süreyi ve sınırlı bir kümeden seçilen neden kodunu içeren bir JSON çıktısı yazdırır. HTTP isteği göndermez. Örnek bir klasik sonuç şöyledir: `{"result":"classical","reason":"negotiated","group":"x25519","duration_seconds":0.031}`. DNS hatası, zaman aşımı, geçersiz sertifika, TLS hatası ve uygun olmayan yerel çalışma zamanı, ayrı neden kodları ve `inconclusive` sonucunu üretir. Yalnızca TLS 1.2 destekleyen bir uç nokta da TLS 1.3 el sıkışmasının belirsiz sonuçlanmasına yol açar. Yoklama (probe), üç klasik grubun yanında tek bir hibrit grup teklif eder: X25519MLKEM768. Sonuç, varsa TLS sonlandırıcı da dahil olmak üzere, test edilen yol üzerinde seçilen grubu tanımlar.

Varsayılan olarak, başarıyla raporlanan tüm bulgular 0 çıkış koduyla döner. Klasik bir sonuçta 1, belirsiz bir sonuçta 2 döndürmek için `--require-hybrid` seçeneğini ekleyin. Girdi ve çıktı hataları komutun yine başarısız olmasına yol açar. Metrik dosyası, politikaya bağlı çıkıştan önce yazılır; böylece CI, başarısız bir denetimin kanıtını yayımlayabilir.

### Yoklama çıktısını yorumlayın

| JSON sonucu ve nedeni | Anlamı ve sonraki denetim |
| --- | --- |
| `hybrid / negotiated` | Bu yoklama X25519MLKEM768 grubunu müzakere etti. Değer için `group` alanını okuyun. |
| `classical / negotiated` | Uç nokta ve yoklama, teklif edilen klasik gruplardan birini seçti. Bu yoklamanın ulaştığı sonlandırıcıdaki grup politikasını inceleyin. |
| `inconclusive / certificate_verification` | Güven zincirini ve URL'deki ana makine adını kontrol edin. |
| `inconclusive / tls_handshake` | Müzakere başarısız oldu. Yalnızca TLS 1.2 destekleyen bir uç nokta, tekrarlanabilir nedenlerden biridir. |
| `inconclusive / dns`, `connection_error` veya `timeout` | Yoklamanın çalıştığı ana makineden ad çözümlemeyi, erişilebilirliği ve el sıkışmaya yanıt verilip verilmediğini kontrol edin. |
| `inconclusive / unsupported_runtime`, `local_tls_configuration` veya `unrecognized_group` | Yoklamanın yorumlayıcısını, CA dosyasını, grup desteğini ve varsa bildirilen grubu kontrol edin. |

`--require-hybrid` seçeneğiyle sıfırdan farklı bir çıkış kodu alınsa bile eksiksiz bir JSON sonucu ve anlık görüntü üretilebilir. Geçersiz bir komut satırı bağımsız değişkeni, kanıt toplanmadan önce 2 koduyla çıkışa neden olur. Yalnızca geçerli çağrının yazdığı anlık görüntüyü yayımlayın. Tekrarlama komutları ve beklenen sonuçlar için [doğrulama kılavuzuna](../TESTING.md) bakın.

## Mevcut pytest denetimini dışa aktarın

```sh
python -m pytest examples/test_upload.py \
  --pqtls-metrics-file client.prom \
  --pqtls-service upload-worker --pqtls-environment staging
```

`--pqtls-python` seçeneği yine gerekli desteğe sahip ayrı bir yardımcı yorumlayıcıyı gösterebilir. `--pqtls-metrics-file` seçeneği verilmezse pytest telemetri üretmez. Verildiğinde son anlık görüntüyü, xdist işçilerinden (worker) gelen sayımlar da dahil olmak üzere yalnızca kontrolcü (controller) yazar. İş yükünü temsil eden entegrasyon testlerini seçin. Prototipin kasıtlı olarak yazılmış kendi geri düşme (fallback) ve güven hatası testleri, dahil edilirlerse bu gözlemleri üretir. Test savlamaları (assertion), pytest çıkış kodunu belirlemeye devam eder. El sıkışma hibrit olsa bile, uygulamaya ait ilgisiz bir savlama başarısız olabilir.

## Metrikler

| Metrik | Bir örneğin (sample) anlamı |
| --- | --- |
| `pqtls_last_run_observations{service,environment,check,result}` | Son çalıştırmadaki gözlemleri sayan gösterge (gauge). Sonuç hibrit, klasik veya belirsizdir. Bir uç nokta denetimi tek bir gözlem üretir. Fixture için, istek taşıyan ve tamamlanmış bir bağlantı tek bir gözlem üretir. El sıkışma hataları ve kanıt içermeyen fixture'lar belirsiz sonuçlara eklenir. Karışık bir çalıştırma birden çok sonuç bildirebilir. |
| `pqtls_last_run_timestamp_seconds{service,environment,check}` | Unix zamanı olarak tamamlanma anı. Yeni tamamlanmış bir denetimi, hâlâ kazınmakta (scrape) olan eski bir anlık görüntüden ayırt etmek için bu göstergeyi kullanın. |
| `pqtls_last_run_duration_seconds{service,environment,check}` | Bağlantı kurulumu dahil, uç nokta denetiminde geçen süre; fixture için ise pytest oturumunda geçen süre. |

`check` etiketi `deployed_endpoint` veya `client_fixture` değerini alır. Her hizmet/ortam/denetim kimliği için tek bir üretici ve tek bir hedef bulundurun. Bağımsız olarak izlenen uç noktalar için ayrı ve sabit hizmet adları kullanın. Ana makine adları, URL'ler, işlem hattı (pipeline) kimlikleri, commit'ler, kullanıcılar ve ham hata iletileri metrik etiketlerine konmaz. Ayrıntılı tanılama bilgilerini JSON iş yapıtında (artifact) tutun. Bu örnekler sentetik denetimleri ve test trafiğini temsil eder. Son kullanıcıların hibriti gerçekte ne ölçüde benimsediğini görmek için TLS sonlandırıcıdan alınan ayrı trafik ölçümleri gerekir.

## Kayma izleme

Disk üzerindeki politika ve çalışma zamanındaki politika için birbirinden bağımsız uyarılar almak üzere [isteğe bağlı kayma denetimini](../nginx/DRIFT.md) kurun. Eksik çalıştırma uyarıları için beklenen denetimleri sabit `policy_drift` kimliği altında kaydedin.

## Prometheus ve Alertmanager'a bağlayın

Araç seti uyarılarını bir kanala yönlendirmek ve düzelme iletileri almak için [isteğe bağlı Slack kurulumunu](slack/README.md) izleyin.

**Kalıcı çalıştırıcı.** Ana makinede zaten Node Exporter çalışıyorsa metrik yolunu, onun yapılandırılmış textfile collector dizinindeki benzersiz bir `.prom` dosyası olarak ayarlayın. Araç, dosyayı atomik olarak yenisiyle değiştirir. Her hizmet, ortam ve denetim için ayrı bir yol kullanın. Paylaşılan bir dosya sisteminde her kimlik için yazmaları sıraya koyun.

**Geçici CI çalıştırıcısı.** Pakete dahil [GitLab şablonu](../ci/gitlab-pqtls.yml), her sonucu HTTPS PUT ile bir Prometheus Pushgateway'e yayımlayabilir. `PQTLS_PUSHGATEWAY` değişkeni tanımlı değilse yalnızca yerel CI yapıtlarını saklar. Çalıştırıcının ağ geçidine erişimini ve güven köklerini yapılandırın. Prometheus'u ağ geçidini kazıyacak biçimde yapılandırın, ardından aşağıdaki kural dosyalarını yükleyin. Platform ekibi, kurulu wheel paketini, Python çalışma zamanını ve curl aracını paylaşılan CI imajına koyabilir. Şablon dahil edildikten sonra örnek bir iş:

```yaml
check_uploads_tls:
  extends: .pqtls-check
  stage: verify
  needs:
    - job: deploy_staging
      artifacts: true
  variables:
    PQTLS_SERVICE: uploads-api
    PQTLS_ENVIRONMENT: staging
    PQTLS_ENFORCE: "0"
```

`verify` aşamasını, hazırlık ortamına (staging) dağıtım ile üst aşamaya alma (promotion) arasında tanımlayın. Dağıtım işi, `DEPLOYED_URL` değişkenini bir dotenv raporuyla dışa aktarır. Ağ geçidi URL'sini platform yapılandırması üzerinden sağlayın. Uygun olduğunda kapıyı (gate) `PQTLS_ENFORCE=1` ayarıyla etkinleştirin. Çalıştırıcının ağ yolunu ve kimlik doğrulamasını çalıştırmalar arasında tutarlı tutun. Bir hizmet kullanımdan kaldırılırken, o hizmetin envanter kuralını ve ağ geçidi grubunu ya da textfile dosyasını silin.

[pqtls.rules.yml](pqtls.rules.yml) dosyasını Prometheus `rule_files` ayarı üzerinden yükleyin. Zamanlanmış denetimler için [expected.example.yml](expected.example.yml) dosyasını kopyalayın ve gerçekten beklediğiniz hizmet/ortam/denetim kimliklerini kaydedin. Prometheus'u mevcut Alertmanager kurulumunuza bağlayın ve uyarıları `severity` ile `service` etiketlerine göre yönlendirin.

| Uyarı | Tetikleyici ve operatörün yapacağı işlem |
| --- | --- |
| `PQTLSHybridRegression` | Önem derecesi: yüksek. Güncel bir denetim, aynı kimlik için önceki 24 saat içinde kaydedilmiş yalnızca hibrit bir çalıştırmanın ardından klasik anahtar değişimi gözlemledi. Dağıtımı ve TLS yapılandırmasını inceleyin. |
| `PQTLSClassicalObserved` | Önem derecesi: uyarı. Güncel bir denetim, yakın zamanda doğrulanmış böyle bir referans (baseline) olmadan klasik anahtar değişimi gördü. Geçiş kapsamını gözden geçirin. Gerileme uyarısı geçerli olduğu sürece bu uyarı bastırılır. |
| `PQTLSCheckInconclusive` | Önem derecesi: uyarı. Güncel bir çalıştırma, başarısız bir el sıkışma veya eksik kanıt içeriyor. Nedeni için yoklamanın JSON çıktısını veya pytest hatasını okuyun. |
| `PQTLSCheckMissing` | Önem derecesi: uyarı. Beklenen bir denetimin 30 dakikadan yeni bir örneği yok ve bu durum kesintisiz 5 dakikadır sürüyor. Bu, hiç rapor göndermemiş kayıtlı bir denetimi de kapsar. Çalıştırıcıyı, yayımlamayı ve kazımayı kontrol edin. |

Pakete dahil eşikler, yaklaşık 10 dakikada bir yapılan düzenli bir denetimi varsayar. Yalnızca dağıtımda çalışan bir iş, ortada bir sorun olmadan günlerce sessiz kalabilir. Böyle bir işi eksik veri uyarıları için yalnızca ona düzenli bir çalışma sıklığı da veriyorsanız kaydedin ya da pencereleri işin zamanlamasına göre ayarlayın. Güncel gözlemler, kural değerlendirildiğinde ilgili koşulu ortadan kaldırır. Anlık görüntü toplama, iki kazıma arasındaki kısa ömürlü bir durum değişikliğini kaçırabilir; CI JSON yapıtları ise her çalıştırmayı saklar.

## Kuralları doğrulayın

```sh
cd monitoring
promtool check rules pqtls.rules.yml expected.example.yml
promtool test rules pqtls.rules.test.yml
```

Senaryolar ilk klasik gözlemi, teyit edilmiş gerilemeyi, düzelmeyi, belirsiz bir gözlemi, güncelliğini yitirmiş bir anlık görüntüyü ve hiç rapor göndermemiş bir hizmeti kapsar. Güncel kapsamı Grafana'da grafiğe dökmek için `pqtls_last_run_observations{check="deployed_endpoint",result="hybrid"} and on(service,environment,check) pqtls:recent_check` ifadesinden oluşan bir Prometheus tablosu kullanın. Denetimin saniye cinsinden yaşı için `time() - pqtls_last_run_timestamp_seconds` ifadesini kullanın.

Kaynaklar: [Prometheus toplu iş metrikleri](https://prometheus.io/docs/practices/pushing/), [uyarı kuralları](https://prometheus.io/docs/prometheus/latest/configuration/alerting_rules/), [kural testleri](https://prometheus.io/docs/prometheus/latest/configuration/unit_testing_rules/).
