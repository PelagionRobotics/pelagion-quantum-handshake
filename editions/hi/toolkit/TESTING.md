# TLS टूलकिट सत्यापन मार्गदर्शिका · 0.8.0

## तीन मापों को कैसे पढ़ें

| टूल | अवलोकन कहाँ से आता है | सकारात्मक परिणाम का अर्थ | यह उदाहरण क्या सिद्ध नहीं कर सकता |
|---|---|---|---|
| `pq_tls_server` | अस्थायी loopback server पर पूरे हुए GET या निश्चित लंबाई POST अनुरोधों में server-side group। | कम से कम एक अनुरोध पूरा हुआ, सभी देखे गए groups X25519MLKEM768 थे और fixture ने कोई handshake error दर्ज नहीं की। | क्या production CDN वही group उपयोग करता है। |
| `pqtls-check` | probe द्वारा आरंभ एक प्रमाणपत्र और hostname सत्यापित TLS 1.3 handshake। | उस network path पर endpoint ने probe के offer से X25519MLKEM768 चुना। | क्या एप्लिकेशन client वही offer करता है या HTTP request सफल होती है। |
| `pqtls-collector` | NGINX TLS terminator पर समर्पित access-log records। | हर `hybrid` increment एक HTTPS अनुरोध है जिसका दर्ज group collector की hybrid allowlist से मेल खाता है। | अद्वितीय clients/handshakes की संख्या या न देखे CDN leg का traffic। |

**उदाहरण:** Fixture और probe दोनों hybrid बता सकते हैं जबकि collector classical requests गिनता है। दोनों परीक्षणों ने hybrid-capable clients उपयोग किए। उसी terminator तक पहुँचने वाले अन्य clients X25519 पर बातचीत कर सकते हैं। मापों को परस्पर विरोधी मानने से पहले देखा गया network leg और client population जाँचें।

Fixture और probe X25519MLKEM768 लक्ष्य करते हैं। Collector SecP256r1MLKEM768 और SecP384r1MLKEM1024 सहित तीनों hybrid groups के hex ID भी पहचानता है। अनुपस्थित साक्ष्य Python tools में `inconclusive` और collector में log सामग्री के अनुसार अलग `missing`, `unknown` या invalid-record metrics के रूप में दिखाई देता है।

## पुनरुत्पादित किए जा सकने वाले मामले

| घटक और मामला | अपेक्षित साक्ष्य | परीक्षण का तरीका |
|---|---|---|
| Fixture, query सहित GET, खाली POST और 140,000-byte POST | हर मामले में दो नए connections से दो hybrid observations। बड़ा body कई reads में आता है। | Application HTTP client → वास्तविक loopback TLS helper। |
| Fixture, HTTP rejection | PUT और chunked upload को 501; नकारात्मक Content-Length को 400। इनमें completed-request साक्ष्य नहीं बनता। अगला वैध upload एक observation देता है। | Standard-library HTTPS client और helper। |
| Fixture, विफल या idle TLS | TLS-1.2-only client handshake error छोड़ता है। बिना HTTP request वाला सफल handshake group observation नहीं जोड़ता। idle fixture वाला pytest session एक inconclusive outcome export करता है। | वास्तविक TLS, अलग pytest invocation और metrics-file जाँच। |
| Fixture, मिश्रित groups और समानांतर clients | HTTP success के साथ classical group और विफल hybrid assertion संभव। समानांतर worker observations एक बार aggregate होती हैं। | मौजूदा urllib/HTTPX और pytest-xdist regressions। |
| Probe, classical server | Default mode classical JSON देता और 0 से exit करता है। Enforcement वही observation देकर 1 से exit करता है। सत्यापित सफल probes path वाले URL पर भी HTTP bytes नहीं भेजते। | स्थानीय TLS server के विरुद्ध CLI subprocess। |
| Probe, गलत hostname, अविश्वसनीय chain, केवल TLS-1.2 server | गलत नाम और अविश्वसनीय chain `certificate_verification` बताते हैं। TLS mismatch `tls_handshake` बताता है। Enforcement 2 से exit करता है। | स्थानीय प्रमाणपत्र, वास्तविक TLS handshakes और metrics-file जाँच। |
| Probe, connection refusal, अटका TLS, गुम CA file | क्रमशः `connection_error`, `timeout` या `local_tls_configuration`। Snapshot में एक inconclusive और शून्य positive measurement। | आरक्षित loopback port, मौन स्थानीय listener या अनुपस्थित CA file। |
| Probe, अमान्य arguments | अमान्य URL, URL credentials, invalid port, nonpositive/nonfinite timeout और invalid metric labels connection से पहले विफल होते हैं। पहले से मौजूद snapshot सुरक्षित रहती है। | connection sentinel वाला CLI parser। |
| Probe, DNS, IPv6 URL parsing और पुराना interpreter | Resolver failure `dns` बनता है। Bracketed IPv6 URL अपेक्षित host और port देता है। Group inspection न होने पर `unsupported_runtime`। | Deterministic परीक्षणों के लिए resolver/connection stubs। Python 3.12 वास्तविक runtime capability check भी करता है। इस run में IPv6 networking शामिल नहीं था। |
| Collector, source lifecycle | Default में नई entries पढ़ता है, `--from-start` से फ़ाइल दोहराता है, restart पर counters reset, startup के बाद बनी log पढ़ता और rotation में पुराने log की देर से लिखी entries निकालता है। | Release executable, वास्तविक अस्थायी फ़ाइलें और HTTP scrapes। |
| Collector, parsing और labels | Representative byte stream को हर सीमा पर बाँटने से वही totals। 512-byte record स्वीकार, 513-byte record invalid count एक बार बढ़ाता, अगली वैध line गिनी जाती है। Unknown values एक series में रहते हैं। | Malformed records और invalid UTF-8 सहित Rust unit tests। |
| Collector, live NGINX | हर NGINX log preset (unbuffered और buffered) 1 hybrid और 99 classical requests गिनता है। इनमें 98 classical requests वही TLS socket उपयोग करते हैं। NGINX चलते समय flush के बाद buffered count जाँचा जाता है। इस configuration में plain HTTP और केवल-handshake connection शून्य entries जोड़ते हैं। | NGINX, OpenSSL, standard-library HTTPS client और packaged executable का HTTP scrape। |
| Alert rules | ठीक 5% classical share firing condition से नीचे रहता है। केवल missing traffic evidence alert कर सकता है। Invalid-record alerts fire और recover होते हैं। पहले के checks quiet traffic, scrape failures, stale snapshots और regressions कवर करते हैं। | Synthetic time series के साथ दोनों Prometheus rule suites, `promtool` में। |

## Endpoint enforcement सत्यापित करें

दो वैकल्पिक NGINX profiles की अलग loopback integration suite है। RSA और ECDSA P-256 दोनों प्रमाणपत्रों में hybrid-only client तथा hybrid विज्ञापित करते हुए शुरुआत में classical key share भेजने वाले client ने X25519MLKEM768 पर बातचीत की। Preferred profile ने test listener पर TLS 1.3 classical-only और TLS 1.2 clients भी सेवा दी। Required profile ने HTTP handler तक कोई request पहुँचने से पहले दोनों अस्वीकार किए। संगतता और rollout विवरण के लिए [policy guide](nginx/README.md) देखें।

```sh
python3.15 nginx/test_policies.py --nginx /usr/sbin/nginx
```

## Disk और runtime drift सत्यापित करें

Installed wheel और group-aware Python वाले environment से `python nginx/test_drift.py --nginx /usr/sbin/nginx` चलाएँ। Test required endpoint से शुरू होता, included policy को hybrid preference में बदलता, reload करता, दोबारा reload से पहले strict file लौटाता और disk/runtime परिणामों के हर संयोजन की जाँच करता है। Preferred baseline, अपठनीय/अमान्य evidence, untrusted-certificate मामला और प्रति-dimension metrics export भी जाँचता है। [परिणाम समझें](nginx/DRIFT.md)

## Slack delivery स्थानीय रूप से सत्यापित करें

[Slack integration smoke test](monitoring/slack/README.md#verify-locally) Alertmanager का native Slack receiver और webhook के लिए loopback विकल्प उपयोग करता है। परीक्षण चार firing और चार resolved Slack notifications तथा पहले से मौजूद receiver को अलग delivery की अपेक्षा करता है। असंबद्ध control alert केवल मौजूदा receiver तक पहुँचता है।

## Suites चलाएँ

Release unzip करें और `pytest-pqtls` निर्देशिका में जाएँ। नीचे के आदेश POSIX shell और OpenSSL 3.5+ से जुड़े hybrid-capable Python 3.15+ को मानते हैं। Test dependencies install करने के लिए network access चाहिए हो सकता है। TLS verification tests loopback उपयोग करते हैं।

```sh
python3.15 -m venv .venv
. .venv/bin/activate
python -m pip install './dist/pytest_pqtls-0.8.0-py3-none-any.whl[test]'
python -m pytest -q -n 2 tests examples
```

पुराने application interpreter के लिए अलग Python 3.12 environment में वही wheel test extras सहित install करें। उसके pytest को `--pqtls-python=/absolute/path/to/the/3.15/python` से चलाएँ। Client Python 3.12 और उसका अपना TLS stack उपयोग करता है। उसके सकारात्मक hybrid मामलों को hybrid-capable TLS library चाहिए।

```sh
cargo test --manifest-path collector/Cargo.toml --locked --offline
python3 collector/tests/smoke.py bin/linux-x86_64/pqtls-collector --nginx /usr/sbin/nginx
promtool test rules monitoring/pqtls.rules.test.yml
promtool test rules collector/examples/pqtls-live.rules.test.yml
```

Smoke harness को loopback-capable host, OpenSSL CLI और hybrid group समर्थित NGINX HTTP SSL build चाहिए। फ़ाइल-following scenarios चलाने के लिए `--nginx` छोड़ें। अन्य Unix architecture के लिए `cargo build --manifest-path collector/Cargo.toml --release --locked --offline` से source बनाएँ और executable के रूप में `collector/target/release/pqtls-collector` उपयोग करें।

## सत्यापन का दायरा

Python परीक्षण-समूह पुनःप्रयास सीमाएँ, साक्ष्य का संरक्षण, stream और batch के परिणाम, लेन-देन के भीतर queue में प्रवेश, event की पहचान, restart के बाद बहाली और job की समय-सीमा भी जाँचता है। Collector के executable परीक्षण-समूह स्रोत के पुनःप्रयास की निर्धारित की जा सकने वाली सीमा जाँचता है। [Execution guide](execution/README.md) देखें।

Release runs में x86-64 Linux, Python 3.15.2 और अलग 3.15.2 helper वाला Python 3.12.16, OpenSSL 3.5.9, NGINX 1.26.3, Rust 1.85.1 और promtool 2.53.3 उपयोग हुए। Suites इन configurations पर व्यवहार सत्यापित करती हैं। Production throughput, logging overhead, HTTP/2 या HTTP/3 traffic और अन्य TLS terminators के लिए अलग माप चाहिए।
