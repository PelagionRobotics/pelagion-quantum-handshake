# Çalışan bir hizmette hibrit TLS'yi doğrulama

**Platform mühendisleri ve hizmet sahipleri için uygulamaya dönük bir araştırma makalesi**  
4 Aralık 2026 · Standartlar ve gerçekleştirim rehberliği · Herhangi bir izleme araç setinden bağımsız

## Özet

Bir hizmet, modern bir istemciyle hibrit bir grup müzakere edebilir ve buna rağmen yalnızca klasik istemcileri de kabul edebilir. Bir operatörün bu politikaları; onaylanmış bir yapılandırma, doğrulanmış bir pozitif el sıkışma (handshake), yalnızca klasik bir kontrol testi ve istek düzeyindeki gözlemler yardımıyla nasıl ayırt edebileceğini anlatıyoruz. Birincil standartları ve gerçekleştirim (implementation) kılavuzlarını, NGINX 1.26.3 ve OpenSSL 3.5.9 üzerinde yapılan geri döngü (loopback) testleriyle karşılaştırdık. Her iki politika da pozitif denetimi geçti. Bu iki profilli matriste, TLS 1.3 üzerindeki yalnızca klasik kontrol testini sadece katı dinleyici reddetti. Ayrı bir deney, hibrit grubu düz bir grup listesinde ilk sıraya koymanın yine de klasik müzakereyle sonuçlanabildiğini gösterdi. Uygulamalı prosedürler için NGINX, OpenSSL ve bir kabuk gerekir.

### Standartlar neleri belirler

| Yetkili kaynak | Neyi belirler | Operatöre bırakılan karar |
|---|---|---|
| NIST FIPS 203 [1] | ML-KEM algoritması ve parametre kümeleri. | Desteklenen bir gerçekleştirimi ve geçerli güvence gereksinimlerini seçin. |
| IETF RFC 9846 ve RFC 10024 [2, 3] | TLS 1.3 ve birlikte çalışabilen üç ECDHE/ML-KEM adlandırılmış grubu. | Kabul edilebilir grupları, istemci uyumluluğunu ve politikanın nerede zorunlu kılınacağını belirleyin. |
| IANA TLS Supported Groups [4] | Hat üzerindeki tanımlayıcılar ve kayıt defterindeki öneri durumu. | Bilinmeyen veya eski değerleri kanıtlarda ayırt edilebilir tutun. |
| NIST IR 8547 ve CSWP 39 Update 1 [5, 6] | Geçiş ve kriptografik çeviklik rehberliği. | Bağımlılıkların envanterini çıkarın, sahiplerini atayın ve geri alınabilir değişiklikler planlayın. |

Doğrulanmış ve sıfırdan yapılmış bir el sıkışma, o TLS ayağında (TLS leg) hangi anahtar oluşturma grubunun müzakere edildiğini gösterir. Sertifika zinciri, imza algoritmaları ve hizmet kimliği ayrı kontroller olmayı sürdürür. Düzenlemeye tabi bir dağıtımda söz konusu modülü, sürümü ve çalışma kipini, geçerli doğrulamayla ve güvenlik politikasıyla karşılaştırarak doğrulayın. Müzakere edilen bir grup adı tek başına bu durumu ortaya koyamaz. [1, 3, 7, 8]

**Kapsam.** Uygulamalı örnek, bir HTTPS sonlandırıcıya yeni kurulan TCP/TLS bağlantılarını kapsar. QUIC, TLS araya girme (TLS interception), istemci sertifikaları, oturum sürdürme ve uygulama yetkilendirmesi, dağıtıldıkları yerde ayrı ayrı kendi kanıtlarını gerektirir. Yerel ölçümler, tek bir derleme bileşimindeki davranışı ortaya koyar. Üretim ortamı için bir iş hacmi tahmini sunmaz.

<!-- page -->

## 1. Her TLS ayağı için bir politika seçin

Dışarıdan veya içeriden erişilebilen her dinleyiciyi listeleyin. Her biri için DNS adını, portu, TLS sonlandırmanın sahibini, arka uç veya replika tanımlayıcılarını, istemci kitaplıklarını, CA paketini, sertifika sahibini ve geri alma için iletişim kurulacak kişiyi kaydedin. Tarayıcıdan CDN'ye ve CDN'den kaynak sunucuya (origin) uzanan ayakları ayrı ayrı çizin. Kaynak sunucudaki yeşil bir onay işareti, bir tarayıcının CDN ile ne müzakere ettiği konusunda pek az şey söyler. Sağlık yoklamalarını, eski SDK'ları, hizmet ağı (service mesh) sidecar'larını ve toplu iş istemcilerini uyumluluk envanterine ekleyin. Öncelikleri, verinin hassasiyetine ve gizliliğin ne kadar süre korunması gerektiğine göre belirleyin. [5, 6]

Uyumlu istemcilerin hedef grubu kullanması gerektiği ve belirlenmiş klasik istemcilerin yine de bağlanabileceği durumlarda **hibriti tercih edin**. Onaylanmış her yedek seçeneği kaydedin. Başka grupları kullanan istemcilerin reddedilmesi gerektiği ve hizmet sahibinin uyumluluk maliyetini kabul ettiği durumlarda **hibriti zorunlu tutun**. Herkese açık rotayı değiştirmeden önce, ayrıca hazırlanmış (staged) bir dinleyici ve bir kanarya (canary) kullanın. Bunlar dağıtım tercihleridir. TLS kullanan yeni uygulama protokolleri için TLS sürümüne ilişkin ayrı rehberlik RFC 9852'de yer alır. [2, 3, 9]

| TLS 1.3 grubu | Ondalık / onaltılık | IANA önerisi (Recommended) |
|---|---|---|
| SecP256r1MLKEM768 | 4587 / 0x11EB | N |
| X25519MLKEM768 | 4588 / 0x11EC | Y |
| SecP384r1MLKEM1024 | 4589 / 0x11ED | N |

Üçü de RFC 10024'te yer alır. IANA'daki N değeri, özelleşmiş bir kullanım alanına işaret edebilir. Tanınmayan bir değeri asla klasik olarak yeniden etiketlemeyin ve geçmişte kalan Kyber taslak gruplarını standartlaştırılmış gruplardan ayrı tutun. Bu makale somut hedef olarak X25519MLKEM768 grubunu kullanır. Standartlaştırılmış diğer hibrit gruplardan yalnızca birini destekleyen bir istemci, katı örneğin dışında kalır. [3, 4]

### Gerçek ikili dosyalarda ön denetim yapın

```sh
nginx -V 2>&1
openssl version -a
openssl list -tls-groups -tls1_3
```

Derleme sırasındaki ve çalışma zamanındaki kitaplık sürümlerini kaydedin. CLI ile sunucu farklı kitaplıklara bağlanmış olabilir. CLI aracının hedefi listelediğini denetleyin, yapılandırma testini dağıtılmış NGINX derlemesiyle çalıştırın ve sonucu bir bağlantıyla teyit edin. Bir sağlayıcı (provider) kısıtlaması veya sertifika seçimi, hangi bileşimlerin çalıştığını değiştirebilir. Mevcut sertifika zinciri, ana makine adı (hostname) ve istemci kimlik doğrulaması gereksinimlerini koruyun. [7, 10, 11, 12]

<!-- page -->

## 2. Bir kanarya yapılandırın ve kademeli olarak dağıtın

Aşağıdaki parçalar, çalışan bir sertifikası ve özel anahtarı olan mevcut bir HTTPS hizmetine eklenmek içindir. Teste ayrılmış bir dinleyici kullanın ya da dinleyicinin varsayılan sunucusunu ve adresi paylaşan tüm sanal ana makineleri (virtual host) birbiriyle uyumlu hale getirin. Bazı TLS yönergeleri, sunucu adına göre seçim yapılmadan önce etkili olur. Önce hizmet sahibinin NGINX'i nasıl başlattığını teyit edin; buna ikili dosya, yapılandırma yolu, önek (prefix) ve komut satırından yapılan tüm geçersiz kılmalar dahildir. [10, 13, 14]

**Tercihli profil.** Fiilen geçerli olan dinleyicinin TLS 1.3'ü etkinleştirdiğini doğrulayın, ardından hibrit grubu tek başına, kendine ait ilk tercih demetine (tuple) yerleştirin. Dinleyicinin onaylanmış protokol alt sınırını ve mevcut sertifika ayarlarını koruyun. Bu örnek, üç klasik yedek gruba izin verir.

```nginx
ssl_ecdh_curve X25519MLKEM768/X25519:prime256v1:secp384r1;
```

OpenSSL 3.5'te eğik çizgi, tercih düzeylerini birbirinden ayırır. İki nokta işaretleri ise aynı düzeyin üyelerini ayırır. Hibriti duyuran ama başlangıçta klasik bir anahtar payı (key share) gönderen bir istemci, tercih edilen hibrit için bir HelloRetryRequest alabilir. Bu, o el sıkışmada fazladan bir gidiş dönüşe mal olur. Sonraki sayfadaki kontrol testi bu ayrımı sınar. [2, 10, 11]

**Katı profil.** Sıfırdan bir X25519MLKEM768 değişimini şart koşan, bu amaca ayrılmış ve yönetilen bir dinleyici için uygulamalı bir yapılandırma örneği şöyledir:

```nginx
ssl_protocols TLSv1.3;
ssl_ecdh_curve X25519MLKEM768;
ssl_session_tickets off;
ssl_session_cache off;
ssl_early_data off;
```

Davranışı, kesintisiz bir yeniden yüklemenin (graceful reload) ardından teyit edin. Mevcut bağlantılar eski işçi süreçlerinde (worker) tamamlanabilir. Sıfırdan el sıkışma gerekliliği söz konusuysa, kaydedilmiş eski veya yeni bir oturumun gerçekten sürdürülüp sürdürülemediğini test edin. Katı testimizde sunucu TLS 1.3 bilet iletileri gönderdi, ancak yeniden kullanım girişimi yeni bir el sıkışmaya dönüştü. OpenSSL, durum bilgili ve durum bilgisiz biletleri birbirinden ayırır. [10, 15, 16]

**Dağıtın.** Onaylanmış önceki yapılandırmayı ve revizyonunu saklayın. `nginx -t` komutunu dağıtılmış ikili dosya, önek ve yapılandırma yoluyla çalıştırın. Başarılı olursa hizmetin olağan mekanizmasıyla yeniden yükleyin, hata günlüğünü inceleyin ve yeni bağlantıları her kanarya replikasında test edin. Geri alma için önceki revizyona dönün, geçerliliğini denetleyin, yeniden yükleyin ve ölçümleri tekrarlayın. Katı bir politikada yapılacak her gevşetmeyi politikanın sahibiyle eşgüdüm içinde yürütün. [13, 14, 15]

<!-- page -->

## 3. Bir istemcinin gerçekte ne müzakere ettiğini kanıtlayın

Bash'te örnek değerlerin yerine sertifikadaki ana makine adını, işlettiğiniz bir uç noktanın IP adresini ve portunu ve güvenilen bir CA dosyasını yazın. Belirli bir replikayı hedef olarak sabitlerken ana makine adını aynı tutun. SNI, sanal ana makineyi seçer. Ana makine adı doğrulaması, sertifika kimliğini denetler. Hata durumunda geri dönmeyi açıkça isteyen seçenek, doğrulama hatalarının testi sonlandırmasını sağlar. [7, 17]

```bash
tls_host=api.example.test
tls_peer=192.0.2.10:443
tls_ca=/path/to/trusted-ca.pem
offer() {
  openssl s_client -connect "$tls_peer" -servername "$tls_host" \
    -verify_hostname "$tls_host" -verify_return_error \
    -verifyCAfile "$tls_ca" -brief -no_ign_eof "$@" </dev/null
}

offer -tls1_3 -groups X25519MLKEM768
offer -tls1_3 -groups '*X25519:X25519MLKEM768'
offer -tls1_3 -groups X25519:P-256:P-384
offer -tls1_2 -groups X25519:P-256:P-384
```

Her satır için yeni bir süreç kullanın ve her çağrının stdout çıktısını, stderr çıktısını ve çıkış kodunu ayrı ayrı saklayın. Tarihi, hedefi, SNI değerini, teklifi, sertifika doğrulamasını, protokolü, grubu ve varsa TLS uyarısını (alert) kaydedin. Grup, şifre paketinden (cipher suite) ayrı olarak bildirilir. OpenSSL 3.5.9'da hibrit çalıştırma “Negotiated TLS1.3 group”, klasik çalıştırma ise “Peer Temp Key” ifadesini gösterdi. Bir zaman aşımı, DNS hatası, genel bir bağlantı kopması veya sertifika hatası, zorunlu kılmanın yeterli kanıtı değildir. Erken gelen bir TLS uyarısı kendi göndericisinin kimliğini doğrulayamaz; bu uyarıyı aynı yol üzerindeki doğrulanmış pozitif kontrol testiyle birlikte değerlendirin. [2, 7, 11, 17]

| Sıfırdan yapılan istemci teklifi | Tercihli kanarya, TLS 1.2'ye izin verilir | Katı kanarya |
|---|---|---|
| TLS 1.3, yalnızca hibrit | Doğrulanmış hibrit | Doğrulanmış hibrit |
| TLS 1.3, ikisi de; önce X25519 payını gönderir | Doğrulanmış hibrit | Doğrulanmış hibrit |
| TLS 1.3, yalnızca klasik | Doğrulanmış X25519 | El sıkışma hatası, uyarı 40 |
| TLS 1.2, yalnızca klasik | Doğrulanmış X25519 | Protokol sürümü, uyarı 70 |

Bunlar, test derlemelerinde ölçülen sonuçlardır. Yalnızca iki nokta işaretiyle ayrılmış bir sunucu listesiyle, ikinci satır ayrı bir kontrol testinde X25519 müzakere etti. SNI sabit tutulduğunda, doğrulama için verilen yanlış ana makine adı kimlik denetiminden geçemedi. İki tarafın da kullanabileceği hiçbir ECDHE grubu bulunmayan bir TLS 1.2 dinleyicisi de TLS 1.2 teklifini uyarı 40 ile reddetti. Bir sürümün devre dışı olduğunu ilan etmeden önce fiilen geçerli protokol ayarını denetleyin. Testleri farklı IP aileleri, istemci yığınları ve replikalar üzerinde tekrarlayın.

<!-- page -->

## 4. Trafiği, kaymayı ve düzelmeyi gözlemleyin

**İstekler.** `http` kapsamına küçük bir günlük biçimi ekleyin ve TLS dinleyicisinde bu biçime başvurun. Yeni bir `access_log` yönergesi tanımlamak devralınan bir günlüğü geçersiz kılıyorsa, hizmetin olağan erişim günlüğünü açıkça koruyun. Günlük kaydı için kullanılan nihai konumu (location) test edin. Bir kayıt, gözlemlenen ayakta tamamlanmış ve günlüğe yazılmış bir isteği temsil eder. Keep-alive, el sıkışma başına birçok kayıt üretebilir. Reddedilen bir el sıkışma ise hiç kayıt üretmeyebilir. [10, 18]

```nginx
# http context
log_format tls_groups '$ssl_protocol|$ssl_curve|$ssl_session_reused';
# TLS server or applicable location, alongside existing access logs
access_log /var/log/nginx/tls-groups.log tls_groups;
```

Seçilen grubu gösteren `$ssl_curve` alanını kullanın. `$ssl_curves` alanı ise istemcinin tekliflerini tanımlar. Günlüğü, bilinen bir istemciden gelen tamamlanmış bir istekle denetleyin. Adların yanı sıra onaltılık tanımlayıcıları da kabul edin; test edilen NGINX, hibrit için `0x11ec` değerini yazdı. Sürdürülen oturumlardaki istekleri `$ssl_session_reused` değişkenini kullanarak ayrı gruplandırın; bu istekler için bildirilen grup, daha önceki bir el sıkışmaya ait olabilir. Eksik alanları, bilinmeyen tanımlayıcıları, söz dizimi hatalarını, klasik olanları ve tanınan hibrit olanları birbirinden ayırın. Günlüğün güncelliğini ve sayaç değişikliklerini, sürecin çalışma süresinden bağımsız olarak izleyin. İsteğe bağlı `buffer=4k flush=1s` ayarı, yazma işlemlerini birleştirir ve bunların görünür olmasını geciktirir. Döndürmeyi ve saklama süresini, ölçülen istek hacimlerine göre boyutlandırın. [4, 10, 18]

**Kayma.** Her dinleyici ve replika için beklenen politikayı kaydedin. Aynı ikili dosyayı, öneki, yapılandırma yolunu ve başlatma bayraklarını kullanın. Bu ikili dosyanın başarılı `nginx -T` çıktısını, aynı önekten alınan onaylanmış yapılandırmayla karşılaştırın; birebir özet (digest), yorumlar ve dosya adları değiştiğinde de değişir. Ham dökümleri gizli tutun. Özeti yalnızca komut başarılı olduktan sonra hesaplayın. Canlı davranışı matrisle ayrıca test edin. Değişmiş bir disk parmak izi ile eşleşen el sıkışmaların bir arada görülmesi, yeniden yüklenmeyi bekleyen bir düzenlemeyi yansıtıyor olabilir. Eşleşen disk ile katı bir dinleyicide doğrulanmış klasik bir başarının bir arada görülmesi ise harekete geçmeyi gerektiren bir kaymadır. Replika seçimini, yeniden yükleme hatalarını ve eski işçi süreçlerini denetleyin. Başka bir replikadan gelen bir zaman damgası ve başarılı bir test, eksik kanıtın yerini tutamaz. [13, 15]

**İşletin.** Hizmet düzeyi hedefinin isteklerle mi yoksa el sıkışmalarla mı ilgili olduğuna karar verin. Klasik isteklerin oranına ilişkin bir uyarıda payda olarak sınıflandırılmış istekleri kullanın ve kanıt kapsamasını ayrıca izleyin. İşletim ortamı için en düşük trafiği, bekletme süresini ve güncelliği belirleyin. Teyit edilen ilk politika ihlalini saklayın. Geçici taşıma hatalarında sınırlı bir gecikmeyle yeniden deneyin, deneme geçmişini saklayın ve “belirsiz” (inconclusive) sonucunu görünür kılın. Bir uyarının düzelmesi, güncel ve atfedilebilir kanıt gerektirmelidir. [19]

**Üst aşamaya alma (promotion) kaydı.** Onaylanmış revizyonu, ikili dosyaları, güven ayarlarını, eş (peer) başına matrisi, istek sayılarını ve kapsamayı kaydedin. Geri almayı, uzun ömürlü bağlantıları, oturumun yeniden kullanımını, istemci uyumluluğunu ve gecikme süresini temsil edici bir yük altında sınayın. Oturum testi için korumalı bir geçici dosya üzerinde `s_client -sess_out` ve `-sess_in` seçeneklerini kullanın ve bildirilen New/Reused sonucunu denetleyin. Oturumun sürdürülebildiği bir pozitif kontrol testi de ekleyin. Kaydedilmiş oturum malzemesini hassas veri olarak ele alın. [16, 17]

<!-- page -->

## 5. Elle tutulan, denetlenebilir bir kayıt oluşturun

**Gözden geçirilmiş bir disk yapılandırmasını karşılaştırın.** Bash'te, hizmetle aynı ikili dosyayı, öneki, yapılandırmayı ve izinleri kullanın. Bunu, iyi durumda olduğu bilinen bir kanaryada bir kez çalıştırın. Kanaryanın yapılandırmasını ve el sıkışma sonuçlarını gözden geçirdikten sonra, yazdırılan özeti onaylanmış revizyonla birlikte saklayın. Sonraki denetimler için onaylanmış değeri ayrı bir yerde tutun ve komutu tekrarlayın. Yalnızca stdout çıktısının özetini alın. NGINX tanılama iletileri stderr akışına gider. Bash'in `pipefail` seçeneği, başarısız olan bir yapılandırma dökümünün hatasını iletir. [13]

```bash
set -o pipefail
nginx_bin=/usr/sbin/nginx
nginx_prefix=/etc/nginx/
nginx_conf=/etc/nginx/nginx.conf
disk_digest() {
  "$nginx_bin" -p "$nginx_prefix" -c "$nginx_conf" -T |
    sha256sum | cut -d ' ' -f 1
}
if digest=$(disk_digest); then
  printf '%s\n' "$digest"
else
  printf '%s\n' 'Disk check inconclusive' >&2
fi
```

Eşleşen bir özet, aynı yollardaki yapılandırma metnini kapsar. Başvurulan sertifikaların içeriği, sürecin yüklemiş olduğu sürüm ve dış sonlandırıcının kimliği başka denetimler gerektirir. İsteğe bağlı NGINX 1.31.5+ Control API özelliğinin zaten etkinleştirilmiş olduğu derlemelerde, yetkili bir yerel operatör ana sürecin (master) bellekteki yapılandırmasını `GET /1/control/config` isteğini kullanarak karşılaştırabilir. Bu arayüzün soketindeki izinlere ve hassas yanıta dikkat edin. Daha önce sözü edilen test derlemesinde bu özellik yoktu. [13, 20]

**Sınırlı bir istek örneklemini sayın.** Önceki sayfadaki üç sütunlu biçim için kapalı bir aralık alın; örneğin tek bir dinleyiciye ait, döndürülmüş ve arabelleği boşaltılmış bir günlük bölümü. Bu komut; protokolü, müzakere edilen grubu ve yeniden kullanım durumunu, eksiksiz bir grup izin listesi varsaymadan gruplandırır.

```sh
LC_ALL=C sort /path/to/closed-tls-groups.log | uniq -c
```

Eksik değer içeren satırları, geçersiz kayıtları ve tanınmayan adları açıkça kaydedin. Grup tanımlayıcılarını IANA'ya göre normalleştirin, ardından klasik isteklerin, tanınan klasik ve tanınan hibrit isteklerin toplamına bölümünü hesaplayın. Bu oranın yanında sınıflandırılmış sayıyı ve toplamı da kaydedin. Payda sıfırsa trafiğin yetersiz olduğunu bildirin. Doğrulanmış yapay bir HTTP isteği, günlük yolunun yeni gözlemleri hâlâ kaydedip kaydetmediğini bağımsız olarak denetleyebilir. [4, 10, 18]

**Her test yolu için tek bir satır tutun.** Revizyonu, ikili dosya ve sağlayıcı sürümlerini, zamanı, replikayı/IP adresini, SNI değerini, teklifi, zincir/ana makine adı sonucunu, seçilen sürümü ve grubu ya da başarısızlık nedenini kaydedin. Değişikliklerde önceki ve sonraki sonuçları, operatörün kararını ve geri alma revizyonunu ekleyin. Bu kayıt, sizden sonraki mühendisin politika değişikliklerini istemcideki veya rotadaki bir değişiklikten ayırt etmesini sağlar.

<!-- page -->

## Kaynaklar ve yöntem

Kaynaklar 4 Aralık 2026'da denetlendi. Operatörlere yönelik öneriler; standartları, üreticilere özgü işleyişi ve belirtilen geri döngü kontrol testlerini bir araya getirir. RFC gereksinimlerinin, gerçekleştirim davranışının ve yerel politika tercihlerinin kapsamları farklıdır. Bu belge, birincil kaynaklara ve çekişmeli iç incelemeye (adversarial review) dayanan teknik bir saha kılavuzudur.

1. [NIST FIPS 203](https://csrc.nist.gov/pubs/fips/203/final). ML-KEM standardı, Ağustos 2024. Yayın sayfası, geçerli düzeltmelere (errata) bağlantı verir.
2. [IETF RFC 9846](https://www.rfc-editor.org/rfc/rfc9846.html). TLS 1.3, Temmuz 2026, Standards Track. 4.1–4.4 numaralı bölümler müzakereyi ve kimlik doğrulamayı ele alır. RFC 8446'nın yerini alır.
3. [IETF RFC 10024](https://www.rfc-editor.org/rfc/rfc10024.html). Hibrit anahtar anlaşması mekanizmaları, Ağustos 2026, Standards Track. 4–7 numaralı bölümler grupları, bağlamı, güvenliği ve atamaları ele alır.
4. [IANA TLS Supported Groups](https://www.iana.org/assignments/tls-parameters/tls-parameters.xhtml#tls-parameters-8). 4587–4589 numaralı kayıt defteri girdileri ve geçmişe ait taslak girdileri.
5. [NIST IR 8547, final](https://csrc.nist.gov/pubs/ir/8547/final). Transition to Post-Quantum Cryptography Standards, Ekim 2026.
6. [NIST CSWP 39 Update 1](https://csrc.nist.gov/pubs/cswp/39/upd1/considerations-for-achieving-crypto-agility/final). Considerations for Achieving Crypto Agility, Haziran 2026.
7. [IETF RFC 9525](https://www.rfc-editor.org/rfc/rfc9525.html). Service Identity in TLS, Kasım 2023, Standards Track. 4–6 numaralı bölümler.
8. [NIST CMVP](https://csrc.nist.gov/projects/cryptographic-module-validation-program/validated-modules). Doğrulanmış modüller ve yayımlanmış güvenlik politikaları.
9. [IETF RFC 9852](https://www.rfc-editor.org/rfc/rfc9852.html). New Protocols Using TLS Must Require TLS 1.3, Temmuz 2026, BCP 195.
10. [NGINX HTTP SSL modülü](https://nginx.org/en/docs/http/ngx_http_ssl_module.html). Grup seçimi, müzakere edilen ve teklif edilen gruplara ilişkin değişkenler, protokol, bilet ve oturum yönergeleri.
11. [OpenSSL 3.5 grup yapılandırması](https://docs.openssl.org/3.5/man3/SSL_CTX_set1_curves/). Grup demetleri, tercihler ve başlangıç anahtar payları.
12. [OpenSSL 3.5 list](https://docs.openssl.org/3.5/man1/openssl-list/). Desteklenen grupların listelenmesi.
13. [NGINX komut satırı parametreleri](https://nginx.org/en/docs/switches.html). Yapılandırma, önek, test ve döküm bayrakları.
14. [NGINX sanal sunucu seçimi](https://nginx.org/en/docs/http/server_names.html#virtual_server_selection). Adres, varsayılan sunucu ve SNI seçim aşamaları.
15. [NGINX'i yönetme](https://nginx.org/en/docs/control.html). Yeniden yüklemede doğrulama, işçi süreçleri arasında devir ve başarısız değişiklikler.
16. [OpenSSL 3.5 SSL seçenekleri](https://docs.openssl.org/3.5/man3/SSL_CTX_set_options/). TLS 1.3 oturum biletleri ve SSL_OP_NO_TICKET.
17. [OpenSSL 3.5 s_client](https://docs.openssl.org/3.5/man1/openssl-s_client/). Eş doğrulaması, SNI, gruplar, oturum girdisi/çıktısı ve sonucun incelenmesi.
18. [NGINX HTTP günlük modülü](https://nginx.org/en/docs/http/ngx_http_log_module.html). İsteklerin günlüğe kaydedilmesi, konum seçimi, arabelleğe alma ve boşaltma davranışı.
19. [Prometheus sorgu işlevleri](https://prometheus.io/docs/prometheus/latest/querying/functions/). Sayaç artışları, eksik örnekler ve aralık pencereleri. Bu makaledeki uyarı eşikleri operatörün tercihidir.
20. [NGINX Control API](https://blog.nginx.org/blog/nginx-control-api-view-in-memory-configuration-and-reload-via-http-requests). Bellekteki yapılandırma ve yeniden yükleme için isteğe bağlı arayüz; 1.31.5 sürümünde eklendi.
