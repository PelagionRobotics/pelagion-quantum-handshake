# Configuration और runtime policy drift पहचानें

यदि यह जानना हो कि deployed NGINX listener अभी भी स्वीकृत TLS policy पर चल रहा है या नहीं, तो `pqtls-drift` उपयोग करें। Hybrid negotiation दोनों—preferred और required—profiles में सफल हो सकता है। यह जाँच NGINX फ़ाइलों की स्वीकृत fingerprint से तुलना करती है और fresh TLS connections, जिसमें केवल-classical offer भी है, से चल रहे endpoint को परखती है। यह HTTP request नहीं भेजती और NGINX reload या policy सुधारती नहीं है।

## Baseline एक बार स्वीकृत करें

Checker पर toolkit wheel install करें और runtime tests के लिए hybrid-capable OpenSSL 3.5+ से जुड़ा Python 3.15+ उपयोग करें। Checker को वही NGINX executable, main config, prefix, permissions और filesystem view चाहिए जो deployment validate करने में उपयोग होता है। Custom prefix होने पर `--prefix` दें। अपने नियंत्रण वाले listener का HTTPS origin चुनें।

```sh
pqtls-drift baseline --config /etc/nginx/nginx.conf \
  --policy require-hybrid --origin https://api.example.com \
  > api-baseline.candidate.json
```

Candidate को समीक्षित, ज्ञात-सही deployment या उन्हीं paths पर mount किए equivalent build से बनाएँ। अपेक्षित policy, endpoint और digest की समीक्षा करें। उस ज्ञात-सही listener पर जाँच चलाएँ, फिर स्वीकृत JSON को version control या read-only deployment artifact में रखें। स्वीकृत file बदलना अलग operator कार्रवाई है। Scheduled checks केवल स्वीकृत file पढ़ती हैं। जानबूझकर बदलाव के लिए नया candidate स्वीकारने से पहले उसकी समीक्षा करें।

JSON में origin, अपेक्षित profile, schema version और सफल `nginx -T` output का पूरा SHA-256 होता है। इसमें configuration dump शामिल नहीं होता। Fingerprint में मुख्य और शामिल configuration का पाठ, फ़ाइलनाम और उनका क्रम आता है। Comments या असंबंधित NGINX निर्देशों में बदलाव भी disk drift दिखाता है। संदर्भित certificate/key की सामग्री, बाहरी environment और process शुरू करने के वैकल्पिक flags इस fingerprint में शामिल नहीं हैं। Config न मिले या अमान्य हो तो disk परिणाम अनिर्णीत होगा। [NGINX command-line reference](https://nginx.org/en/docs/switches.html)

## Deploy के बाद और नियमित रूप से चलाएँ

```sh
pqtls-drift check --baseline /etc/pqtls/api-baseline.json \
  --config /etc/nginx/nginx.conf \
  --metrics-file /var/lib/node_exporter/textfile_collector/api-drift.prom \
  --service api --environment production
```

Private trust roots के लिए `--ca-file /path/to/private-ca.pem` दें। विशिष्ट replica जाँचने के लिए `--connect-ip 192.0.2.10` जोड़ें। Client अब भी SNI और certificate verification के लिए स्वीकृत origin का hostname उपयोग करता है। हर run अपने offers के लिए एक destination IP चुनता है। Load balancer फिर भी अलग TCP connections को अलग backends पर भेज सकता है। हर replica की पुष्टि के लिए संबंधित backend को सीधे target करें और metric identity तथा file अलग रखें। Path को जाँचे जा रहे listener पर TLS terminate होना चाहिए।

| Disk | Runtime | अर्थ |
| --- | --- | --- |
| match | match | Disk fingerprint मेल खाती है और sample किए handshakes अपेक्षा के अनुसार हैं। |
| drift | match | Files बदली हैं। Reload लंबित edit, असंबंधित edit या probes के बाहर का व्यवहार कारण हो सकता है। |
| drift | drift | Files बदली हैं और sampled handshake ने घोषित policy का खंडन किया। |
| match | drift | Files baseline से मेल खाती हैं, पर संपर्क किए endpoint का व्यवहार अलग है। Loaded workers, rollout स्थिति और वास्तविक TLS termination बिंदु जाँचें। |
| inconclusive | any | Disk जाँच config पढ़ या सत्यापित नहीं कर सकी। Baseline पढ़ने योग्य हो तो runtime evidence अब भी उपलब्ध है। |
| any | inconclusive | Probe के पास भरोसेमंद परिणाम नहीं, जैसे connection, trust या runtime क्षमता की विफलता। |

JSON में कुल परिणाम, disk और runtime के स्वतंत्र परिणाम तथा उपलब्ध हर offer का evidence होता है। Exit 0 का अर्थ दोनों जाँचें मेल खाती हैं, 1 का अर्थ कम-से-कम एक अंतर की पुष्टि हुई और 2 का अर्थ अपर्याप्त evidence या अमान्य invocation है। एक dimension में पुष्टि किया गया अंतर, दूसरे dimension के अनिर्णीत परिणाम से अधिक महत्व रखता है।

### Runtime test क्या सिद्ध करता है

दोनों profiles को सत्यापित TLS 1.3 client मिलता है जो hybrid advertise करता है, पर पहले classical key share भेजता है। अपेक्षित selection X25519MLKEM768 है। दोनों को X25519, P-256 और P-384 देने वाला केवल-classical TLS 1.3 client भी मिलता है। Preferred endpoint को उस client को सेवा देनी चाहिए। Required endpoint को उसे अस्वीकार करना चाहिए। Required profile पर TLS 1.2 प्रयास भी होता है। उस endpoint पर सत्यापित classical या TLS 1.2 सफलता policy mismatch का प्रत्यक्ष evidence है।

अपेक्षित rejection के लिए checker संपर्क किए path से खास TLS handshake-failure या protocol-version alerts स्वीकारता है। Pass के लिए सत्यापित positive control भी आवश्यक है। Timeout, DNS विफलता, बंद connection या विफल certificate validation अपर्याप्त evidence हैं। केवल TLS rejection से अस्वीकार करने वाले peer की पहचान या ठीक-ठीक directive पता नहीं चलती। परिणाम इन offers वाले नए full handshakes पर लागू हैं। वे सभी group combinations, session resumption या application-layer व्यवहार की पूरी जाँच नहीं हैं।

## Alert और recovery

मौजूदा runner में, उदाहरण के लिए हर 10 मिनट, जाँच schedule करें और Prometheus में `monitoring/pqtls.rules.yml` load करें। Missing-run alert चाहिए तो मौजूदा inventory में अपेक्षित service/environment के लिए `check: policy_drift` register करें। शामिल snapshot freshness window 30 मिनट है। Fixture और endpoint probe से अलग metrics file रखें।

- `PQTLSPolicyDrift` ताज़ा पुष्टि किए गए mismatch पर fire करता है; `dimension="disk"` या `dimension="runtime"` होगा।
- `PQTLSPolicyDriftInconclusive` उस dimension की ताज़ा जाँच में evidence न होने की सूचना देता है।
- `PQTLSCheckMissing` उन registered checks को कवर करता है जो नए snapshots देना बंद कर देती हैं।

[वैकल्पिक Slack route](../monitoring/slack/README.md) नए alert names संभालता है। Upgrade के समय Prometheus rules और Slack fragments दोनों update करें। नया matching run उस dimension का drift condition साफ़ करता है। Recovery notifications के साथ freshness और inconclusive alerts भी देखें।

Edit, reload, revert और recovery क्रम दोहराने के लिए wheel को संगत interpreter में install करें और toolkit root से `python nginx/test_drift.py --nginx /usr/sbin/nginx` चलाएँ। Test केवल अस्थायी स्थानीय NGINX instance बदलता है।
