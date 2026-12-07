# pqtls-collector 0.8.0

NGINX द्वारा HTTPS अनुरोधों के लिए लॉग किए गए key-exchange समूह देखने वाला स्वतंत्र Rust executable। यह अलग स्थानीय फ़ाइल को पढ़ता रहता है और HTTP पर Prometheus metrics उपलब्ध कराता है। Python fixture और deployment probe को अलग-अलग install किया जा सकता है।

## Linux host पर चलाएँ

निकाले गए toolkit root से, glibc 2.34+ और libgcc_s वाले x86-64 Linux पर `bin/linux-x86_64/pqtls-collector` चलाएँ। यदि unzip ने executable bit हटा दिया हो, तो `chmod +x bin/linux-x86_64/pqtls-collector` चलाएँ। अन्य Unix लक्ष्य पर Rust 1.70+ से crate स्थानीय रूप से बनाएँ।

1. `collector/examples/nginx-http.conf` और साथ वाली `log-modes/` directory को `/etc/nginx/pqtls/` (या अपनी config directory) में copy करें। NGINX `http` block में जोड़ें:

   ```nginx
   include /etc/nginx/pqtls/nginx-http.conf;
   ```

   हर मापे जाने वाले HTTPS server में सामान्य access logs के साथ **एक** mode include जोड़ें। डिफ़ॉल्ट सेटअप में यह है:

   ```nginx
   include /etc/nginx/pqtls/log-modes/unbuffered.conf;
   ```

   Buffering चुनने के लिए उस पंक्ति में `unbuffered.conf` को `buffered.conf` से बदलें। एक ही TLS log path पर लिखने वाले सभी servers के लिए समान mode रखें। मौजूदा installation अपने समर्पित TLS `access_log` directive में `buffer=4k flush=1s` जोड़कर भी buffering चालू कर सकती है। उस log के लिए एक ही directive रखें।

   | Mode | Collector हर रिकॉर्ड कब पढ़ सकता है |
   | --- | --- |
   | Unbuffered (डिफ़ॉल्ट) | NGINX द्वारा request record लिखने और collector द्वारा अगली बार फ़ाइल पढ़ने के तुरंत बाद। |
   | Buffered (वैकल्पिक) | NGINX द्वारा अपना 4 KiB buffer flush करने के बाद। कम traffic में अगली collector poll से पहले लगभग एक सेकंड जुड़ता है। अधिक traffic में buffer इससे पहले भर सकता है। अचानक worker बंद होने पर लंबित records खो सकते हैं। |

   वापस बदलने के लिए `unbuffered.conf` चुनें (या buffering के दोनों parameters हटा दें), फिर चरण 2 के अनुसार जाँच और reload करें। दोनों modes एक ही path, collector command और Prometheus counters उपयोग करते हैं।

   यदि server को अपने parent से access logs मिलते हैं, तो inherited directives को server में दोहराएँ या collector log को parent स्तर पर उनके साथ जोड़ें। location-स्तरीय access-log overrides भी जाँचें। NGINX writer और collector reader को एक ही फ़ाइल पर रखें। Container में log directory mount करें ताकि rotation पर reader नई फ़ाइल देख सके।

2. `nginx -t` चलाएँ और अपनी सामान्य deployment प्रक्रिया से NGINX reload करें। OpenSSL 3.0+ से जुड़ा NGINX 1.21.5+ negotiated-group variable समर्थित करता है। वास्तविक hybrid negotiation के लिए client और terminator दोनों में समर्थित group चाहिए। शामिल live test ने OpenSSL 3.5.9 पर NGINX 1.26.3 उपयोग किया।

3. उस user के रूप में collector शुरू करें जिसे log पढ़ने की अनुमति हो।

   ```sh
   ./bin/linux-x86_64/pqtls-collector --log /var/log/nginx/pqtls-live.log
   ```

4. HTTPS request भेजें और दूसरे terminal में परिणाम देखें।

   ```sh
   curl -fsS http://127.0.0.1:9469/metrics
   ```

   `pqtls_live_log_source_up 1` का अर्थ है कि पिछली poll पर फ़ाइल उपलब्ध थी। वैध sample का रूप `pqtls_live_requests_total{class="hybrid"} 1` है। Collector directory में `examples/prometheus.yml` से Prometheus जोड़ें। डिफ़ॉल्ट listener स्थानीय scrape स्वीकारता है। दूरस्थ scrape के लिए विश्वसनीय monitoring network पर `--listen PRIVATE_IP:9469` दें। Endpoint बिना authentication के साधारण HTTP देता है।

## क्या गिना जाता है

हर पूर्ण access-log entry एक request counter बढ़ाती है। Connection reuse और HTTP/2 multiplexing से एक handshake पर कई entries बन सकती हैं। विफल handshakes और ऐसा TLS traffic जो access-log entry नहीं बनाता, इस metric में शामिल नहीं है। समर्पित log को उन clients के TLS terminator तक सीमित रखें जिन्हें मापना है। यदि public TLS को CDN terminate करता है, तो origin-side collector origin leg देखता है।

| Metric या वर्ग | अर्थ |
| --- | --- |
| `hybrid` | नाम या निर्धारित TLS hex ID के आधार पर allowlist किए X25519MLKEM768, SecP256r1MLKEM768 या SecP384r1MLKEM1024। |
| `classical` | आम aliases और TLS hex IDs सहित allowlist किए X25519, X448, NIST P-256/P-384/P-521 या FFDHE groups। |
| `missing` | Log में खाली group या NGINX missing-value marker है। |
| `unknown` | Group field का मान इन सूचियों से बाहर है। इसमें mapping जुड़ने तक अन्य hybrid, experimental और standalone PQ groups आते हैं। |
| `pqtls_live_invalid_records_total` | अप्रत्याशित schema, अमान्य encoding या 512 bytes से लंबी पूरी lines। |
| `pqtls_live_log_source_up` | पिछली poll पर file-follow health। स्रोत न होने या पढ़ा न जा सकने पर शून्य। |

समर्पित format `pqtls1|$ssl_protocol|$ssl_curve` है। इसमें client address, URL, request body या user-supplied labels नहीं होते। NGINX negotiated group को नाम या hexadecimal में log कर सकता है। NGINX का plural `$ssl_curves` variable client द्वारा offer किए गए groups बताता है। [NGINX SSL variables](https://nginx.org/en/docs/http/ngx_http_ssl_module.html#var_ssl_curve) · [IANA TLS Supported Groups](https://www.iana.org/assignments/tls-parameters/tls-parameters.xhtml#tls-parameters-8)

## Alerts और संचालन सीमाएँ

[वैकल्पिक Slack integration](../monitoring/slack/README.md) live traffic और collector health alerts को Alertmanager के माध्यम से भेजता है।

नमूना policy पाँच मिनट तक classified requests में 5% से अधिक classical traffic पर alert देती है, बशर्ते पिछले rolling दस मिनट में कम-से-कम 100 classified requests हों। अलग rule group evidence में अंतराल देखता है। Thresholds को deployment के अनुसार तय करें। पढ़ने योग्य logs वाला पूरी तरह निष्क्रिय endpoint group-share alert नहीं देगा। निष्क्रिय अवधि में स्वतंत्र signal चाहिए तो toolkit का active deployment probe उपयोग करें।

Collector निष्क्रिय फ़ाइल को हर 100 ms में poll करता है और series का स्थिर समूह देता है। NGINX log जोड़ने पर हर logged request के लिए एक अतिरिक्त formatted record और संबंधित I/O लगता है। Throughput और proxy पर प्रभाव के लिए अपने workload पर benchmark करें।

Rename-and-create rotation के लिए NGINX को नई फ़ाइल फिर खोलने दें। Collector पुरानी फ़ाइल को पढ़कर खाली करता है और देर से लिखे जाने वाले records के लिए एक पुराने inode को तब तक देखता है जब तक पाँच idle seconds बीतें या अगली rotation न हो। यह rotation तरीका बेहतर है। Polls के बीच पूरा होने वाला truncate-and-regrow copytruncate bytes छोड़ सकता है। मौजूदा log होने पर डिफ़ॉल्ट startup position उसका अंत है। Counters memory में रहते हैं और process restart पर reset होते हैं। बंद रहने के समय लिखी entries छूट सकती हैं। जानबूझकर replay के लिए `--from-start` दें; यह मौजूदा फ़ाइल को byte zero से पढ़ता है। Replay metrics को live scrapes से अलग रखें।

## Build करें और जाँच दोहराएँ

`collector` directory में Rust build और unit tests को third-party crates की आवश्यकता नहीं है।

```sh
cargo test --locked --offline
cargo build --release --locked --offline
python3 tests/smoke.py target/release/pqtls-collector
python3 tests/smoke.py target/release/pqtls-collector --nginx /usr/sbin/nginx
promtool test rules examples/pqtls-live.rules.test.yml
```

NGINX test एक ही collector binary से भेजे गए दोनों log modes जाँचता है। हर mode में एक hybrid HTTPS request और 99 classical HTTPS requests आती हैं, जिनमें 98 एक keep-alive connection पर होती हैं। Test साधारण HTTP भी भेजता है और HTTP भेजे बिना TLS connection खोलता है। NGINX चलते समय पूरी गिनती की प्रतीक्षा होती है, इसलिए buffered preset समय-आधारित flush जाँचता है। इस test के लिए NGINX और OpenSSL CLI दोनों में X25519MLKEM768 समर्थित होना चाहिए।

यदि endpoint उपलब्ध है लेकिन सभी request counts शून्य हैं, तो file health gauge देखें, collector शुरू होने के बाद HTTPS request भेजें और पुष्टि करें कि संबंधित NGINX server या location समर्पित log लिखता है। जाँचे गए configuration में केवल handshake probe कोई request sample नहीं बनाता। Startup, replay और alert स्थितियों के लिए [validation guide](../TESTING.md) देखें।

### Log source के retry कॉन्फ़िगर करें

एक ही प्रयास के लिए `--max-retries 0`, या सीमित recovery अवधि के लिए `--max-retries 5 --retry-ms 100 --retry-max-ms 2000` दें। Retry count छोड़ने पर लगातार recovery की अनुमति रहती है। सफल poll लगातार विफलताओं की गिनती reset करती है। निष्क्रिय polling interval बदलने के लिए `--poll-ms` उपयोग करें। Retry सीमा पूरी होने पर metrics listener चालू रहता है और source health शून्य दिखाता है। Log source ठीक करने के बाद collector restart करें। अधूरे और malformed log records पर collector का मौजूदा bounded parser और counters लागू रहते हैं। [Retry और delivery विकल्प](../execution/README.md)
