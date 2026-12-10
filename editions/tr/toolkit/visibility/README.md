# Pano ve dağıtım raporları

## Canlı Grafana panosu

Docker Compose ve Python 3 bulunan bir Linux ana makinesinde, arşivden çıkarılmış araç setinin içinden `sh visibility/start.sh` komutunu çalıştırın. `admin` kullanıcısıyla, `visibility/.env` dosyasındaki başlangıç parolasını kullanarak oturum açın. **TLS migration evidence** panosunu `http://127.0.0.1:3000/d/pqtls-overview` adresinde açın. Başlatma betiği Grafana, Prometheus ve bir textfile dışa aktarıcısını (exporter) geri döngü (loopback) üzerinde hazırlar. Ortam dosyasını gizli tutun. Kalıcı birimler (volume) Grafana ve Prometheus verilerini saklar. Yığını durdurmak için visibility dizininde `docker compose stop` komutunu kullanın.

Rust toplayıcısını (collector) aynı ana makinede NGINX ile birlikte başlatın. Toplayıcının varsayılan kazıma (scrape) adresi `127.0.0.1:9469` şeklindedir. Hizmet/ortam etiketlerini `visibility/prometheus/collectors.json` dosyasında, beklenen denetimleri ise `visibility/prometheus/expected.rules.yml` dosyasında ayarlayın. Fixture, uç nokta ve kayma anlık görüntülerini (snapshot) ayrı `.prom` dosyaları hâlinde `visibility/snapshots/` dizinine gönderin veya başlatmadan önce `PQTLS_SNAPSHOT_DIR` değişkenini mevcut ve okunabilir bir dizine ayarlayın. Anlık görüntüleri oluştururken aynı hizmeti ve ortamı kullanın. Kurallarını düzenledikten sonra Prometheus'u yeniden başlatın. Örnek envanter uploads-api/staging şeklindedir.

Pano; fixture ve uç nokta gözlemlerini, disk/çalışma zamanı kaymasını, kanıt yaşını, canlı trafiği, klasik payı, kaynak/kazıma sağlığını ve eksik olan beklenen denetimleri kapsar. Paneller, yapılandırılmış kaynaklardan gelen kanıta ihtiyaç duyar. Mevcut bir Grafana kurulumunda bu dizindeki `grafana/dashboards/pqtls.json` dosyasını içe aktarın, UID değeri `pqtls-prom` olan bir Prometheus kaynağı hazırlayın ve kazıma işlerini ve envanter kurallarını kendi Prometheus yapılandırmanızla birleştirin. Sağlanan compose kurulumundaki geri döngü URL'leri, Linux ana makine ağını (host networking) varsayar.

## Dağıtım başına bir HTML ve bir PDF

Wheel paketini, ReportLab kitaplığını da içeren reports ekiyle (extra) birlikte kurun. Aynı dağıtıma ait aşağıdaki dosyaları yeni bir kanıt dizininde toplayın. Başarısız denetimler için bile özgün süreç çıkış kodlarını koruyun. İsteğe bağlı kaynakların tümü atlanabilir. Atlananlar her iki raporda da görünür.

| Kaynak | Girdi dosyaları |
|---|---|
| Fixture | pytest tarafından üretilen `fixture.prom` ve pytest çıkış kodunu içeren `fixture.exit` |
| Uç nokta yoklaması (probe) | `probe.prom` ve `probe.exit`; isteğe bağlı olarak stdout çıktısından alınan `probe.json` |
| Kayma denetimi | `drift.prom` ve `drift.exit`; isteğe bağlı olarak stdout çıktısından alınan `drift.json` |
| Toplayıcı | Hedeflenen toplayıcının başarılı tek bir kazımasından elde edilen `collector.prom` ve yakalanma zamanını Unix saniyesi cinsinden içeren `collector.time` |

```sh
python -m pip install 'dist/pytest_pqtls-0.8.0-py3-none-any.whl[reports]'
pqtls-report --service uploads-api --environment staging --deployment release-42 \
  --artifacts ./evidence --output ./reports/release-42
```

`report.html` dosyasını bir tarayıcıda açın, `report.pdf` dosyasını paylaşın veya `report.json` dosyasını inceleyin. Çıktı dizini yeni olmalıdır. Tamamlanmış bir rapor eksik, güncelliğini yitirmiş veya tam olmayan kanıt gösterebilir. Rapor komutunun durumu yapıt (artifact) üretimini anlatır; işlem hattı (pipeline) politikasını ise özgün denetim durumları belirler. Varsayılan güncellik penceresi 1.800 saniyedir. Bunu değiştirmek için `--max-age` seçeneğini, belirli bir dağıtım zaman damgasından sonra toplanmış kanıtı şart koşmak için ise `--since` seçeneğini ayarlayın. Toplayıcı sayıları geçerli sürecin ömrünü kapsar; trafik değişikliklerini görmek için Grafana'nın zaman penceresi panellerini kullanın.

GitLab için `PQTLS_REPORTS=1` ayarını, paketle gelen `.pqtls-check` şablonunu genişleten bir işte tanımlayın ve reports ekini bu işin çalıştırıcı imajına kurun. İş; HTML, PDF ve JSON dosyalarını, saklanan `pqtls-result/` yapıtlarının altına yazar. `PQTLS_EXTRA_EVIDENCE` değişkenini, aynı dağıtıma ait güvenilir fixture, kayma ve toplayıcı işlerinin yapıt dizinine ayarlayın. İş, uç nokta kanıtını kendisi elde eder. Şablonlar ve örnek raporlar, harici bir çalışma alanına hiçbir ileti gönderilmesini gerektirmez.
