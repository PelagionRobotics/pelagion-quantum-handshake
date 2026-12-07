# Events पर जाँच चलाना

Wheel को ऐसे Python environment में install करें जो probe और drift checks चला सके। `runner.example.json` copy करें, उदाहरण origin को अपने संचालन वाले origin से बदलें और reviewed baseline तथा NGINX paths दें। Target की argument list के paths, registry वाले directory के सापेक्ष resolve होते हैं। जाँचें runner के अपने interpreter से चलती हैं। `fixture` target kind plugin लोड करके विश्वसनीय pytest suite चलाता है। इसके arguments अपने tests की ओर रखें, उनकी dependencies install करें और अलग helper interpreter चाहिए तो `PQTLS_PYTHON` सेट करें। Fixture target की working tree और tests को CI job वाली trust boundary में रखें।

## Delivery mode चुनें

| Mode | Input और execution | Output |
| --- | --- | --- |
| Event trigger | सफल deploy या reload hook से `pqtls-run trigger` चलाएँ। हर event type उसके configured targets तक जाता है। | हर target के लिए एक JSON परिणाम। Exit code pipeline रोक सकता है। |
| Stream | `pqtls-run stream` को हर पंक्ति में एक JSON object दें। हर पूर्ण event तुरंत शुरू होता है। | stdin खुला रहते हुए, हर event process करने के बाद हर target का एक परिणाम flush करता है। |
| Batch | वही format `pqtls-run batch --batch-size 25` को दें। Batch भरने या input बंद होने पर execution शुरू होता है। Targets क्रमशः चलते हैं। | हर batch के लिए एक JSON object, जिसमें input event के अनुसार परिणाम समूहित हैं। EOF अंतिम अधूरे batch को flush करता है। |
| Queued delivery | किसी भी input mode में `--queue /path/to/checks.sqlite` जोड़ें। Batch की admissions एक transaction साझा करती हैं। | Commit के बाद producer पुष्टि देता है। अलग स्थानीय worker जाँच चलाकर परिणाम सहेजता है। |

Deployment pipeline में हर event को उसी pipeline से स्थिर ID दें। Reload hook में event तभी भेजें जब reload सफल हो।

```sh
pqtls-run trigger --config checks.json --type deployment.finished --id "deploy-$CI_PIPELINE_ID"
pqtls-run stream --config checks.json < events.ndjson
pqtls-run batch --batch-size 25 --config checks.json < events.ndjson
```

उदाहरण input line `{"id":"reload-42","type":"nginx.reloaded"}` है। Fixture उदाहरण में `ci.test` event packaged upload suite चुनता है, यदि registry मूल `execution` directory में हो। Event में केवल उसकी ID और registered type आता है। Endpoints, arguments और routing operators registry में तय करते हैं। CI step, service hook या message consumer CLI चला सकता है। Web-facing event receiver के लिए अलग adapter चाहिए।

## Retry settings

डिफ़ॉल्ट रूप से Python checks एक बार चलती हैं। `retries` अतिरिक्त प्रयासों की संख्या है। उदाहरण के लिए, 2 का अर्थ कुल 3 प्रयास है। Runner-व्यापी नीति `retry` के अंतर्गत, check-type override `check_types` में और प्रत्येक target पर वैकल्पिक `retry` सेट करें। Dictionaries इस क्रम में merge होते हैं। फिर नामित operation उसकी प्रभावी settings को override करता है। प्रति कारण सीमा कुल प्रयास घटा सकती है। Target का `deadline` retries और backoff समेत पूरी managed check की समय-सीमा तय करता है (डिफ़ॉल्ट 120 seconds)।

| Field | अर्थ | डिफ़ॉल्ट |
| --- | --- | --- |
| `retries` | एक job में हर operation के अधिकतम अतिरिक्त प्रयास | 0 |
| `delay`, `factor`, `cap` | पहली प्रतीक्षा seconds में, गुणक (स्थिर delay के लिए 1), अधिकतम प्रतीक्षा seconds में | 0.25, 2, 10 |
| `jitter` | 0 से 1 तक का अंश। हर प्रतीक्षा को `delay × (1 − jitter)` और वर्तमान capped delay के बीच समान रूप से चुनें। | 0 |
| `operations` | अलग-अलग operations का override। उपलब्ध नाम `probe`, `resolve`, `config`, `hybrid_capable`, `classical_only`, `tls12`, `metrics` और `helper_start` हैं। | Inherit |
| `reason_limits` | किसी कारण के लिए अतिरिक्त प्रयासों की सीमा। उस कारण को बंद करने के लिए 0 दें। कारण: `timeout`, `dns`, `name_resolution`, `connection_error`, `nginx_timeout`, `io_transient`, `helper_timeout` और `helper_busy`। | Operation budget |

उदाहरण में API probe को timeout के बाद अधिकतम एक retry, सभी jobs के probe `dns` कारण के लिए अधिकतम एक DNS retry, और NGINX configuration dump के retries बंद हैं। Drift resolver अलग `name_resolution` कारण उपयोग करता है। अस्थायी errors के मिले-जुले क्रम पर हर per-reason cap और operation-व्यापी कुल सीमा लागू रहती है।

Standalone tools के लिए inner retry policy अलग JSON file में रखें और नीचे के public options उपयोग करें। `PQTLS_RETRY_JSON` से environment defaults उस file के साथ merge होते हैं। Standalone `--retries` विकल्प सामान्य और operation retry counts को override करता है, जबकि per-reason सीमाएँ लागू रहती हैं। Managed jobs registry की resolved policy उपयोग करती हैं।

```sh
pqtls-check https://api.example.test --retry-config retry.json --require-hybrid
pqtls-drift check --baseline approved.json --config /etc/nginx/nginx.conf --retries 0
pytest --pqtls-retry-config retry.json --pqtls-helper-retries 2
```

Classical negotiation, certificate verification failure, स्पष्ट TLS rejection और पुष्टि किया गया drift अपने संबंधित operations के लिए अंतिम observations हैं। Helper retries केवल startup के लिए हैं। सामान्य check retries pytest assertion या application request दोबारा नहीं चलाते। Crash recovery पूरी queued suite replay कर सकती है, इसलिए non-repeatable effects वाले tests के लिए `--crash-retries 0` चुनें। अस्थायी snapshot-write error handshake दोहराए बिना publication दोहरा सकती है। Standalone commands retry warnings और exhaustion errors को JSON के रूप में stderr पर लिखते हैं। Managed runner परिणाम के साथ ये diagnostics देता है।

## Queue संचालन और विफलता प्रबंधन

Database को persistent local storage की writable directory में बनाएँ और उसी host पर worker चलाएँ। Producer हर check के arguments और resolved retry policy सहेजता है। Referenced CA, baseline और configuration files worker के लिए उपलब्ध रखें।

```sh
pqtls-run trigger --config checks.json --type nginx.reloaded --id reload-42 --queue ./checks.sqlite --capacity 500
pqtls-run work --queue ./checks.sqlite --follow --poll 0.5 --crash-retries 1
pqtls-run result --queue ./checks.sqlite --id reload-42
pqtls-run prune --queue ./checks.sqlite --older-than 604800
```

- Database concurrent producers और एक worker स्वीकारता है। एक event के सभी targets साथ queue में आते हैं। Capacity से बड़ा event `queue_full` और exit 2 देता है। Producers की capacity समान रखें और जगह होने पर अस्वीकृत event फिर भेजें। Outstanding jobs की डिफ़ॉल्ट क्षमता 10,000 है।
- Event सहेजे रहने पर वही ID और type फिर देने से `duplicate` मिलता है। अलग type देने पर `id_conflict` आता है। Inline runs हर input पर चलते हैं, repeated IDs पर भी।
- Worker पूरा परिणाम emit करने से पहले सहेजता है। Result commit होने से पहले interruption पर job फिर चल सकती है। डिफ़ॉल्ट एक अतिरिक्त शुरुआत की अनुमति देता है। Recovery में `--crash-retries 0` स्पष्ट interrupted-job error दर्ज करता है। Check के दौरान मारे गए process का child अपना प्रयास पूरा कर सकता है। Metrics publication जैसे बाहरी प्रभावों को दोहराए जा सकने योग्य मानें। यह queue bounded crash recovery के साथ स्थानीय at-least-once processing के लिए है।
- `work` लंबित jobs drain करके निकलता है। `--limit N` run सीमित करता है और `--follow` नए events की प्रतीक्षा करता है। `result` लंबित, चल रही या पूरी स्थिति, start count और सहेजे evidence देता है। इसका exit code lookup का परिणाम बताता है। Check outcome के लिए stored job exit code पढ़ें। Pruning पूरी records और उनका deduplication history हटाती है।
- अमान्य events में line बताने वाली error आती है, फिर बाद का input चलता रहता है। अमान्य runner config, storage error, प्रति-job deadline या विफल check process error देते हैं। Inconclusive check या operational failure पर runner exit 2, enforcement mode में policy violation पर 1 और सफल execution पर 0 देता है। Report-only probe classical warning के साथ exit 0 दे सकता है। Fixture target pytest verdict, exit code और अंतिम summary line देता है। Failed tests exit 1 देते हैं; pytest config या collection errors 2 में map होते हैं। Batch या drain के लिए सबसे बड़ा exit code लागू होता है। Queued producer का exit 0 केवल admission की पुष्टि है।
- उपलब्ध होने पर हर पूरी probe या drift job अपना TLS evidence साथ रखती है, भले metrics snapshot लिखना विफल हो। कठोर job deadline पूर्ण evidence emit होने से पहले check रोक सकती है। Database और log access को उस evidence संभालने वाले operators तक सीमित रखें।

## Collector और integrations

अलग Rust process लगातार NGINX logs पढ़ता है। उसके `--poll-ms`, `--retry-ms`, `--retry-max-ms` और `--max-retries` विकल्प हर collector के polling और source recovery को नियंत्रित करते हैं। डिफ़ॉल्ट poll 100 ms और असीम प्रयासों के साथ स्थिर 100 ms retry है। सफल read लगातार विफलताओं की सीमा reset करता है। सीमित exponential backoff के लिए अधिकतम delay बढ़ाएँ। सीमा पूरी होने पर follower रुकता है, metrics endpoint चालू रखता है और `pqtls_live_log_source_up 0` दिखाता है। Source ठीक करने के बाद restart करें। अधूरे और malformed log records पर collector का मौजूदा bounded parser और counters लागू रहते हैं।

GitLab Pushgateway उदाहरण curl delivery के लिए `PQTLS_PUSH_RETRIES`, `PQTLS_PUSH_RETRY_DELAY` और `PQTLS_PUSH_TIMEOUT` देता है। Slack notification grouping और delivery Alertmanager के पास रहती है। Job retry settings checks पर लागू हैं। Notification timing [Slack integration](../monitoring/slack/README.md) में configure करें।
