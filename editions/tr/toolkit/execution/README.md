# Olaylara bağlı olarak denetim çalıştırma

Wheel paketini, yoklama (probe) ve kayma denetimlerini çalıştırabilen bir Python ortamına kurun. `runner.example.json` dosyasını kopyalayın, örnek kökeni (origin) kendi işlettiğiniz bir kökenle değiştirin ve gözden geçirilmiş referansınızı (baseline) ve NGINX yollarınızı belirtin. Bir hedefin bağımsız değişken listesindeki yollar, kayıt defterini (registry) içeren dizine göre çözümlenir. Çalıştırıcı (runner), denetimler için kendi yorumlayıcısını kullanır. `fixture` hedef türü, eklenti yüklenmiş olarak güvenilir bir pytest test paketini çalıştırır. Bu hedefin bağımsız değişkenlerini kendi testlerinize yönlendirin, testlerin bağımlılıklarını kurun ve ayrı bir yardımcı (helper) yorumlayıcı gerekiyorsa `PQTLS_PYTHON` değişkenini ayarlayın. Fixture hedefinin çalışma ağacını ve testlerini bir CI işiyle aynı güven sınırı içinde tutun.

## Bir teslim modu seçin

| Mod | Girdi ve yürütme | Çıktı |
| --- | --- | --- |
| Olay tetikleyici | `pqtls-run trigger` komutunu başarılı bir dağıtım veya yeniden yükleme kancasından (hook) çağırın. Her olay türü, kendisi için yapılandırılmış hedeflere yönlendirilir. | Hedef başına bir JSON sonucu. Çıkış kodu, işlem hattının (pipeline) ilerleyip ilerlemeyeceğini belirleyebilir. |
| Akış | Satır başına bir JSON nesnesini boru (pipe) ile `pqtls-run stream` komutuna aktarın. Eksiksiz alınan her olay hemen başlatılır. | Her olay işlendikten sonra, stdin açık kalırken hedef başına bir sonucu çıktıya boşaltır. |
| Toplu iş | Aynı biçimi boru ile `pqtls-run batch --batch-size 25` komutuna aktarın. Yürütme, toplu iş dolduğunda veya girdi kapandığında başlar. Hedefler sırayla çalışır. | Toplu iş başına, sonuçların girdi olayına göre gruplandığı bir JSON nesnesi. EOF, son kısmi toplu işi boşaltır. |
| Kuyruklu teslim | Herhangi bir girdi moduna `--queue /path/to/checks.sqlite` seçeneğini ekleyin. Bir toplu işteki kabuller tek bir işlemi (transaction) paylaşır. | Üretici, kesinleştirmeden (commit) sonra onay verir. Ayrı bir yerel işçi (worker) denetimleri yürütür ve sonuçları kaydeder. |

Bir dağıtım işlem hattında, her olaya o işlem hattından alınan sabit bir kimlik (ID) verin. Bir yeniden yükleme kancasında, yalnızca yeniden yükleme başarılı olduktan sonra gönderim yapın.

```sh
pqtls-run trigger --config checks.json --type deployment.finished --id "deploy-$CI_PIPELINE_ID"
pqtls-run stream --config checks.json < events.ndjson
pqtls-run batch --batch-size 25 --config checks.json < events.ndjson
```

Örnek bir girdi satırı şöyledir: `{"id":"reload-42","type":"nginx.reloaded"}`. Fixture örneğinde `ci.test` olayı, kayıt defteri özgün `execution` dizininde bulunduğunda paketle gelen yükleme test paketini seçer. Bir olay yalnızca kimliğini ve kayıtlı türünü sağlar. Uç noktaları, bağımsız değişkenleri ve yönlendirmeyi operatörler kayıt defteri aracılığıyla belirler. Bir CI adımı, hizmet kancası veya mesaj tüketicisi komut satırı aracını (CLI) çağırabilir. Web'e açık bir olay alıcısı için ayrı bir bağdaştırıcı gerekir.

## Yeniden deneme ayarları

Varsayılan olarak Python denetimleri bir kez çalışır. `retries` alanını **ek denemelerin** sayısına ayarlayın. Örneğin 2 değeri toplam 3 denemeye izin verir. Çalıştırıcı genelinde geçerli bir politikayı `retry` altında, denetim türüne özgü bir geçersiz kılmayı `check_types` altında ve isteğe bağlı bir `retry` ayarını her hedefte yapılandırın. Sözlükler bu sırayla birleştirilir. Ardından adı belirtilen işlem, o işlem için yürürlükteki ayarları geçersiz kılar. Neden başına bir bütçe, toplamı azaltabilir. Hedefin `deadline` değeri, yeniden denemeleri ve geri çekilmeyi (backoff) de kapsayacak biçimde yönetilen denetimin tamamını sınırlar (varsayılan 120 saniye).

| Alan | Anlamı | Varsayılan |
| --- | --- | --- |
| `retries` | Bir işte işlem başına en fazla ek deneme sayısı | 0 |
| `delay`, `factor`, `cap` | Saniye cinsinden ilk bekleme, çarpan (sabit gecikme için 1), saniye cinsinden en uzun bekleme | 0.25, 2, 10 |
| `jitter` | 0 ile 1 arasında bir oran. Her bekleme, `delay × (1 − jitter)` ile o andaki üst sınırlı gecikme arasından düzgün dağılımla örneklenir. | 0 |
| `operations` | Ayarları tek tek işlemler için geçersiz kılın. Kullanılabilir adlar şunlardır: `probe`, `resolve`, `config`, `hybrid_capable`, `classical_only`, `tls12`, `metrics` ve `helper_start`. | Devralınır |
| `reason_limits` | Tek bir neden için izin verilen ek denemeler. O nedeni devre dışı bırakmak için 0 kullanın. Desteklenen nedenler şunlardır: `timeout`, `dns`, `name_resolution`, `connection_error`, `nginx_timeout`, `io_transient`, `helper_timeout` ve `helper_busy`. | İşlem bütçesi |

Söz gelimi örnek dosya, API yoklamasına bir zaman aşımından sonra en fazla bir yeniden deneme hakkı verir, tüm işlere yoklamanın `dns` nedeni için en fazla bir DNS yeniden denemesi tanır ve NGINX yapılandırma dökümünün yeniden denenmesini devre dışı bırakır. Kayma çözümleyicisi ise ayrı bir neden olan `name_resolution` değerini kullanır. Geçici hataların karışık bir dizisinde, neden başına her üst sınır da işlem genelindeki toplam da uygulanır.

Bağımsız araçlar için iç yeniden deneme politikasını ayrı bir JSON dosyasına koyun ve aşağıdaki herkese açık seçenekleri kullanın. `PQTLS_RETRY_JSON` ortam değişkeninden gelen varsayılanlar dosyayla birleştirilir. Bağımsız araçlardaki `--retries` seçeneği, genel ve işleme özgü yeniden deneme sayılarını geçersiz kılar; neden başına üst sınırlar ise yürürlükte kalır. Yönetilen işler, kayıt defterinden çözümlenen politikayı kullanır.

```sh
pqtls-check https://api.example.test --retry-config retry.json --require-hybrid
pqtls-drift check --baseline approved.json --config /etc/nginx/nginx.conf --retries 0
pytest --pqtls-retry-config retry.json --pqtls-helper-retries 2
```

Klasik bir müzakere, bir sertifika doğrulama hatası, açık bir TLS reddi ve teyit edilmiş kayma, ilgili işlemleri için nihai gözlemlerdir. Yardımcı yeniden denemeleri yalnızca başlatmayı kapsar. Normal denetim yeniden denemeleri bir pytest savlamasını (assertion) veya bir uygulama isteğini asla yeniden çalıştırmaz. Çökme sonrası kurtarma, kuyruğa alınmış bir test paketinin tamamını yeniden oynatabilir; bu nedenle tekrarlanamayan etkileri olan testler için `--crash-retries 0` seçeneğini tercih edin. Geçici bir anlık görüntü (snapshot) yazma hatası, el sıkışmayı (handshake) tekrarlamadan yayımlamayı tekrarlayabilir. Bağımsız komutlar, yeniden deneme uyarılarını ve tükenme hatalarını JSON olarak stderr akışına yazar. Yönetilen çalıştırıcı bu tanılama bilgilerini sonuca ekler.

## Kuyruk işlemleri ve hata yönetimi

Veritabanını kalıcı yerel depolamadaki yazılabilir bir dizinde oluşturun ve aynı ana makinede bir işçi çalıştırın. Üretici, her denetimin bağımsız değişkenlerini ve çözümlenmiş yeniden deneme politikasını kaydeder. Başvurulan CA, referans ve yapılandırma dosyalarını işçinin erişebileceği durumda tutun.

```sh
pqtls-run trigger --config checks.json --type nginx.reloaded --id reload-42 --queue ./checks.sqlite --capacity 500
pqtls-run work --queue ./checks.sqlite --follow --poll 0.5 --crash-retries 1
pqtls-run result --queue ./checks.sqlite --id reload-42
pqtls-run prune --queue ./checks.sqlite --older-than 604800
```

- Bir veritabanı, eşzamanlı üreticileri ve tek bir işçiyi kabul eder. Tek bir olayın tüm hedefleri kuyruğa birlikte girer. Kapasiteyi aşan bir olay `queue_full` ve çıkış kodu 2 döndürür. Üreticileri aynı kapasiteyle yapılandırın ve reddedilen bir olayı yer açıldığında yeniden gönderin. Varsayılan kapasite 10.000 bekleyen iştir.
- Aynı kimlik ve türün yeniden sunulması, olay saklandığı sürece `duplicate` döndürür. Çakışan bir tür `id_conflict` döndürür. Doğrudan (inline) çalıştırmalar, kimlik yinelense bile her girdi için yürütülür.
- İşçi, tamamlanan bir sonucu çıktıya vermeden önce kaydeder. Sonucu kesinleştirmeden önce kesintiye uğrarsa işi yeniden oynatabilir. Varsayılan ayar bir ek başlatmaya izin verir. `--crash-retries 0` seçeneği, kurtarma sırasında işin kesintiye uğradığını açıkça belirten bir hata kaydeder. Bir denetim sırasında öldürülen bir süreç, o denemeyi bitirmekte olan alt sürecini geride bırakabilir. Metrik yayımlama gibi dış etkileri tekrarlanabilir sayın. Bu kuyruk, sınırlı çökme kurtarması olan yerel, en az bir kez (at-least-once) işleme için tasarlanmıştır.
- `work` komutu bekleyen işleri işleyerek kuyruğu boşaltır ve çıkar. `--limit N` seçeneği bir çalıştırmayı sınırlar, `--follow` seçeneği ise daha fazla olay bekler. `result` komutu bekliyor, çalışıyor veya tamamlandı durumunu, başlatma sayısını ve kaydedilmiş kanıtları döndürür. Bu komutun çıkış kodu sorgulamanın kendisini anlatır. Denetimin sonucu için saklanan iş çıkış kodunu okuyun. Budama (prune), tamamlanmış kayıtları ve bunların tekilleştirme (deduplication) geçmişini kaldırır.
- Geçersiz olaylar, satırı belirten bir hata üretir ve sonraki girdiler işlenmeye devam eder. Geçersiz çalıştırıcı yapılandırması, depolama hataları, iş başına süre sınırının dolması veya başarısız bir denetim süreci hata üretir. Çalıştırıcı, belirsiz bir denetim veya operasyonel hata için çıkış kodu 2, zorunlu kılma modunda bir politika ihlali için 1 ve başarılı yürütme için 0 kullanır. Yalnızca raporlama modundaki bir yoklama, çıkış kodu 0 ile klasik uyarısı döndürebilir. Bir fixture hedefi pytest hükmünü, çıkış kodunu ve son özet satırını bildirir. Başarısız testler 1 ile çıkar, pytest yapılandırma veya test toplama (collection) hataları ise 2 değerine eşlenir. Bir toplu iş veya kuyruk boşaltma için en büyük çıkış kodu geçerli olur. Kuyruğa yazan bir üreticinin 0 ile çıkması yalnızca kabulü onaylar.
- Tamamlanan her yoklama veya kayma işi, bir metrik anlık görüntüsünün yayımlanması başarısız olsa bile, mevcut olduğunda TLS kanıtını taşır. Katı bir iş süre sınırı, bir denetimi eksiksiz kanıt üretmeden önce kesebilir. Veritabanı ve günlük erişimini, bu kanıtla ilgilenen operatörlerle sınırlayın.

## Toplayıcı ve entegrasyonlar

Ayrı Rust süreci NGINX günlüklerini sürekli izler. `--poll-ms`, `--retry-ms`, `--retry-max-ms` ve `--max-retries` seçenekleri, toplayıcı (collector) başına sorgulamayı (polling) ve kaynak kurtarmayı yönetir. Varsayılan olarak 100 ms sorgulama aralığı ve sınırsız denemeyle sabit 100 ms yeniden deneme aralığı kullanır. Başarılı bir okuma, art arda hata bütçesini sıfırlar. Üst sınırlı üstel geri çekilme için daha yüksek bir en uzun gecikme ayarlayın. Bütçe tükendiğinde izleyici durur, metrik uç noktasını erişilebilir tutar ve `pqtls_live_log_source_up 0` bildirir. Kaynağı düzelttikten sonra onu yeniden başlatın. Kısmi ve bozuk biçimli günlük kayıtları, toplayıcının mevcut sınırlı ayrıştırıcısını ve sayaçlarını kullanmaya devam eder.

GitLab Pushgateway örneği, curl ile teslim için `PQTLS_PUSH_RETRIES`, `PQTLS_PUSH_RETRY_DELAY` ve `PQTLS_PUSH_TIMEOUT` değişkenlerini sunar. Slack bildirimlerinin gruplandırılması ve teslimi Alertmanager'ın sorumluluğunda kalmaya devam eder. İş yeniden deneme ayarları denetimler için geçerlidir. Bildirim zamanlamasını [Slack entegrasyonunda](../monitoring/slack/README.md) yapılandırın.
