# Toolkit alerts को Slack पर भेजें

यदि आपकी टीम TLS alert आने और उसके साफ़ होने पर Slack संदेश चाहती है, तो यह integration चालू करें। Prometheus toolkit rules का मूल्यांकन करता है। Alertmanager notifications समूहित करता है और Slack incoming webhook के लिए चुने channel पर भेजता है। Slack delivery NGINX request path से स्वतंत्र चलती है। Collector, probe और fixture Slack बंद होने पर भी चल सकते हैं।

## Channel जोड़ें

1. अपने workspace में Slack app पर Incoming Webhooks चालू करें। **Add New Webhook to Workspace** चुनें, destination channel चुनें और app को authorize करें। आधुनिक incoming webhook उसी channel से जुड़ा होता है। [Slack incoming webhook setup](https://docs.slack.dev/messaging/sending-messages-using-incoming-webhooks/)
2. पूरा webhook URL secret के रूप में सहेजें और उसे Alertmanager द्वारा पढ़ी जा सकने वाली `/run/secrets/pqtls-slack-webhook` file पर mount करें। File में केवल URL रखें। Secret कहीं और mount हो तो receiver में `api_url_file` बदलें। URL को Git और CI artifacts से बाहर रखें।
3. [receiver.yml](receiver.yml) को अपने मौजूदा Alertmanager config की **receivers** सूची में मिलाएँ। उदाहरण channel name को webhook के लिए authorize किए channel से बदलें। [route.yml](route.yml) को **route.routes** में उन मौजूदा children से पहले मिलाएँ जो उन्हीं alerts को ले सकते हैं। दोनों files YAML list fragments हैं। [Alertmanager configuration](https://prometheus.io/docs/alerting/latest/configuration/#slack_config)
4. पूरी configuration पर `amtool check-config /path/to/alertmanager.yml` चलाएँ, फिर अपनी सामान्य deployment प्रक्रिया से Alertmanager reload करें। मौजूदा installation के लिए अपने service labels की routing भी `amtool config routes test --config.file=/path/to/alertmanager.yml alertname=PqTlsLiveLogUnavailable job=pqtls-collector` से जाँचें।
5. Toolkit के [fixture और probe rules](../pqtls.rules.yml) और/या [live collector rules](../../collector/examples/pqtls-live.rules.yml) Prometheus में load करें। पुष्टि करें कि Prometheus alerts Alertmanager तक भेजता है। यह connection पहले से हो तो उसी का उपयोग करें। एक ही host की services के लिए न्यूनतम Prometheus उदाहरण:

   ```yaml
   alerting:
     alertmanagers:
       - static_configs:
           - targets: ["127.0.0.1:9093"]
   ```

अलग containers या machines में, Prometheus से पहुँच योग्य Alertmanager service address दें। मौजूदा silences, inhibition rules और notification time windows अब भी लागू रहते हैं।

## Slack में क्या दिखता है

| Source | उदाहरण alert | संदेश में संदर्भ |
| --- | --- | --- |
| Deployment probe | `PQTLSHybridRegression` | Service, environment, check और rule का summary |
| Metrics चालू वाली pytest fixture | `PQTLSClassicalObserved` | Service, environment, check और rule का summary |
| Policy drift | `PQTLSPolicyDrift` | Service, environment, check और प्रभावित dimension (disk या runtime) |
| Live NGINX collector | `PqTlsLiveClassicalShareHigh` | उपलब्ध होने पर job और instance, साथ में rule का summary |

Incident के दौरान संदेश का शीर्षक `FIRING` से शुरू होता है। Group साफ़ होने पर यह `RESOLVED` से शुरू होता है। Resolved notification का अर्थ है कि rule condition साफ़ हुई। उदाहरण के लिए, यह सिद्ध नहीं करता कि अब हर client hybrid negotiate करता है।

Route toolkit alert-name prefixes `PQTLS` और `PqTlsLive` से मेल करता है। यह प्रारंभिक group के लिए 30 seconds प्रतीक्षा करता है, बाद के बदलाव पाँच-मिनट के अंतराल पर batch करता है और लगातार alerts के लिए चार घंटे बाद याद दिलाता है। Operators इन settings को बदल सकते हैं। `continue: true` होने पर बाद के मेल खाते sibling routes भी सूचना भेज सकते हैं। केवल fallback के रूप में उपयोग किया गया parent receiver किसी child के मेल खाने पर छोड़ दिया जाता है। यदि मौजूदा destination को भी ये alerts मिलने चाहिए, तो उसे स्पष्ट matching sibling बनाएँ या Slack configuration उपयुक्त मौजूदा receiver में जोड़ें। Merged routing tree पर toolkit alert और असंबंधित alert दोनों जाँचें।

बंद करने के लिए Slack child route और उसका receiver हटाएँ, फिर reload करें। Channel बदलने पर नए channel के लिए authorized webhook बनाएँ और mounted secret तथा receiver configuration update करें।

<a name="verify-locally"></a>
## स्थानीय रूप से सत्यापित करें

Alertmanager और amtool उपलब्ध हों, तो निकाले गए toolkit root से चलाएँ:

```sh
python3 monitoring/slack/smoke.py --alertmanager alertmanager --amtool amtool
```

Test merged configuration validate करता है, वास्तविक Alertmanager शुरू करता है, API से synthetic alerts भेजता है और स्थानीय HTTP server को भेजे गए Slack attachment payloads की जाँच करता है। यह चारों sources के firing और resolved notifications जाँचता है, पहले से मौजूद destination बनाए रखता है और असंबंधित alert को Slack से बाहर रखता है। Test grouping intervals छोटा करता है और Slack credentials नहीं चाहता। वास्तविक Slack delivery के लिए आपके channel का webhook और सक्षम deployment आवश्यक है।
