# Bir NGINX HTTPS uç noktasında hibrit anahtar değişimini etkinleştirin

Bir hizmet sahibi, TLS'yi sonlandıran NGINX örneğini yapılandırarak yeni bağlantıların neyi müzakere edeceğini değiştirebilir. Uygulama herhangi bir dilde yazılmış olabilir. Dışa açık TLS bir CDN'de veya yönetilen bir yük dengeleyicide sonlanıyorsa, istemciye bakan bağlantıyı değiştirmek için o hizmeti yapılandırın. Kaynak sunucudaki (origin) bir NGINX profili yalnızca o kaynak sunucuya ulaşan bağlantılar için geçerlidir.

İsteğe bağlı bu iki profil, OpenSSL'nin TLS uygulamasını kullanır. Toplayıcı (collector), profillerden herhangi biriyle birlikte veya tek başına çalışabilir.

| Uç nokta politikası | Hibrit destekleyen TLS 1.3 istemcisi | Yalnızca klasik istemci |
| --- | --- | --- |
| [Hibriti tercih et](policies/prefer-hybrid.conf) | İstemci X25519MLKEM768 grubunu duyurduğunda, tam el sıkışmalarda (handshake) bu gruba öncelik verir. İstemci başlangıçta yalnızca klasik bir anahtar payı (key share) gönderdiyse, yeniden deneme el sıkışmaya bir gidiş dönüş ekleyebilir. | Uç noktanın protokol, sertifika ve şifreleme (cipher) politikasına bağlı olarak, izin verilen bir klasik grupla (X25519, P-256 veya P-384) bağlanabilir. |
| [Hibriti zorunlu tut](policies/require-hybrid.conf) | TLS 1.3 ve X25519MLKEM768 gerektirir. Profil, durum bilgisiz biletleri (ticket), oturum önbelleğini ve erken veriyi (early data) devre dışı bırakır. Test edilen dinleyici yine de bilet iletileri gönderdi. Bu dinleyiciye yapılan oturum sürdürme denemeleri, yeni tam el sıkışmalarla sonuçlandı. HTTP keep-alive, tek bir bağlantı üzerinde birden çok isteğe izin verir. | TLS el sıkışması HTTP'den önce başarısız olur. Bu, TLS 1.2 istemcileri ve yalnızca başka hibrit grupları destekleyen istemciler için de geçerlidir. |

**Herkese açık bir API için** hazırlık ortamında (staging) hibriti tercih eden politikayla başlayın. SDK'ları, sağlık denetimlerini ve ağ geçitlerini istemci uyumluluk testine dahil edin. Bu profil belirli bir geri düşme (fallback) grup listesi tanımlar; bu nedenle başka gruplara bağımlı istemcileri kontrol edin. **Yönetilen bir istemci filosuna sahip dahili bir API için**, o istemcileri doğruladıktan sonra hibriti zorunlu tutan politikayı kullanın. Önceden kurulmuş bağlantılar, kesintisiz bir yeniden yüklemenin (graceful reload) ardından da sürebilir.

## Profillerden birini uygulayın

1. OpenSSL 3.5+ ile bağlanmış ve X25519MLKEM768 grubunu destekleyen bir NGINX HTTP SSL derlemesi kullanın. `nginx -V` çıktısını kontrol edin. Ayrı kurulmuş bir openssl komutu farklı bir TLS kitaplığı kullanıyor olabilir. Paketle gelen test, gerçek NGINX ikili dosyasını sınar.
2. Seçtiğiniz dosyayı `nginx/policies/` dizininden, dağıtımınızın yönettiği bir dizine, örneğin `/etc/nginx/pqtls/policies/` dizinine kopyalayın. HTTPS `server` bloğuna tek bir include satırı ekleyin. Örneğin:

   ```nginx
   include /etc/nginx/pqtls/policies/prefer-hybrid.conf;
   ```

   Zorunlu kılmak için `require-hybrid.conf` dosyasını seçin. O yapılandırma düzeyinde çakışan TLS yönergelerini, her biri yalnızca bir kez geçecek biçimde birleştirin. Devralınan `ssl_conf_command` ayarlarını, çelişen grup politikaları açısından inceleyin. Hibriti zorunlu tutan profil için ayrılmış bir TLS dinleyicisi kullanın ya da varsayılan sunucusu da dahil olmak üzere o dinleyiciyi paylaşan her sanal ana makineyi (virtual host) yapılandırıp test edin. Uygulamaya, istenmeyen bir düz metin yolundan veya alternatif bir giriş (ingress) yolundan da erişilemediğini teyit edin.
3. `nginx -t` komutuyla doğrulayın, olağan dağıtım sürecinizle yeniden yükleyin, ardından yeni bağlantıları test edin. Geri almak için önceki yönergeleri geri yükleyin, ardından doğrulamayı ve yeniden yüklemeyi tekrarlayın. Araç seti, profilleri etkin olmayan durumda sunar.

## Dağıtılan politikayı doğrulayın

O istemci yolundan başarılı bir hibrit el sıkışmayı teyit etmek için `pqtls-check https://your-host --require-hybrid` komutunu uygun güven köküyle çalıştırın. Bu pozitif denetim her iki profilde de geçebilir. Katı zorunlu kılmayı doğrulamak için yalnızca klasik bir istemciyi de deneyin. Pozitif denetimdekiyle aynı ana makine adını (hostname), sertifika doğrulamasını ve ağ yolunu kullanın. Katı uç noktada TLS el sıkışmasının reddedildiğini teyit edin. DNS hatası, TCP bağlantısının reddedilmesi veya sertifika hatası farklı bir sonuçtur.

Toplayıcı, günlüğe yazılmış ve tamamlanmış isteklerin gruplarını raporlar. HTTP'den önce reddedilen el sıkışmalar, test edilen yapılandırmada erişim günlüğü kaydı üretmez. Reddedilen istemcilerin sayısına ihtiyaç duyduğunuzda sonlandırıcıda el sıkışma düzeyinde telemetri kullanın. Profillerin hiçbiri kuantum sonrası sertifika imzaları veya uygulama katmanı korumaları sağlamaz. Uç noktanın olağan sertifika zincirini, kimlik doğrulamasını ve yetkilendirmesini her zamanki dağıtımınızın bir parçası olarak sürdürün.

## Sonraki politika değişikliklerini saptayın

Gözden geçirilmiş bir referansı (baseline), çalışan bir uç noktanın gerçekteki davranışıyla karşılaştırmak için [disk ve çalışma zamanı kayma denetimini](DRIFT.md) kullanın.

## Yerel testleri tekrarlayın

Araç setinin kök dizininden, grupları tanıyan bir Python 3.15+, OpenSSL 3.5+ komut satırı aracı (CLI) ve uyumlu bir NGINX kullanın:

```sh
python3.15 nginx/test_policies.py --nginx /usr/sbin/nginx
```

Test, paketle gelen her yapılandırmayı doğrular, RSA ve ECDSA P-256 test sertifikalarıyla geri döngü (loopback) üzerinde yalıtılmış bir NGINX çalıştırır, ana makine adını ve sertifika güvenini doğrular, müzakere edilen grubu istemci tarafında denetler ve hangi isteklerin HTTP işleyicisine ulaştığını teyit eder. Yalnızca hibrit bir istemciyi, hibriti duyuran ama başlangıçta yalnızca klasik bir anahtar payı gönderen bir istemciyi, yalnızca klasik bir TLS 1.3 istemcisini ve bir TLS 1.2 istemcisini kapsar. Bu denetimler tam el sıkışmaları kapsar. Üretim ortamındaki performans, diğer TLS sonlandırıcılar ve QUIC ayrı ölçümler gerektirir.

[OpenSSL grup tercihleri](https://docs.openssl.org/3.5/man3/SSL_CTX_set1_curves/) · [NGINX HTTPS yapılandırması](https://nginx.org/en/docs/http/ngx_http_ssl_module.html) · [NGINX sanal sunucu seçimi](https://nginx.org/en/docs/http/server_names.html#virtual_server_selection)
