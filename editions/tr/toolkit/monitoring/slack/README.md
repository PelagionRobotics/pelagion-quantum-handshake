# Araç seti uyarılarını Slack'e gönderin

Ekibiniz bir TLS uyarısı tetiklendiğinde bir Slack iletisi, uyarı kalktığında da bir ileti daha almak istiyorsa bu entegrasyonu etkinleştirin. Araç setinin kurallarını Prometheus değerlendirir. Alertmanager bu kuralların bildirimlerini gruplar ve bir Slack gelen webhook'u (incoming webhook) için seçilmiş kanala iletir. Slack'e teslim, NGINX istek yolundan bağımsız çalışır. Toplayıcı (collector), yoklama (probe) ve fixture, Slack devre dışıyken de çalışabilir.

## Bir kanal bağlayın

1. Çalışma alanınızdaki bir Slack uygulamasında Incoming Webhooks özelliğini etkinleştirin. **Add New Webhook to Workspace** seçeneğine tıklayın, hedef kanalı seçin ve uygulamayı yetkilendirin. Modern bir gelen webhook o kanala bağlıdır. [Slack gelen webhook kurulumu](https://docs.slack.dev/messaging/sending-messages-using-incoming-webhooks/)
2. Webhook URL'sinin tamamını gizli değer (secret) olarak saklayın ve Alertmanager'ın okuyabileceği bir dosya olarak `/run/secrets/pqtls-slack-webhook` yoluna bağlayın (mount). Dosya yalnızca URL'yi içerir. Gizli değeriniz başka bir yere bağlanıyorsa alıcıdaki (receiver) `api_url_file` ayarını değiştirin. URL'yi Git'e ve CI yapıtlarına (artifact) koymayın.
3. [receiver.yml](receiver.yml) dosyasını, mevcut Alertmanager yapılandırmanızdaki **receivers** listesiyle birleştirin. Örnek kanal adını, o webhook için yetkilendirilen kanalla eşleşecek biçimde değiştirin. [route.yml](route.yml) dosyasını, aynı uyarıları yakalayabilecek mevcut alt rotalardan önce gelecek biçimde **route.routes** listesiyle birleştirin. Her iki dosya da YAML liste parçasıdır. [Alertmanager yapılandırması](https://prometheus.io/docs/alerting/latest/configuration/#slack_config)
4. Yapılandırmanın tamamı üzerinde `amtool check-config /path/to/alertmanager.yml` komutunu çalıştırın, ardından Alertmanager'ı olağan dağıtım sürecinizle yeniden yükleyin. Mevcut bir kurulumda, hizmet etiketlerinize göre yönlendirmeyi de `amtool config routes test --config.file=/path/to/alertmanager.yml alertname=PqTlsLiveLogUnavailable job=pqtls-collector` komutuyla kontrol edin.
5. Araç setinin [fixture ve yoklama kurallarını](../pqtls.rules.yml) ve/veya [canlı toplayıcı kurallarını](../../collector/examples/pqtls-live.rules.yml) Prometheus'a yükleyin. Prometheus'un uyarıları Alertmanager kurulumunuza ilettiğinden emin olun. Bu bağlantı zaten varsa onu yeniden kullanın. Aynı ana makinedeki hizmetler için asgari bir Prometheus örneği şöyledir:

   ```yaml
   alerting:
     alertmanagers:
       - static_configs:
           - targets: ["127.0.0.1:9093"]
   ```

Ayrı kapsayıcılar (container) veya makineler için Prometheus'tan erişilebilen Alertmanager hizmet adresini kullanın. Mevcut susturmalar (silence), engelleme (inhibition) kuralları ve bildirim zaman pencereleri geçerliliğini korur.

## Slack'te neler görünür

| Kaynak | Örnek uyarı | İletideki bağlam |
| --- | --- | --- |
| Dağıtım yoklaması | `PQTLSHybridRegression` | Hizmet, ortam, denetim ve kuralın özeti |
| Metrikleri etkinleştirilmiş pytest fixture'ı | `PQTLSClassicalObserved` | Hizmet, ortam, denetim ve kuralın özeti |
| Politika kayması | `PQTLSPolicyDrift` | Hizmet, ortam, denetim ve etkilenen boyut (disk veya çalışma zamanı) |
| Canlı NGINX toplayıcısı | `PqTlsLiveClassicalShareHigh` | Varsa job ve instance etiketleri, ayrıca kuralın özeti |

Bir olay sırasında ileti başlığı `FIRING` sözcüğüyle başlar. Gruptaki uyarılar kalktığında ise `RESOLVED` sözcüğüyle başlar. Çözüldü bildirimi, kural koşulunun ortadan kalktığı anlamına gelir. Örneğin, artık her istemcinin hibrit müzakere ettiğini kanıtlamaz.

Rota, araç setinin `PQTLS` ve `PqTlsLive` uyarı adı önekleriyle eşleşir. İlk grup için 30 saniye bekler, sonraki değişiklikleri beş dakikalık aralıklarla toplu olarak gönderir ve süregelen uyarıları dört saat sonra yeniden hatırlatır. Operatörler bu ayarları değiştirebilir. `continue: true` ayarı sayesinde, sonra gelen ve eşleşen kardeş rotalar da bildirim gönderebilir. Yalnızca yedek olarak kullanılan bir üst alıcı, bir alt rota eşleştiği anda atlanır. Mevcut hedefinizin de bu uyarıları alması gerekiyorsa onu açıkça eşleşen bir kardeş rota yapın veya Slack yapılandırmasını uygun mevcut alıcıya ekleyin. Hem bir araç seti uyarısını hem de ilgisiz bir uyarıyı birleştirilmiş yönlendirme ağacı üzerinde doğrulayın.

Devre dışı bırakmak için Slack alt rotasını ve alıcısını kaldırın, ardından yeniden yükleyin. Kanalı değiştirmek için yeni kanal için yetkilendirilmiş bir webhook oluşturun, ardından bağlanmış gizli değeri ve alıcı yapılandırmasını güncelleyin.

<a name="verify-locally"></a>
## Yerelde doğrulayın

Alertmanager ve amtool kullanılabilir durumdayken, arşivden çıkarılmış araç setinin kök dizininden şunu çalıştırın:

```sh
python3 monitoring/slack/smoke.py --alertmanager alertmanager --amtool amtool
```

Test, birleştirilmiş bir yapılandırmayı doğrular, gerçek bir Alertmanager başlatır, onun API'si üzerinden sentetik uyarılar gönderir ve yerel bir HTTP sunucusuna teslim edilen Slack eklerinin (attachment) veri yüklerini inceler. Dört kaynağın tümü için tetiklenme ve çözülme bildirimlerini denetler, önceden var olan bir hedefi korur ve ilgisiz bir uyarıyı Slack'in dışında tutar. Test, gruplama aralıklarını kısaltır ve Slack kimlik bilgisi gerektirmez. Canlı bir Slack teslimi için kanalınızın webhook'u ve etkinleştirilmiş bir dağıtım gerekir.
