# Dashboard और deployment reports

## Live Grafana dashboard

Docker Compose और Python 3 वाले Linux होस्ट पर, निकाले गए toolkit से `sh visibility/start.sh` चलाएँ। `visibility/.env` में दिए शुरुआती password से `admin` के रूप में प्रवेश करें। `http://127.0.0.1:3000/d/pqtls-overview` पर **TLS migration evidence** खोलें। प्रारंभिक script loopback पर Grafana, Prometheus और textfile exporter तैयार करती है। Environment file को निजी रखें। स्थायी volumes Grafana और Prometheus के data सहेजते हैं। पूरे ढाँचे को रोकने के लिए visibility directory में `docker compose stop` चलाएँ।

NGINX के साथ उसी host पर Rust collector शुरू करें। उसका डिफ़ॉल्ट scrape पता `127.0.0.1:9469` है। `visibility/prometheus/collectors.json` में सेवा और परिवेश के labels तथा `visibility/prometheus/expected.rules.yml` में अपेक्षित जाँचें तय करें। Fixture, endpoint और drift की snapshots को `visibility/snapshots/` में अलग `.prom` files में भेजें, या शुरू करने से पहले `PQTLS_SNAPSHOT_DIR` को पहले से मौजूद, पढ़ने योग्य directory पर सेट करें। Snapshot बनाते समय वही सेवा और परिवेश उपयोग करें। Rules बदलने के बाद Prometheus फिर शुरू करें। उदाहरण की inventory uploads-api/staging है।

Dashboard fixture और endpoint के अवलोकन, disk/runtime drift, साक्ष्य की आयु, live traffic, classical हिस्सेदारी, स्रोत और scrape की सेहत तथा अपेक्षित जाँचों की अनुपस्थिति दिखाता है। प्रत्येक panel के लिए तय स्रोतों से साक्ष्य चाहिए। मौजूदा Grafana में इस directory की `grafana/dashboards/pqtls.json` आयात करें, UID `pqtls-prom` वाला Prometheus स्रोत जोड़ें और scrape jobs तथा inventory rules अपने Prometheus में मिलाएँ। दिए compose setup के loopback URLs Linux host networking मानते हैं।

## हर deployment के लिए एक HTML और PDF

Reports extra, जिसमें ReportLab शामिल है, के साथ wheel install करें। एक ही deployment की निम्न files नए evidence directory में इकट्ठा करें। विफल checks के मूल process exit codes बनाए रखें। सभी sources वैकल्पिक हैं। छोड़े गए sources दोनों reports में दिखते हैं।

| Source | Input files |
|---|---|
| Fixture | pytest से `fixture.prom` और pytest exit code वाली `fixture.exit` |
| Endpoint probe | `probe.prom` और `probe.exit`; stdout से वैकल्पिक `probe.json` |
| Drift check | `drift.prom` और `drift.exit`; stdout से वैकल्पिक `drift.json` |
| Collector | इच्छित collector के एक सफल scrape से `collector.prom` और Unix seconds में capture time वाली `collector.time` |

```sh
python -m pip install 'dist/pytest_pqtls-0.8.0-py3-none-any.whl[reports]'
pqtls-report --service uploads-api --environment staging --deployment release-42 \
  --artifacts ./evidence --output ./reports/release-42
```

Browser में `report.html` खोलें, `report.pdf` साझा करें या `report.json` देखें। Output directory नई होनी चाहिए। पूरी हुई report अनुपस्थित, पुराना या अधूरा evidence दिखा सकती है। Report command का status artifact generation बताता है; मूल check statuses pipeline policy तय करते हैं। Default freshness window 1,800 seconds है। इसे बदलने के लिए `--max-age` और किसी deployment timestamp के बाद इकट्ठे evidence की माँग के लिए `--since` दें। Collector counts मौजूदा process lifetime की हैं; traffic बदलाव देखने के लिए Grafana की time-window panels उपयोग करें।

GitLab के लिए, packaged `.pqtls-check` template extend करने वाले job पर `PQTLS_REPORTS=1` सेट करें और runner image में reports extra install करें। Job retained `pqtls-result/` artifacts के तहत HTML, PDF और JSON लिखती है। उसी deployment के विश्वसनीय fixture, drift और collector jobs की artifact directory पर `PQTLS_EXTRA_EVIDENCE` सेट करें। Job endpoint evidence स्वयं प्राप्त करती है। Templates और उदाहरण reports को बाहरी workspace पर कोई संदेश नहीं भेजना पड़ता।
