# pytest-pqtls

संस्करण 0.8.0 में [लाइव डैशबोर्ड और हर डिप्लॉयमेंट की रिपोर्ट](visibility/README.md) जोड़े गए हैं।

संस्करण 0.7.0 में [कॉन्फ़िगर करने योग्य पुनःप्रयास, बैच, स्ट्रीम और टिकाऊ event queue](execution/README.md) जोड़े गए हैं। नामित pytest suites, deployment probes और drift checks को inline चलाएँ या स्थानीय worker को भेजें। मौजूदा आदेश अलग से अब भी काम करते हैं।

वैकल्पिक [NGINX drift जाँच](nginx/DRIFT.md) समीक्षित configuration fingerprint की डिस्क पर मौजूद फ़ाइलों से तुलना करती है और अलग से जाँचती है कि endpoint क्या स्वीकार करता है। यह पहचानती है कि आवश्यक endpoint चुपचाप classical connections स्वीकार कर रहा है, जबकि सामान्य clients hybrid पर बातचीत करते रहते हैं। जाँच मौजूदा Prometheus और वैकल्पिक Slack alerts से जुड़ती है।

| यदि जानना हो… | क्या चलाएँ | साक्ष्य |
|---|---|---|
| क्या हमारे एप्लिकेशन का वास्तविक HTTP client X25519MLKEM768 पर बातचीत कर सकता है? | `pq_tls_server` pytest fixture. Client को उसके URL पर भेजें और अस्थायी CA पर भरोसा करें। | पूरे हुए test requests पर समूह, और fixture द्वारा देखे गए विफल handshakes। |
| हमारा परिनियोजित TLS endpoint probe से क्या बातचीत करेगा? | वही wheel install करें, फिर `pqtls-check https://your-host` चलाएँ। | एक सत्यापित TLS 1.3 handshake. Probe कोई HTTP अनुरोध नहीं भेजता। |
| इस NGINX परिनियोजन में clients क्या उपयोग कर रहे हैं? | HTTPS access log के साथ `pqtls-collector` चलाएँ और `/metrics` scrape करें। | उस TLS terminator पर बातचीत किए समूह वर्ग के अनुसार अनुरोध गणना। |

सेटअप के लिए [नीचे का fixture उदाहरण](#run-the-demo), [probe और telemetry मार्गदर्शिका](monitoring/README.md), या [collector त्वरित प्रारंभ](collector/README.md) देखें। परिणामों की तुलना, suites दोहराने और परीक्षित सीमाएँ देखने के लिए [validation guide](TESTING.md) देखें।

<a name="run-the-demo"></a>
## डेमो चलाएँ

Archive निकालें, `pytest-pqtls` निर्देशिका खोलें और ये आदेश चलाएँ। सबसे सरल सेटअप Python 3.15+ स्थापना है जो OpenSSL 3.5+ से जुड़ी हो और जिसमें hybrid group उपलब्ध हो।

```sh
python3.15 -m venv .venv
. .venv/bin/activate
python -m pip install ./dist/pytest_pqtls-0.8.0-py3-none-any.whl
python -m pytest -q -s examples/test_upload.py
```

PowerShell में `.venv\Scripts\Activate.ps1` से environment सक्रिय करें। Plugin उसके pytest entry point से पंजीकृत है। Source से install भी `python -m pip install .` से उपलब्ध है।

अपेक्षित परिणाम सफल upload और `{'X25519MLKEM768': 1}` है। उसी test में regression दिखाने के लिए POSIX shell पर चलाएँ:

```sh
PQTLS_DEMO_CLASSICAL=1 python -m pytest -q examples/test_upload.py
```

यह आदेश जानबूझकर exit code 1 देता है। Upload 200 लौटाता है, फिर fixture देखे गए classical group की रिपोर्ट करता है। PowerShell में pytest चलाने से पहले `$env:PQTLS_DEMO_CLASSICAL = "1"` सेट करें और बाद में `Remove-Item Env:PQTLS_DEMO_CLASSICAL` से हटाएँ।

## अपने एप्लिकेशन का वास्तविक Python runtime उपयोग करें

यदि app पुराना Python संस्करण उपयोग करता है, तो wheel app के test environment में install करें। Helper को अलग सक्षम interpreter की ओर इंगित करें। केवल server उसी interpreter में चलता है।

```sh
python -m pytest --pqtls-python=/path/to/python3.15 -q -s examples/test_upload.py
```

`PQTLS_PYTHON` CI job के लिए वही path सेट करता है। App interpreter Python 3.10+ पर plugin लोड कर सकता है और सकारात्मक demo पास करने के लिए hybrid group समर्थन चाहिए। यदि app runtime में hybrid समर्थन नहीं है, तो assertion विफल होना अपेक्षित है। विकास मशीन पर helper उपलब्ध कराने का एक तरीका `uv python install 3.15` है; फिर `uv python find 3.15` का path लें।

## मौजूदा test में जोड़ें

अपने एप्लिकेशन का सामान्य client और नया connection उपयोग करें। Fixture का base URL और अस्थायी CA उन्हीं config paths से दें जिनका app पहले से उपयोग करता है। इसकी सामान्य key-exchange settings बनाए रखें। उदाहरण मानता है कि ऐसा client factory पहले से है।

```python
def test_document_submission(pq_tls_server):
    client = make_document_client(
        base_url=pq_tls_server.url,
        ca_bundle=pq_tls_server.ca_file,
    )
    assert client.upload(b"test document").status_code == 200
    pq_tls_server.assert_hybrid_key_exchange()
```

Fixture किसी भी path पर GET और निश्चित लंबाई वाला POST स्वीकारता है और HTTP/1.x पर `200 ok` लौटाता है। Clients को loopback तक सीधे पहुँचना और fixture CA पर भरोसा करना चाहिए। ऐप-विशिष्ट उत्तर, HTTP/2 या chunked uploads वाले tests के लिए विस्तार चाहिए। हर fixture instance का अपना port, CA, helper और observations होते हैं। यह हर response के बाद connection बंद करता और request bodies त्याग देता है।

| परिणाम | अर्थ |
|---|---|
| Pass | कम से कम एक request पूरा हुआ और हर देखे गए request-bearing connection ने लक्ष्य hybrid group पर बातचीत की। Assertion group counts लौटाता है। |
| Classical group reported | HTTP अनुरोध classical key exchange से सफल हुआ। Client TLS library और configured groups जाँचें। |
| No completed request, handshake error or missing group | Fixture के पास स्वच्छ साक्ष्य नहीं है। Assertion विफल होकर कारण बताएगा। |
| Helper setup error | चयनित interpreter, उससे जुड़ा OpenSSL और उपलब्ध groups जाँचें। |

यह test द्वारा उपयोग किए गए connections मापता है। Production load balancer या proxy अलग group पर बातचीत कर सकता है। अस्थायी CA पारंपरिक certificate signatures उपयोग करता है। Production traffic, post-quantum signatures और अन्य application protocols की अलग जाँच चाहिए।

## Prototype tests दोहराएँ

pytest वाले environment में अतिरिक्त test dependencies install करें, फिर चलाएँ:

```sh
python -m pip install '.[test]'
python -m pytest -q -n 2 tests examples
```

परीक्षण urllib और HTTPX, hybrid तथा classical ग्राहक, मिले-जुले connection, बिना अनुरोध की स्थिति, प्रमाणपत्र अस्वीकृति, सेटअप विफलताएँ और assertion के बाद संसाधन-मुक्ति को कवर करते हैं। उदाहरण ग्राहक की सामान्य डिफ़ॉल्ट सेटिंग के साथ upload चलाता है। शामिल wheel फिर बनाने के लिए `python -m pip wheel --no-deps . -w dist` चलाएँ।
