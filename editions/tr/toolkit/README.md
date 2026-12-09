# pytest-pqtls

0.8.0 sürümü, [canlı bir pano ve dağıtım raporları](visibility/README.md) ekler.

0.7.0 sürümü, [yapılandırılabilir yeniden denemeler, toplu işler, akışlar ve kalıcı bir olay kuyruğu](execution/README.md) eklemişti. Adlandırılmış pytest test paketlerini, dağıtım yoklamalarını (probe) ve kayma denetimlerini doğrudan (inline) tetikleyin veya yerel bir işçiye (worker) gönderin. Mevcut komutlar tek başlarına da çalışmaya devam eder.

İsteğe bağlı [NGINX kayma denetimi](nginx/DRIFT.md), gözden geçirilmiş bir yapılandırma parmak izini diskteki dosyalarla karşılaştırır ve uç noktanın neleri kabul ettiğini ayrıca denetler. Normal istemciler hâlâ hibrit müzakere ederken bile, hibritin zorunlu olduğu bir uç noktanın klasik bağlantılara sessizce izin verdiğini tespit eder. Denetim, mevcut Prometheus uyarılarıyla ve isteğe bağlı Slack uyarılarıyla bütünleşir.

| Şunu öğrenmeniz gerektiğinde buradan başlayın… | Ne çalıştırılır | Kanıt |
| --- | --- | --- |
| Uygulamamızın gerçek HTTP istemcisi X25519MLKEM768 grubunu müzakere edebiliyor mu? | `pq_tls_server` pytest fixture'ı. İstemciyi fixture'ın URL'sine yönlendirin ve geçici CA'sına güvenmesini sağlayın. | Tamamlanan test isteklerindeki gruplar ve ayrıca fixture'ın gördüğü başarısız el sıkışmalar (handshake). |
| Dağıtılmış TLS uç noktası, yoklamamızla neyi müzakere edecek? | Aynı wheel paketini kurun, ardından `pqtls-check https://your-host` komutunu çalıştırın. | Doğrulanmış tek bir TLS 1.3 el sıkışması. Yoklama hiçbir HTTP isteği göndermez. |
| Bu NGINX dağıtımında istemciler ne kullanıyor? | `pqtls-collector` toplayıcısını HTTPS erişim günlüğünün yanında çalıştırın ve `/metrics` yolunu kazıyın (scrape). | O TLS sonlandırıcıda, müzakere edilen grup sınıfına göre istek sayıları. |

Kurulum için [aşağıdaki fixture örneğini](#run-the-demo), [yoklama ve telemetri kılavuzunu](monitoring/README.md) veya [toplayıcı hızlı başlangıcını](collector/README.md) izleyin. Sonuçları karşılaştırmak, test paketlerini tekrarlamak ve test edilmiş sınırları görmek için [doğrulama kılavuzunu](TESTING.md) kullanın.

<a name="run-the-demo"></a>
## Demoyu çalıştırın

Arşivi açın, `pytest-pqtls` dizinine geçin ve şu komutları çalıştırın. En basit yol, OpenSSL 3.5+ ile bağlanmış ve hibrit grubun kullanılabildiği bir Python 3.15+ kurulumu kullanmaktır.

```sh
python3.15 -m venv .venv
. .venv/bin/activate
python -m pip install ./dist/pytest_pqtls-0.8.0-py3-none-any.whl
python -m pytest -q -s examples/test_upload.py
```

PowerShell'de ortamı `.venv\Scripts\Activate.ps1` ile etkinleştirin. Eklenti, pytest giriş noktası (entry point) üzerinden kaydedilir. Kaynaktan kurulum da `python -m pip install .` komutuyla yapılabilir.

Beklenen sonuç, başarılı bir yükleme ve `{'X25519MLKEM768': 1}` çıktısıdır. *Aynı* testte bir gerilemeyi POSIX kabuğunda göstermek için şunu çalıştırın:

```sh
PQTLS_DEMO_CLASSICAL=1 python -m pytest -q examples/test_upload.py
```

Bu komut kasıtlı olarak 1 koduyla çıkar. Yükleme 200 döndürür, ardından fixture gözlemlenen klasik grubu bildirir. PowerShell'de, pytest çalıştırmadan önce `$env:PQTLS_DEMO_CLASSICAL = "1"` atamasını yapın ve sonrasında `Remove-Item Env:PQTLS_DEMO_CLASSICAL` komutuyla kaldırın.

## Uygulamanızın gerçek Python çalışma zamanını kullanın

Uygulama daha eski bir Python sürümü kullanıyorsa wheel paketini uygulamanın test ortamına kurun. Yardımcıyı (helper), gerekli desteğe sahip ayrı bir yorumlayıcıya yönlendirin. Bu yorumlayıcı altında yalnızca sunucu çalışır.

```sh
python -m pytest --pqtls-python=/path/to/python3.15 -q -s examples/test_upload.py
```

`PQTLS_PYTHON` değişkeni, bir CI işi için aynı yolu ayarlar. Uygulama yorumlayıcısı eklentiyi Python 3.10+ üzerinde yükleyebilir ve olumlu demonun geçmesi için hibrit grubu desteklemelidir. Uygulamanızın çalışma zamanında hibrit desteği yoksa beklenen sonuç, başarısız bir savlamadır (assertion). Yardımcıyı bir geliştirme makinesinde hazırlamanın bir yolu `uv python install 3.15` komutudur; ardından `uv python find 3.15` komutunun verdiği yolu kullanın.

## Mevcut bir teste ekleyin

Uygulamanızın normal istemcisini ve yeni bir bağlantı kullanın. Fixture'ın temel URL'sini ve geçici CA'sını, uygulamanızın hâlihazırda kullandığı yapılandırma yolları üzerinden verin. Uygulamanın olağan anahtar değişimi ayarlarını koruyun. Bu örnek, bu seçeneklere sahip mevcut bir istemci fabrikası (client factory) olduğunu varsayar.

```python
def test_document_submission(pq_tls_server):
    client = make_document_client(
        base_url=pq_tls_server.url,
        ca_bundle=pq_tls_server.ca_file,
    )
    assert client.upload(b"test document").status_code == 200
    pq_tls_server.assert_hybrid_key_exchange()
```

Fixture, herhangi bir yolda GET ve sabit uzunluklu POST isteklerini kabul eder ve HTTP/1.x üzerinden `200 ok` döndürür. İstemciler geri döngüye (loopback) doğrudan erişebilmeli ve fixture CA'sına güvenebilmelidir. Uygulamaya özgü bir yanıt, HTTP/2 veya parçalı (chunked) yükleme gerektiren testler için bir genişletme gerekecektir. Her fixture örneğinin kendi portu, CA'sı, yardımcısı ve gözlemleri vardır. Fixture, her yanıttan sonra bağlantıyı kapatır ve istek gövdelerini atar.

| Sonuç | Anlamı |
| --- | --- |
| Geçti | En az bir istek tamamlandı ve gözlemlenen, istek taşıyan her bağlantı hedef hibrit grubu müzakere etti. Savlama, grup sayılarını döndürür. |
| Klasik grup bildirildi | HTTP isteği klasik anahtar değişimi kullanarak çalıştı. İstemcinin TLS kitaplığını ve yapılandırılmış grupları kontrol edin. |
| Tamamlanmış istek yok, el sıkışma hatası veya eksik grup | Fixture'ın elinde temiz kanıt yok. Savlama başarısız olur ve nedenini bildirir. |
| Yardımcı kurulum hatası | Seçilen yorumlayıcıyı, bağlandığı OpenSSL kitaplığını ve kullanılabilir grupları kontrol edin. |

Bu, testin kullandığı bağlantıları ölçer. Üretim ortamındaki bir yük dengeleyici veya vekil sunucu (proxy) farklı bir grup müzakere edebilir. Geçici CA, geleneksel sertifika imzaları kullanır. Üretim trafiği, kuantum sonrası imzalar ve diğer uygulama protokolleri kendi denetimlerini gerektirir.

## Prototip testlerini tekrarlayın

Ek test bağımlılıklarını pytest ile aynı ortama kurun, ardından şunu çalıştırın:

```sh
python -m pip install '.[test]'
python -m pytest -q -n 2 tests examples
```

Testler; urllib ve HTTPX kitaplıklarını, hibrit ve klasik istemcileri, karışık bağlantıları, hiç istek olmamasını, sertifika reddini, kurulum hatalarını ve bir savlamadan sonraki temizliği (teardown) kapsar. Örnek, yüklemeyi normal istemci varsayılanlarıyla çalıştırır. Sürümle birlikte gelen wheel paketini yeniden oluşturmak için `python -m pip wheel --no-deps . -w dist` komutunu çalıştırın.
