# Yapılandırmadaki ve çalışma zamanındaki politika kaymasını saptayın

Dağıtılmış bir NGINX dinleyicisinin onaylı bir TLS politikasına hâlâ uyup uymadığını bilmeniz gerektiğinde `pqtls-drift` aracını kullanın. Tek başına bir hibrit müzakere, hem hibriti tercih eden hem de zorunlu tutan profilde başarılı olabilir. Bu denetim, NGINX dosyalarını onaylı bir parmak iziyle karşılaştırır ve çalışan uç noktayı, yalnızca klasik bir teklif de dahil olmak üzere yeni TLS bağlantılarıyla sınar. HTTP isteği göndermez; NGINX'i hiçbir zaman yeniden yüklemez, politikayı da düzeltmez.

## Bir referansı bir kez onaylayın

Araç setinin wheel paketini denetim aracının çalışacağı ana makineye kurun ve çalışma zamanı testleri için hibrit destekleyen OpenSSL 3.5+ ile bağlanmış bir Python 3.15+ kullanın. Denetim aracı, dağıtımı doğrulamak için kullanılanla aynı NGINX çalıştırılabilir dosyasına, ana yapılandırmaya, öneke (prefix), izinlere ve dosya sistemi görünümüne ihtiyaç duyar. NGINX örneğiniz özel bir önek kullanıyorsa `--prefix` seçeneğini ayarlayın. Sahibi olduğunuz dinleyicinin HTTPS kökenini (origin) seçin.

```sh
pqtls-drift baseline --config /etc/nginx/nginx.conf \
  --policy require-hybrid --origin https://api.example.com \
  > api-baseline.candidate.json
```

Adayı, gözden geçirilmiş ve iyi durumda olduğu bilinen bir dağıtımdan veya aynı yollara bağlanmış (mount) eşdeğer bir derlemeden üretin. Amaçlanan politikayı, uç noktayı ve özeti (digest) gözden geçirin. İyi durumda olduğu bilinen o dinleyiciye karşı bir denetim çalıştırın, ardından kabul edilen JSON dosyasını sürüm kontrolünde veya salt okunur bir dağıtım yapıtında (artifact) saklayın. Onaylı dosyanın değiştirilmesi, operatörün ayrıca yapacağı bir işlemdir. Zamanlanmış denetimler onaylı dosyayı yalnızca okur. Kasıtlı bir değişiklikte, yeni bir adayı kabul etmeden önce gözden geçirin.

JSON dosyası kökeni, beklenen profili, şema sürümünü ve başarılı `nginx -T` çıktısının tamamının SHA-256 özetini içerir. Yapılandırma dökümü içermez. Parmak izi; ana yapılandırmanın ve dahil edilen yapılandırmaların metnini, dosya adlarını ve sıralamayı kapsar. Yorumlardaki veya ilgisiz NGINX yönergelerindeki düzenlemeler de disk kayması (drift) olarak işaretlenir. Başvurulan sertifika/anahtar içerikleri, dış ortam ve alternatif süreç başlatma bayrakları bu parmak izinin dışındadır. Eksik veya geçersiz bir yapılandırma, belirsiz bir disk sonucu verir. [NGINX komut satırı başvurusu](https://nginx.org/en/docs/switches.html)

## Dağıtımdan sonra ve düzenli aralıklarla çalıştırın

```sh
pqtls-drift check --baseline /etc/pqtls/api-baseline.json \
  --config /etc/nginx/nginx.conf \
  --metrics-file /var/lib/node_exporter/textfile_collector/api-drift.prom \
  --service api --environment production
```

Özel güven kökleri için `--ca-file /path/to/private-ca.pem` seçeneğini ekleyin. Belirli bir replikayı denetlemek için `--connect-ip 192.0.2.10` seçeneğini ekleyin. İstemci, SNI ve sertifika doğrulaması için yine onaylı kökenin ana makine adını (hostname) kullanır. Her çalıştırma, teklifleri için tek bir hedef IP seçer. Bir yük dengeleyici yine de her TCP bağlantısı için farklı arka uçlar seçebilir. Replika başına güvence için ilgili her arka ucu doğrudan hedefleyin; metrik kimliğini ve dosyasını da ayrı tutun. Yol, TLS'yi denetlenen dinleyicide sonlandırmalıdır.

| Disk | Çalışma zamanı | Yorum |
| --- | --- | --- |
| eşleşme | eşleşme | Disk üzerindeki parmak izi eşleşiyor ve örneklenen el sıkışmalar (handshake) beklendiği gibi davrandı. |
| kayma | eşleşme | Dosyalar değişti. Yeniden yüklemeyi bekleyen bir düzenleme, ilgisiz bir düzenleme veya yoklamaların (probe) kapsamı dışındaki bir davranış bunu açıklayabilir. |
| kayma | kayma | Dosyalar değişti ve örneklenen bir el sıkışma, beyan edilen politikayla çelişti. |
| eşleşme | kayma | Dosyalar referansla eşleşiyor, ancak bağlanılan uç nokta farklı davranıyor. Yüklenmiş işçi süreçlerini (worker), kademeli dağıtımın durumunu ve gerçek TLS sonlandırma noktasını kontrol edin. |
| belirsiz | herhangi biri | Disk denetimi yapılandırmayı okuyamadı veya doğrulayamadı. Referans okunabiliyorsa çalışma zamanı kanıtı kullanılabilir olmaya devam eder. |
| herhangi biri | belirsiz | Yoklamanın güvenilir bir sonucu yok; örneğin bir bağlantı, güven veya çalışma zamanı yeteneği hatasının ardından. |

JSON çıktısı genel bir sonucu, birbirinden bağımsız disk/çalışma zamanı sonuçlarını ve eldeki teklif başına kanıtları içerir. 0 çıkış kodu her iki denetimin de eşleştiği, 1 en az bir teyit edilmiş fark bulunduğu, 2 ise kanıtın yetersiz veya çağrının geçersiz olduğu anlamına gelir. Teyit edilmiş bir fark, diğer boyuttaki belirsiz bir sonuca göre önceliklidir.

### Çalışma zamanı testi neyi ortaya koyar

Her iki profil de, hibriti duyuran ama önce klasik bir anahtar payı (key share) gönderen, doğrulanmış bir TLS 1.3 istemcisiyle sınanır. Beklenen seçim X25519MLKEM768 grubudur. Her ikisi ayrıca X25519, P-256 ve P-384 teklif eden yalnızca klasik bir TLS 1.3 istemcisiyle de sınanır. Hibriti tercih eden bir uç nokta bu istemciye hizmet vermelidir. Hibriti zorunlu tutan bir uç nokta ise onu reddetmelidir. Hibriti zorunlu tutan profilde buna ek olarak bir TLS 1.2 denemesi yapılır. O uç noktada doğrulanmış bir klasik başarı veya TLS 1.2 başarısı, politika uyuşmazlığının doğrudan kanıtıdır.

Beklenen bir ret için denetim aracı, bağlanılan yoldan gelen belirli TLS el sıkışma hatası veya protokol sürümü uyarılarını (alert) kabul eder. Geçti sonucu için doğrulanmış bir pozitif kontrol testi de gerekir. Zaman aşımı, DNS hatası, kapanan bağlantı veya başarısız sertifika doğrulaması yeterli kanıt sağlamaz. TLS retleri tek başına, reddeden eşin (peer) kimliğini doğrulamaz ve reddi tam olarak hangi yönergenin yaptığını göstermez. Sonuçlar, bu tekliflerle yapılan yeni tam el sıkışmalar için geçerlidir. Tüm grup kombinasyonlarını, oturum sürdürmeyi veya uygulama katmanı davranışını eksiksiz kapsamaz.

## Uyarı ve düzelme

Denetimi mevcut çalıştırıcınızda, örneğin 10 dakikada bir çalışacak biçimde zamanlayın ve `monitoring/pqtls.rules.yml` dosyasını Prometheus'a yükleyin. Eksik çalıştırma uyarıları istediğinizde, mevcut envanterde beklenen hizmet/ortam için `check: policy_drift` girdisini kaydedin. Paketle gelen anlık görüntü (snapshot) güncellik penceresi 30 dakikadır. Fixture ve uç nokta yoklamasının kullandığından ayrı bir metrik dosyası kullanın.

- `PQTLSPolicyDrift` uyarısı, güncel ve teyit edilmiş bir uyuşmazlıkta `dimension="disk"` veya `dimension="runtime"` etiketiyle tetiklenir.
- `PQTLSPolicyDriftInconclusive` uyarısı, o boyut için kanıtı eksik olan güncel bir denetimi bildirir.
- `PQTLSCheckMissing` uyarısı, güncel anlık görüntü üretmeyi bırakan kayıtlı denetimleri kapsar.

[İsteğe bağlı Slack rotası](../monitoring/slack/README.md) yeni uyarı adlarını işler. Yükseltme yaparken hem Prometheus kurallarını hem de Slack parçalarını güncelleyin. Güncel ve eşleşen bir çalıştırma, o boyutun kayma koşulunu ortadan kaldırır. Düzelme bildirimlerinin yanında güncellik ve belirsizlik uyarılarını da kontrol edin.

Düzenleme, yeniden yükleme, geri alma ve düzelme sırasını tekrarlamak için wheel paketini uyumlu bir yorumlayıcıya kurun ve araç setinin kök dizininden `python nginx/test_drift.py --nginx /usr/sbin/nginx` komutunu çalıştırın. Test yalnızca geçici bir yerel NGINX örneğini değiştirir.
