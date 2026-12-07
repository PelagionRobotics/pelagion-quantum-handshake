# NGINX HTTPS endpoint पर hybrid key exchange सक्षम करें

सेवा मालिक TLS terminate करने वाले NGINX instance को configure करके नई connections का negotiation बदल सकता है। Application किसी भी भाषा में लिखी जा सकती है। यदि public TLS किसी CDN या managed load balancer पर terminate होता है, तो client-facing connection बदलने के लिए उसी service को configure करें। NGINX origin profile केवल उन connections पर लागू होता है जो उस origin तक पहुँचती हैं।

ये दोनों वैकल्पिक profiles OpenSSL के TLS implementation का उपयोग करते हैं। Collector किसी भी profile के साथ या अकेले चल सकता है।

| Endpoint policy | Hybrid-capable TLS 1.3 client | केवल classical client |
| --- | --- | --- |
| [Hybrid को प्राथमिकता दें](policies/prefer-hybrid.conf) | Full handshake में X25519MLKEM768 को प्राथमिकता देता है, जब client इसे advertise करे। यदि client पहले केवल classical key share भेजे, तो retry से एक handshake round trip जुड़ सकता है। | Endpoint के protocol, certificate और cipher policy के अधीन, अनुमत classical group (X25519, P-256 या P-384) से जुड़ सकता है। |
| [Hybrid अनिवार्य करें](policies/require-hybrid.conf) | TLS 1.3 और X25519MLKEM768 आवश्यक हैं। यह प्रोफ़ाइल स्टेटलेस टिकट, सत्र कैश और अर्ली डेटा को बंद करती है। जाँच में लिसनर ने फिर भी टिकट संदेश भेजे। सत्र फिर से शुरू करने की कोशिशों में नए, पूरे हैंडशेक हुए। HTTP keep-alive से एक ही कनेक्शन पर कई अनुरोध भेजे जा सकते हैं। | HTTP से पहले TLS handshake विफल होता है। यह TLS 1.2 clients और केवल अन्य hybrid groups समर्थित करने वाले clients पर भी लागू होता है। |

**Public API के लिए**, staging पर preferred policy से शुरू करें। Client compatibility test में SDKs, health checks और gateways शामिल करें। यह profile एक विशिष्ट fallback group list तय करता है, इसलिए अन्य groups पर निर्भर clients जाँचें। **Managed client fleet वाले internal API के लिए**, clients सत्यापित होने के बाद required policy अपनाएँ। Graceful reload के दौरान पहले से स्थापित connections जारी रह सकती हैं।

## एक profile लागू करें

1. ऐसा NGINX HTTP SSL build उपयोग करें जो OpenSSL 3.5+ से जुड़ा हो और X25519MLKEM768 समर्थित करता हो। `nginx -V` जाँचें। अलग से स्थापित openssl command कोई दूसरी TLS library इस्तेमाल कर सकता है। शामिल test वास्तविक NGINX binary चलाता है।
2. `nginx/policies/` से चुनी फ़ाइल deployment-प्रबंधित directory, जैसे `/etc/nginx/pqtls/policies/`, में copy करें। HTTPS `server` block में एक include जोड़ें। उदाहरण:

   ```nginx
   include /etc/nginx/pqtls/policies/prefer-hybrid.conf;
   ```

   लागू करने के लिए `require-hybrid.conf` चुनें। उसी configuration स्तर पर एक-दूसरे से overlap करने वाले TLS directives मिलाएँ ताकि हर directive एक बार आए। परस्पर-विरोधी group policies के लिए inherited `ssl_conf_command` settings देखें। Required profile के लिए समर्पित TLS listener रखें, या उसे साझा करने वाले हर virtual host को, default server समेत, configure और test करें। पुष्टि करें कि application अनचाहे plaintext या वैकल्पिक ingress path से उपलब्ध न हो।
3. `nginx -t` से जाँचें, अपनी सामान्य deployment प्रक्रिया से reload करें, फिर नई connections test करें। वापस जाने के लिए पुराने directives बहाल करें और जाँच तथा reload दोहराएँ। Toolkit profiles को निष्क्रिय रूप में भेजता है।

## Deployed policy सत्यापित करें

उचित trust root के साथ `pqtls-check https://your-host --require-hybrid` चलाकर उस client path से सफल hybrid handshake की पुष्टि करें। यह सकारात्मक जाँच दोनों profiles में सफल हो सकती है। सख्त enforcement जाँचने के लिए केवल-classical client भी चलाएँ। सकारात्मक जाँच जैसा hostname, certificate verification और network path उपयोग करें। Strict endpoint पर TLS handshake rejection की पुष्टि करें। DNS विफलता, TCP refusal या certificate error अलग परिणाम हैं।

Collector पूर्ण logged requests के groups दिखाता है। जाँचे गए configuration में HTTP से पहले अस्वीकृत handshakes access-log record नहीं बनाते। अस्वीकृत clients की गिनती के लिए terminator पर handshake-स्तरीय telemetry उपयोग करें। कोई भी profile post-quantum certificate signatures या application-layer protections नहीं देता। सामान्य deployment के अनुसार endpoint की certificate chain, authentication और authorization बनाए रखें।

## बाद में हुए policy बदलाव पहचानें

समीक्षित baseline की running endpoint के वास्तविक व्यवहार से तुलना करने के लिए [disk और runtime drift check](DRIFT.md) उपयोग करें।

## स्थानीय tests दोहराएँ

Toolkit root से group-aware Python 3.15+, OpenSSL 3.5+ CLI और संगत NGINX उपयोग करें:

```sh
python3.15 nginx/test_policies.py --nginx /usr/sbin/nginx
```

Test हर packaged configuration को validate करता है, RSA और ECDSA P-256 test certificates के साथ loopback पर अलग NGINX चलाता है, hostname और certificate trust सत्यापित करता है, client पर negotiated group जाँचता है और पुष्टि करता है कि कौन-सी requests HTTP handler तक पहुँचीं। इसमें hybrid-only client, hybrid advertise करते हुए शुरुआत में केवल classical key share भेजने वाला client, केवल-classical TLS 1.3 client और TLS 1.2 client शामिल हैं। ये जाँचें full handshakes तक सीमित हैं। Production performance, अन्य TLS terminators और QUIC के लिए अलग मापन आवश्यक है।

[OpenSSL group preferences](https://docs.openssl.org/3.5/man3/SSL_CTX_set1_curves/) · [NGINX HTTPS configuration](https://nginx.org/en/docs/http/ngx_http_ssl_module.html) · [NGINX virtual server selection](https://nginx.org/en/docs/http/server_names.html#virtual_server_selection)
