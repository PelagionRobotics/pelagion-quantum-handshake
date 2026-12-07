# TLS migration की निगरानी

Package deployment के बाद एक बार check चलाता है या मौजूदा pytest run से एकत्र evidence export करता है। दोनों sources के अलग `check` labels हैं। हर source स्थिर service और environment के लिए snapshot प्रकाशित करता है। Application processes को monitoring agent या SDK की ज़रूरत नहीं है।

## Deployed HTTPS service पर आज़माएँ

Installed wheel और hybrid-capable OpenSSL 3.5+ से जुड़े Python 3.15+ वाले environment से चलाएँ। उदाहरण URL को अपनी service से बदलें। Private trust root के लिए `--ca-file` दें।

```sh
pqtls-check https://uploads.example.com \
  --service uploads-api --environment staging --metrics-file uploads.prom
```

Command एक TLS 1.3 handshake करती है, certificate chain और hostname validate करती है और negotiated group, duration तथा सीमित reason code वाला JSON दिखाती है। यह HTTP request नहीं भेजती। उदाहरण classical result `{"result":"classical","reason":"negotiated","group":"x25519","duration_seconds":0.031}` है। DNS failure, timeout, invalid certificate, TLS failure और अनुपयुक्त local runtime के अलग reason codes और `inconclusive` outcome होते हैं। केवल TLS-1.2 वाला endpoint भी TLS 1.3 handshake को inconclusive बनाता है। Probe एक hybrid group X25519MLKEM768 और तीन classical groups offer करती है। परिणाम जाँचे network path पर चुना गया group बताता है, जिसमें TLS terminator भी शामिल है।

डिफ़ॉल्ट रूप से सभी सफलतापूर्वक report किए findings exit code 0 लौटाते हैं। Classical परिणाम पर 1 या inconclusive पर 2 के लिए `--require-hybrid` दें। Input और output errors फिर भी command विफल करते हैं। Policy exit से पहले metrics file लिखी जाती है, इसलिए CI विफल check का evidence प्रकाशित कर सकती है।

### Probe output का अर्थ समझें

| JSON result और reason | अर्थ और अगली जाँच |
| --- | --- |
| `hybrid / negotiated` | इस probe ने X25519MLKEM768 negotiate किया। मान के लिए `group` पढ़ें। |
| `classical / negotiated` | Endpoint और probe ने offer किए classical group को चुना। Probe द्वारा पहुँचे terminator की group policy देखें। |
| `inconclusive / certificate_verification` | Trust chain और URL में hostname जाँचें। |
| `inconclusive / tls_handshake` | Negotiation विफल हुई। केवल TLS-1.2 वाला endpoint इसका दोहराया जा सकने वाला कारण है। |
| `inconclusive / dns`, `connection_error`, या `timeout` | Probe host से name resolution, reachability और handshake response जाँचें। |
| `inconclusive / unsupported_runtime`, `local_tls_configuration`, या `unrecognized_group` | Probe interpreter, CA file, group support और उपलब्ध हो तो reported group जाँचें। |

`--require-hybrid` के साथ nonzero exit पर भी पूर्ण JSON परिणाम और snapshot मिल सकते हैं। अमान्य command-line argument evidence इकट्ठा करने से पहले code 2 से निकलता है। केवल मौजूदा invocation द्वारा लिखी snapshot प्रकाशित करें। पुनरुत्पादन आदेशों और अपेक्षित परिणामों के लिए [validation guide](../TESTING.md) देखें।

## मौजूदा pytest check export करें

```sh
python -m pytest examples/test_upload.py \
  --pqtls-metrics-file client.prom \
  --pqtls-service upload-worker --pqtls-environment staging
```

`--pqtls-python` अब भी अलग सक्षम helper interpreter की ओर इंगित कर सकता है। `--pqtls-metrics-file` न देने पर pytest telemetry नहीं देता। देने पर केवल controller अंतिम snapshot लिखता है, जिसमें xdist workers की counts भी शामिल हैं। Workload दर्शाने वाले integration tests चुनें। Prototype के अपने जानबूझकर किए fallback और trust-failure tests शामिल हों तो वे भी observations देंगे। pytest exit code test assertions तय करती हैं। Handshake hybrid होने पर भी असंबंधित application assertion विफल हो सकती है।

## Metrics

| Metric | Sample का अर्थ |
| --- | --- |
| `pqtls_last_run_observations{service,environment,check,result}` | पिछले run की observations गिनने वाला gauge। परिणाम hybrid, classical या inconclusive है। Endpoint check एक observation देती है। Fixture में पूरी हुई request वाली connection एक observation देती है। Handshake failures और evidence-विहीन fixtures inconclusive में आते हैं। Mixed run कई outcomes report कर सकता है। |
| `pqtls_last_run_timestamp_seconds{service,environment,check}` | Unix completion time। इससे हाल में पूरी हुई check और अब भी scrape हो रही पुरानी snapshot में अंतर करें। |
| `pqtls_last_run_duration_seconds{service,environment,check}` | Endpoint check का connection establishment समेत समय, या fixture के लिए pytest session का समय। |

`check` का मान `deployed_endpoint` या `client_fixture` है। हर service/environment/check identity के लिए एक producer और एक target रखें। अलग-अलग निगरानी वाले endpoints को अलग स्थिर service names दें। Hostnames, URLs, pipeline IDs, commits, users और raw error messages metric labels में शामिल नहीं होते। विस्तृत diagnostics JSON job artifact में रखें। ये samples synthetic checks और test traffic हैं। वास्तविक end-user hybrid adoption के लिए TLS terminator से अलग traffic measurements चाहिए।

## Drift monitoring

डिस्क और runtime policy alerts के लिए [वैकल्पिक drift check](../nginx/DRIFT.md) install करें। Missing-run alerts के लिए अपेक्षित checks को स्थिर `policy_drift` identity से register करें।

## Prometheus और Alertmanager से जोड़ें

Toolkit alerts किसी channel तक भेजने और recovery messages पाने के लिए [वैकल्पिक Slack setup](slack/README.md) अपनाएँ।

**स्थायी runner।** यदि host पर Node Exporter पहले से चलता है, तो metrics path को उसके configured textfile collector directory में अलग `.prom` file पर रखें। Tool file को atomic ढंग से बदलता है। हर service, environment और check के लिए अलग path रखें। Shared filesystem पर हर identity के writes को क्रमबद्ध करें।

**अल्पजीवी CI runner।** शामिल [GitLab template](../ci/gitlab-pqtls.yml) हर परिणाम HTTPS PUT द्वारा Prometheus Pushgateway पर भेज सकती है। `PQTLS_PUSHGATEWAY` न हो तो केवल स्थानीय CI artifacts रखती है। Runner की gateway पहुँच और trust roots configure करें। Prometheus से gateway scrape करवाएँ, फिर नीचे की rule files लोड करें। Platform team shared CI image में installed wheel, Python runtime और curl रख सकती है। Template शामिल करने के बाद job का उदाहरण:

```yaml
check_uploads_tls:
  extends: .pqtls-check
  stage: verify
  needs:
    - job: deploy_staging
      artifacts: true
  variables:
    PQTLS_SERVICE: uploads-api
    PQTLS_ENVIRONMENT: staging
    PQTLS_ENFORCE: "0"
```

Staging deployment और promotion के बीच `verify` stage घोषित करें। Deploy job dotenv report से `DEPLOYED_URL` export करती है। Gateway URL platform configuration में दें। उचित समय पर `PQTLS_ENFORCE=1` से gate चालू करें। Runs के बीच runner का network path और authentication स्थिर रखें। Service बंद करने पर उसकी पुरानी inventory rule और gateway group या textfile हटा दें।

Prometheus `rule_files` से [pqtls.rules.yml](pqtls.rules.yml) लोड करें। Scheduled checks के लिए [expected.example.yml](expected.example.yml) copy करें और जिन service/environment/check identities की वास्तव में अपेक्षा है, उन्हें register करें। Prometheus को अपने Alertmanager से जोड़ें और `severity` तथा `service` के अनुसार alerts route करें।

| Alert | Trigger और operator कार्रवाई |
| --- | --- |
| `PQTLSHybridRegression` | High। उसी identity के लिए पिछले 24 घंटों में दर्ज hybrid-only run के बाद नई check ने classical exchange देखा। Deployment और उसकी TLS configuration जाँचें। |
| `PQTLSClassicalObserved` | Warning। उस हालिया सत्यापित baseline के बिना नई check में classical exchange दिखा। Migration coverage की समीक्षा करें। Regression alert लागू होने पर यह alert दबा रहता है। |
| `PQTLSCheckInconclusive` | Warning। नए run में handshake विफल हुआ या evidence गायब है। कारण के लिए probe JSON या pytest failure पढ़ें। |
| `PQTLSCheckMissing` | Warning। अपेक्षित check का 30 मिनट से नया sample लगातार 5 मिनट तक नहीं है। इसमें कभी report न करने वाली registered check भी आती है। Runner, publishing और scraping जाँचें। |

शामिल thresholds लगभग हर 10 मिनट में चलने वाली नियमित check मानते हैं। केवल deploy पर चलने वाली job कई दिन शांत रह सकती है। उसे missing-data alerts में तभी register करें जब नियमित cadence भी दें, अन्यथा windows उसके schedule के अनुसार बदलें। Rule evaluation पर नए observations संबंधित condition साफ़ करते हैं। Scrapes के बीच छोटा बदलाव snapshot संग्रह से छूट सकता है; CI JSON artifacts हर execution सुरक्षित रखते हैं।

## Rules सत्यापित करें

```sh
cd monitoring
promtool check rules pqtls.rules.yml expected.example.yml
promtool test rules pqtls.rules.test.yml
```

Scenarios में पहला classical observation, पुष्टि किया गया regression, recovery, inconclusive observation, पुरानी snapshot और कभी report न करने वाली service शामिल हैं। Grafana में वर्तमान coverage chart करने के लिए Prometheus table में `pqtls_last_run_observations{check="deployed_endpoint",result="hybrid"} and on(service,environment,check) pqtls:recent_check` उपयोग करें। Check की उम्र seconds में `time() - pqtls_last_run_timestamp_seconds` से लें।

संदर्भ: [Prometheus batch-job metrics](https://prometheus.io/docs/practices/pushing/), [alerting rules](https://prometheus.io/docs/prometheus/latest/configuration/alerting_rules/), [rule tests](https://prometheus.io/docs/prometheus/latest/configuration/unit_testing_rules/).
