# pytest-pqtls 0.7.0 की प्रतिकूल समीक्षा

**4 दिसंबर 2026 · उत्पाद और रिलीज़ निर्णय की समीक्षा**

नियंत्रित परीक्षणों में टूलकिट अपनी प्राथमिकता और अनिवार्य NGINX प्रोफ़ाइलों में अंतर कर सकता है और वास्तविक अनुरोधों पर हाइब्रिड कुंजी आदान-प्रदान देख सकता है। यह पर्यवेक्षित staging pilot के लिए उपयुक्त है। **इसके runner exit code या fixture metrics को अकेले उत्पादन रिलीज़ गेट के रूप में उपयोग करना स्थगित रखें।** मापन का कुछ भाग विफल होने के बाद भी दोनों सफल संकेत दे सकते हैं। नीचे दिए पाँच निष्कर्षों का बताई गई स्थितियों में उच्च प्रभाव है। उच्च प्राथमिकता वाले सुधार साक्ष्य प्रबंधन और प्रक्रिया पर्यवेक्षण से जुड़े हैं। किसी क्रिप्टोग्राफ़िक primitive में बदलाव प्रस्तावित नहीं है।

इस डिलीवरी का पैकेज ठीक वही समीक्षित रिलीज़ है। इसका SHA-256 `e5e94b0c99525e84e529fa2f74a2171d972de517ec0f1e0adfb4f8f0de1db1f0` है। `jobs.py:85` जैसे संदर्भ इस archive में `src/pytest_pqtls/` को इंगित करते हैं, जब तक अलग निर्देशिका न दी गई हो। सभी उपाय प्रस्तावित बदलाव हैं।

## समीक्षा कैसे की गई

चार नए GPT-6.2 Sol एजेंटों को, प्रत्येक को extra-high reasoning के साथ, अलग कार्य दिए गए। एक तकनीकी समीक्षक ने TLS, fixtures, collector और साक्ष्य देखे। दूसरे ने retries, queue और runner lifecycle, Prometheus, CI और packaging देखी। दो शोध समीक्षकों ने स्वतंत्र रूप से उत्पाद की तुलना आधिकारिक मानकों और कार्यान्वयन मार्गदर्शन से की। एक ने IETF, IANA और NIST पर ध्यान दिया, दूसरे ने NGINX, OpenSSL और ऑपरेटर कार्यविधियों पर। प्रमुख समीक्षक ने रिलीज़ पथ, स्रोत दस्तावेज़, archive digest और चुने गए अवलोकन जाँचे, shipped suites फिर चलाए और मैनुअल हैंडशेक मैट्रिक्स दोहराया। यह दोहराए जा सकने वाले स्थानीय अवलोकनों पर आधारित आंतरिक सॉफ़्टवेयर समीक्षा है।

**प्राथमिकता परंपरा।** उच्च का अर्थ है गलत सफलता, असुरक्षित फ़ाइल प्रतिस्थापन या ऐसा अनियंत्रित process जिसका महत्वपूर्ण संचालन परिणाम हो। मध्यम का अर्थ है साक्ष्य हानि, भ्रामक निदान या सीमित परिस्थिति में संचालन विफलता। निम्न का अर्थ है सीमित input validation या status-reporting दोष। ये प्राथमिकताएँ परिनियोजन प्रभाव बताती हैं, औपचारिक vulnerability score नहीं।

## उच्च प्राथमिकता वाले निष्कर्ष

### H1. बाधित probe परिनियोजन गेट पास कर सकता है

**अवलोकन।** सत्यापित हैंडशेक पूरा हुआ। probe ने परिणाम दिया, फिर metrics snapshot लिखने से पहले उसे SIGTERM मिला। Linux पर child status −15 था, snapshot अनुपस्थित था और `pqtls-run trigger` ने 0 लौटाया। प्रमुख समीक्षक ने स्वतंत्र रूप से यही परिणाम देखा। JSON में बातचीत किया गया समूह वास्तविक था। समग्र job success गलत थी। कतार से काम निकालने पर भी निकास स्थितियों को उसी तरीके से जोड़ा जाता है। इस परिणाम को सीधे चलाए गए ट्रिगर पर देखा गया था। `jobs.py:111–125` और `runner.py:56, 79–83` देखें।

**ऑपरेटर कार्रवाई।** आवश्यक जाँच में promotion से पहले job और child का परिणाम, अपेक्षित ताज़ा artifact और उसकी पहचान सत्यापित करें। signal या अनुपस्थित आवश्यक प्रकाशन को अस्वीकार करें। **सुधार मानदंड।** अप्रत्याशित exit/signal को exit 2 वाले structured operational error में बदलें, मूल child status और TLS साक्ष्य सुरक्षित रखें और inline तथा queued दोनों jobs में व्यवहार की पुष्टि करें।

### H2. रिकॉर्ड हो रहे विफल हैंडशेक के दौरान fixture सफलता assert कर सकता है

**अवलोकन।** fixture को पहले एक सत्यापित हाइब्रिड अनुरोध मिला। बाद में TLS 1.2 प्रयास अस्वीकृत हुआ। तत्काल assertion पुराना snapshot पढ़ सकता था, इससे पहले कि helper त्रुटि लिखता। तकनीकी समीक्षक ने 30 iterations में 19 false pass देखे। प्रमुख समीक्षक ने दूसरे 30 में 22 देखे। ये गणनाएँ scheduling race स्थापित करती हैं; इन्हें उत्पादन आवृत्ति पर लागू न करें। दो मौजूदा परीक्षण assertion से पहले एक और सफल अनुरोध करते हैं, जो क्रमिक helper के साथ synchronization करता है। `_server.py:36–46`, `plugin.py:86–110` और `tests/test_fixture.py:52, 131` देखें।

**ऑपरेटर कार्रवाई।** जो परीक्षण जानबूझकर अस्वीकृति करते हैं उनमें अस्वीकृत क्लाइंट का परिणाम सीधे assert करें और उसका साक्ष्य रखें। **सुधार मानदंड।** helper को शुरू किए गए सभी कार्यों के लिए स्पष्ट barrier दें, फिर सुसंगत snapshot लौटाएँ। अस्वीकृति के तुरंत बाद, अतिरिक्त अनुरोध या मनमाने sleep के बिना, तत्काल assertion जाँचें।

### H3. खोया हुआ xdist worker नया, पूरी तरह हाइब्रिड fixture snapshot दे सकता है

**अवलोकन।** एक worker ने अच्छा fixture observation दिया। इसके बाद fixture वाला test अपना worker खो बैठा। Pytest ने failure बताया जबकि सहेजे metrics में hybrid 1, classical 0 और inconclusive 0 था। shipped Prometheus rule इस संयोजन को verified hybrid मानता है। controller teardown reports एकत्र करता है और कोई counts मिलने पर exit 1 स्वीकार करता है। `plugin.py:59–72` और `monitoring/pqtls.rules.yml:9–16` देखें।

**ऑपरेटर कार्रवाई।** यदि TLS snapshot ताज़ा हो तब भी worker-loss report को अधूरा साक्ष्य मानें। metrics के साथ मूल pytest परिणाम आवश्यक करें। **सुधार मानदंड।** अपूर्ण fixture observations और worker loss को स्पष्ट रूप से track करें। crash से inconclusive evidence होना चाहिए, जबकि पूर्ण TLS observations के साथ असंबद्ध सामान्य test failure अलग पहचानी जा सके।

### H4. Metrics destination शामिल NGINX नीति को अधिलेखित कर सकता है

**अवलोकन।** write permission के साथ, metrics destination को अस्थायी active policy include पर निर्देशित करने वाली drift जाँच ने 0 लौटाया और उस include को Prometheus text से बदल दिया। अगला NGINX configuration test विफल हुआ। checker मुख्य config और baseline paths की रक्षा करता है, पर उसका अंतिम atomic replace किसी included file को लक्ष्य बना सकता है। `drift.py:199–205, 224–229` और `metrics.py:63` देखें।

**ऑपरेटर कार्रवाई।** checker को config, baseline और trust inputs तक केवल-पठन पहुँच दें। लिखने की अनुमति केवल अलग metrics directory को दें। **सुधार मानदंड।** मापन से पहले destinations सीमित या सत्यापित करें, जिसमें config includes और स्पष्ट inputs शामिल हों। ऐसा परीक्षण जोड़ें जो अस्वीकृत destination पर मूल bytes सुरक्षित रहने और मान्य metrics directory के काम करने की पुष्टि करे।

### H5. Fixture deadline TLS helper को जीवित छोड़ सकती है

**अवलोकन।** वास्तविक fixture ने प्रबंधित दो-सेकंड deadline पार की। runner ने `job_deadline` बताया, पर helper स्थानीय कनेक्शन स्वीकार करता रहा। deadline handling सीधे pytest process को terminate करती है। helper की सफ़ाई सामान्यतः pytest के भीतर चलती है। बार-बार होने पर listener, processes और अस्थायी सामग्री बच सकती है। `jobs.py:84–88`, `plugin.py:136, 157–164` और `_server.py:98` देखें।

**ऑपरेटर कार्रवाई।** हर managed fixture job को सीमित जीवनकाल वाले process scope या container में चलाएँ और termination पर पूरा scope साफ़ करें। **सुधार मानदंड।** समर्थित platform पर descendants का पर्यवेक्षण करें, timeout के बाद उन्हें reap करें और पुष्टि करें कि helper process, open port और अस्थायी credentials हट गए।

## अतिरिक्त निष्कर्ष

| प्राथमिकता और स्थान | साक्ष्य और परिणाम | सुधार और regression मानदंड |
|---|---|---|
| मध्यम, unattended monitoring में संभावित उच्च · `collector/src/follow.rs:22–30, 110–122` | rotation के दौरान replacement FIFO ने regular-file जाँच से पहले log open को block किया। regular file लौटने के बाद दो नए रिकॉर्ड गिने नहीं गए और source health 1 रही। | nonblocking open करें, खोली गई फ़ाइल का प्रकार सत्यापित करें और पिछली सफल poll की आयु track करें। healthy file → FIFO → healthy file को कई polls में जाँचें। सुधार तक स्वतंत्र log freshness monitor करें। |
| मध्यम · `jobs.py:85–86`, `runner.py:79–80` | पूरा test एक non-UTF-8 byte देता था। worker का strict decoding परिणाम सहेजने से पहले विफल हुआ। job running रही और recovery उसके प्रभाव दोहरा सकती थी। | परिभाषित decoding नीति के साथ bytes पकड़ें और जहाँ उचित हो terminal per-job error सहेजें। binary लिखने वाला test और उसका queued successor एक बार पूरा हो। |
| मध्यम · `runner.py:34–37`, `jobqueue.py:70–74` | route हटने के बाद replay हुआ retained event duplicate acknowledgement के बजाय unconfigured-type error लौटाता था। | नए events के routes सुलझाने से पहले transaction के भीतर envelope सत्यापित करें और retained ID/type देखें। route changes और type conflicts जाँचें। |
| मध्यम · `jobs.py:91–109`, `plugin.py:175–176` | अस्थायी helper startup failure से recovery हुई। default pytest capture के साथ managed result में retry निदान नहीं था। capture बंद करने पर वही test इसे दिखाता था। | pytest output capture से स्वतंत्र structured diagnostics सुरक्षित रखें। capture on/off में समान retry warnings और verdict जाँचें। |
| मध्यम · `monitoring/pqtls.rules.yml:9–30` | आखिरी hybrid run के 24 घंटे 10 मिनट बाद rules ने high-severity regression बताया। बार-बार evaluation से दर्ज hybrid स्थिति अधिक नई दिखाई दी। वादा की गई 24-घंटे की सीमा ने अपेक्षित warning को विस्थापित किया। | history query से वास्तविक verified run completion time आगे पहुँचाएँ। scrape जारी रहते हुए 24 घंटे के ठीक भीतर और बाहर जाँचें। |
| मध्यम · `drift.py:74, 94–101` | resolver ने केवल पहला address इस्तेमाल किया। काम करते IPv4-only listener पर, पहले IPv6 उत्तर के कारण drift inconclusive हुआ जबकि pinned IPv4 जाँच मेल खाती थी। | स्वीकृत distinct addresses जाँचें, या पहुँच योग्य पता चुनें और सभी offers में वही रखें। अपरीक्षित पथ दर्ज करें; प्रमाणपत्र और नीति विफलताएँ स्पष्ट रखें। |
| निम्न · `probe.py:26, 63` | बहुत बड़ा पर सीमित socket timeout validation पास कर गया, uncaught overflow हुआ, JSON नहीं बना और exit 1 लौटा—जो आम तौर पर classical TLS enforcement परिणाम है। | कनेक्ट करने से पहले platform-समर्थित सीमाएँ validate करें। बहुत बड़े मान invalid input के रूप में exit 2 दें। |
| निम्न · `ci/gitlab-pqtls.yml:16–24` | invalid input और अनुपस्थित snapshot पर probe ने 2 लौटाया और CI template ने 1 लौटाया। pipeline विफल हुई, पर कारण कोड अस्पष्ट हुआ। | probe error बनाए रखें या अनुपस्थित publication को operational failure के रूप में स्पष्ट वर्गीकृत करें। अनुपस्थित artifact वाली job जाँचें। |

## आधिकारिक मार्गदर्शन के अनुरूपता

| उत्पाद दावा या धारणा | समीक्षा परिणाम | उपयोग पर प्रभाव |
|---|---|---|
| लक्ष्य मानकीकृत हाइब्रिड समूह है। | अनुरूप। RFC 10024 तीन ECDHE/ML-KEM TLS 1.3 समूह परिभाषित करता है। collector द्वारा पहचाने गए group ID IANA से मेल खाते हैं। | probe, fixture और strict profile X25519MLKEM768 पर केंद्रित हैं। collector अन्य दो को भी गिनता है। dashboard में यह अंतर बनाए रखें। [RFC 10024](https://www.rfc-editor.org/rfc/rfc10024.html) · [IANA](https://www.iana.org/assignments/tls-parameters/tls-parameters.xhtml#tls-parameters-8) |
| preferred नीति शुरुआत में classical share भेजने वाले क्लाइंट को upgrade करती है। | परीक्षण किए बिल्ड और offer पर अनुरूप। slash-separated पहला tuple hybrid पर बातचीत करता था। उसी नियंत्रण में flat colon-separated सूची, जिसमें hybrid पहले था, ने X25519 चुना। | crypto library या listener बदलने के बाद advertised-group/initial-share संयोजन जाँचें। [OpenSSL group preferences](https://docs.openssl.org/3.5/man3/SSL_CTX_set1_curves/) |
| अस्वीकृत TLS 1.2 offer संस्करण अक्षम होने को स्थापित करता है। | सामान्य दावा करने के लिए अपर्याप्त। TLS 1.2 सक्षम पर असंगत ECDHE parameters वाले बदले listener ने offer अस्वीकार किया। ठीक release ने disk drift और runtime match लौटाया। | runtime match को sampled offers के परिणाम के रूप में पढ़ें। संस्करण अक्षम होने की पुष्टि प्रभावी listener settings से करें। [NGINX HTTPS](https://nginx.org/en/docs/http/ngx_http_ssl_module.html) |
| strict settings session reuse रोकती हैं। | स्थानीय strict tests में ताज़ा और पहले सहेजे sessions ने नए handshakes बनाए। TLS 1.3 ticket संदेश फिर भी दिखे। preferred control ने session resume किया। | बदलाव के दोनों ओर New/Reused जाँचें और ticket issuance के शब्दों को सावधानी से लिखें। [OpenSSL ticket behavior](https://docs.openssl.org/3.5/man3/SSL_CTX_set_options/) |
| access logs उत्पादन में hybrid उपयोग दिखाते हैं। | ये देखे गए leg पर लॉग किए HTTP requests मापते हैं। कई अनुरोध एक TLS connection साझा कर सकते हैं। अस्वीकृत handshakes की कोई entry न हो सकती है। `collector/src/metrics.rs:26–37` protocol/group pair पर भी भरोसा करता है और TLS-1.3 से पहले के असंगत रिकॉर्ड को hybrid ID के साथ गिन सकता है। | हर तय करें; unknown, invalid, freshness और स्वतंत्र सफलता संकेत देखें। असंभव pairing के लिए consistency check जोड़ें। [NGINX logging](https://nginx.org/en/docs/http/ngx_http_log_module.html) |
| सफल group जाँच व्यापक PQ migration या अनुपालन सिद्ध करती है। | जाँच key establishment का विशिष्ट अवलोकन देती है। प्रमाणीकरण, PQ signatures, module validation, data inventory, अन्य termination points और संगठन नीति के लिए अतिरिक्त साक्ष्य चाहिए। | परिणाम को service owner, leg, build और data scope से जोड़ें। मैनुअल कार्यविधि के लिए paper अलग उपयोग करें। [NIST transition guidance](https://csrc.nist.gov/pubs/ir/8547/final) · [NIST CMVP](https://csrc.nist.gov/projects/cryptographic-module-validation-program/validated-modules) |

## आधार सत्यापन और रिलीज़ सीमाएँ

- **85 Python tests दो बार पास हुए**, एक बार Python 3.15.2 के तहत और एक बार 3.15.2 helper के साथ Python 3.12.16 पर। सात Rust unit tests पास हुए। दोनों NGINX log configurations ने executable smoke tests में 100 अनुरोध गिने। Native NGINX drift tests, दोनों Prometheus rule suites और स्थानीय Slack-compatible receiver तक Alertmanager firing/recovery सफल रहे।
- स्वच्छ database stress test में दस rounds में हर बार आठ concurrent submissions में एक स्वीकार हुआ और सात duplicates स्वीकार किए गए। प्रकाशित one-worker-per-database सीमा और सीमित crash replay महत्वपूर्ण deployment constraints हैं।
- पैकेज किए NGINX policy tests और स्वतंत्र OpenSSL matrix दोनों loopback पर पास हुए। उत्पादन throughput और tail latency, target service-discovery changes, विविध clients और replicas तथा QUIC जैसे transports पर साक्ष्य अभी नहीं हैं। स्थानीय Slack receiver उसी setup पर message formatting/routing स्थापित करता है।
- **Open-source प्रकाशन के लिए स्वामी का निर्णय चाहिए।** 51-entry ZIP में source, wheel, Linux x86-64 collector और docs हैं। इसमें शीर्ष-स्तर LICENSE नहीं है और Python तथा Rust manifests कोई license घोषित नहीं करते। रिलीज़ को open source बताने से पहले इच्छित पुनर्वितरण शर्तें चुनें और संबंधित पाठ तथा metadata जोड़ें। [Open Source Definition](https://opensource.org/osd)
- **रिलीज़ promotion।** पहले H1–H5 बंद करें और उनके acceptance tests को shipped suites के साथ फिर चलाएँ। फिर वास्तविक application clients, केवल-पठन config inputs, प्रति-replica identities और मापे rollback के साथ staging करें। unattended alert स्रोत के रूप में उपयोग से पहले collector freshness सीमा दस्तावेज़ करें। उत्पादन प्रदर्शन और enforcement pair का hosted CI run अलग validation कार्य हैं।
