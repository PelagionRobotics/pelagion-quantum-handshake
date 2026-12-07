<!-- RTL: النص العربي يُعرض باتجاه اليمين إلى اليسار؛ تبقى الروابط والمعرّفات التقنية كما هي. -->
# pqtls-collector 0.8.0

ملف Rust تنفيذي مستقل لرصد مجموعات تبادل المفاتيح التي يسجلها NGINX لطلبات HTTPS. يتابع ملفاً محلياً مخصصاً ويقدم مقاييس Prometheus عبر HTTP. ويمكن تثبيت fixture بلغة Python وdeployment probe كل على حدة.

## التشغيل على مضيف Linux

من جذر toolkit المستخرج، استخدم `bin/linux-x86_64/pqtls-collector` على Linux x86-64 مع glibc 2.34+ وlibgcc_s. إذا أزالت أداة unzip بت التنفيذ، شغّل `chmod +x bin/linux-x86_64/pqtls-collector`. وعلى أهداف Unix الأخرى ابنِ crate محلياً باستخدام Rust 1.70+.

1. انسخ `collector/examples/nginx-http.conf` والمجلد المجاور `log-modes/` إلى `/etc/nginx/pqtls/` أو مجلد الإعداد الذي تختاره. أضف في كتلة NGINX `http`:

   ```nginx
   include /etc/nginx/pqtls/nginx-http.conf;
   ```

   في كل HTTPS server تريد قياسه، أضف تضمين mode **واحداً** بجانب سجلات access-log المعتادة. يستخدم الإعداد الافتراضي:

   ```nginx
   include /etc/nginx/pqtls/log-modes/unbuffered.conf;
   ```

   لتفعيل buffering، استبدل `unbuffered.conf` بـ`buffered.conf` في السطر. استخدم mode نفسه لكل server يكتب إلى مسار سجل TLS واحد. ويمكن للتثبيت القائم تفعيل buffering بإضافة `buffer=4k flush=1s` إلى توجيه TLS `access_log` المخصص. أبق توجيهاً واحداً لذلك السجل.

   | الوضع | متى يقرأ collector كل سجل |
   | --- | --- |
   | Unbuffered (الافتراضي) | فور كتابة NGINX سجل الطلب وقراءة collector التالية للملف. |
   | Buffered (اختياري) | بعد flush NGINX لذاكرة 4 KiB. يضيف هذا قرابة ثانية قبل poll التالية للـcollector في المرور الخفيف. وقد تمتلئ الذاكرة أسرع مع المرور الكثيف. وقد يؤدي خروج worker المفاجئ إلى ضياع السجلات المعلقة. |

   للعودة، اختر `unbuffered.conf` (أو أزل معاملي buffering)، ثم تحقق وأعد التحميل كما في الخطوة 2. يستخدم الوضعان المسار نفسه وأمر collector وعدادات Prometheus نفسها.

   إذا ورث server سجلات access من parent، فكرر التوجيهات الموروثة في server أو أضف سجل collector بجانبها عند مستوى parent. افحص تجاوزات access-log على مستوى location. وجّه كاتب NGINX وقارئ collector إلى الملف نفسه. ينبغي أن تربط الحاويات مجلد السجل كي يرى القارئ الملفات البديلة بعد التدوير.

2. شغّل `nginx -t` وأعد تحميل NGINX عبر عملية النشر المعتادة. يدعم NGINX 1.21.5+ المرتبط بـOpenSSL 3.0+ متغير المجموعة المتفاوض عليها. وتتطلب مفاوضة hybrid الفعلية مجموعة يدعمها كل من العميل ونقطة الإنهاء. استخدم الاختبار المباشر المرفق NGINX 1.26.3 مع OpenSSL 3.5.9.

3. ابدأ collector كمستخدم لديه صلاحية قراءة السجل.

   ```sh
   ./bin/linux-x86_64/pqtls-collector --log /var/log/nginx/pqtls-live.log
   ```

4. أرسل طلب HTTPS وافحص النتيجة من terminal آخر.

   ```sh
   curl -fsS http://127.0.0.1:9469/metrics
   ```

تعني `pqtls_live_log_source_up 1` أن الملف كان متاحاً في آخر poll. ويبدو sample صالح مثل `pqtls_live_requests_total{class="hybrid"} 1`. اربط Prometheus باستخدام `examples/prometheus.yml` في مجلد collector. يقبل listener الافتراضي عمليات scrape المحلية. ولـscrape بعيد، استخدم `--listen PRIVATE_IP:9469` على شبكة مراقبة موثوقة. يقدم endpoint HTTP عادياً بلا مصادقة.

## ما الذي يُحتسب

تزيد كل خانة access-log مكتملة عداد طلب واحد. قد ينتج عن إعادة استخدام الاتصال وتعدد الإرسال في HTTP/2 خانات كثيرة لمصافحة واحدة. المصافحات الفاشلة ومرور TLS الذي لا ينشئ خانة access-log خارج هذا metric. احصر السجل المخصص بنقطة إنهاء TLS التي تخدم العملاء المعنيين. فإذا أنهى CDN TLS العام، يرصد collector عند origin وصلة origin.

| Metric أو الفئة | المعنى |
| --- | --- |
| `hybrid` | X25519MLKEM768 أو SecP256r1MLKEM768 أو SecP384r1MLKEM1024 المدرجة بالسماح، بالاسم أو TLS hex ID المعين. |
| `classical` | مجموعات X25519 أو X448 أو NIST P-256/P-384/P-521 أو FFDHE المدرجة بالسماح، بما في ذلك aliases الشائعة ومعرفات TLS hex. |
| `missing` | يتضمن السجل مجموعة فارغة أو علامة القيمة المفقودة في NGINX. |
| `unknown` | لقيمة حقل المجموعة قيمة خارج تلك القوائم. ويشمل ذلك مجموعات hybrid أخرى وتجريبية وPQ مستقلة حتى إضافة mappings. |
| `pqtls_live_invalid_records_total` | أسطر مكتملة ذات schema غير متوقع أو ترميز غير صالح أو طول يتجاوز 512 byte. |
| `pqtls_live_log_source_up` | صحة متابعة الملف في آخر poll. القيمة صفر عند غياب المصدر أو تعذر قراءته. |

التنسيق المخصص هو `pqtls1|$ssl_protocol|$ssl_curve`. ولا يتضمن عناوين العملاء أو URLs أو أجسام الطلبات أو labels يحددها المستخدم. يمكن لـNGINX تسجيل المجموعة المتفاوض عليها بالاسم أو hexadecimal. أما المتغير الجمع `$ssl_curves` فيصف المجموعات التي عرضها العميل. [متغيرات SSL في NGINX](https://nginx.org/en/docs/http/ngx_http_ssl_module.html#var_ssl_curve) · [مجموعات TLS المدعومة لدى IANA](https://www.iana.org/assignments/tls-parameters/tls-parameters.xhtml#tls-parameters-8)

## التنبيهات والحدود التشغيلية

يوجه [تكامل Slack الاختياري](../monitoring/slack/README.md) تنبيهات المرور المباشر وصحة collector عبر Alertmanager.

تنبه السياسة النموذجية عندما يتجاوز مرور classical نسبة 5% من الطلبات المصنفة لخمس دقائق، شريطة وجود 100 طلب مصنف على الأقل خلال عشر دقائق متحركة. وتتتبع قاعدة منفصلة فجوات أدلة المجموعات. اعتبر الحدود إعدادات للنشر. لا يصدر endpoint الخامل تماماً ذو السجلات المقروءة تنبيهاً عن حصة المجموعات. استخدم deployment probe النشط من toolkit إذا احتجت إلى إشارة مستقلة خلال الخمول.

يفحص collector الملف الخامل كل 100 ms ويعرض مجموعة ثابتة من السلاسل. يضيف سجل NGINX سجلاً منسقاً إضافياً لكل طلب مسجل وعمليات I/O مرتبطة به. يلزم benchmark خاص بعبء العمل لتقدير الإنتاجية والأثر على proxy.

في تدوير rename-and-create، اضبط NGINX لإعادة فتح الملف الجديد. يستنزف collector الملف القديم ويراقب inode سابقاً واحداً للكتابات المتأخرة حتى تمر خمس ثوانٍ من الخمول أو يحدث التدوير التالي. يُفضّل هذا النمط. وقد يؤدي truncate-and-regrow الذي يكتمل كله بين عمليتي poll إلى تخطي بايتات مع copytruncate. موضع البدء الافتراضي هو نهاية سجل موجود. تعيش العدادات في الذاكرة وتُصفّر عند إعادة تشغيل العملية. وقد تُفقد الإدخالات المكتوبة أثناء التوقف. لإعادة تشغيل متعمدة، استخدم `--from-start` لقراءة الملف الحالي من byte zero. أبق metrics إعادة التشغيل منفصلة عن عمليات scrape المباشرة.

## البناء وإعادة الفحوص

من مجلد `collector`، لا يحتاج بناء Rust واختبارات الوحدات إلى crates خارجية.

```sh
cargo test --locked --offline
cargo build --release --locked --offline
python3 tests/smoke.py target/release/pqtls-collector
python3 tests/smoke.py target/release/pqtls-collector --nginx /usr/sbin/nginx
promtool test rules examples/pqtls-live.rules.test.yml
```

يختبر NGINX كلا وضعي السجل المرفقين بالملف التنفيذي نفسه للـcollector. ويتلقى كل وضع طلب HTTPS واحداً من hybrid و99 من classical، بينها 98 على اتصال keep-alive واحد. ويرسل الاختبار أيضاً HTTP عاديّاً ويفتح اتصال TLS بلا إرسال HTTP. وينتظر العدد الكامل ما دام NGINX يعمل، لذا يختبر preset buffered flush المؤقت. يجب أن يدعم كل من NGINX وواجهة OpenSSL النصية X25519MLKEM768 لهذا الاختبار.

إذا كان الوصول إلى endpoint متاحاً لكن كل أعداد الطلبات صفر، فتحقق من gauge صحة الملف، وأرسل طلب HTTPS بعد بدء collector، وتأكد من أن خادم NGINX أو location المعني يصدر السجل المخصص. لا تنتج probe للمصافحة وحدها عينة طلب في الإعداد المختبَر. راجع [دليل التحقق](../TESTING.md) لحالات البدء وإعادة التشغيل والتنبيه.

### إعداد retries لمصدر السجل

استخدم `--max-retries 0` لمحاولة واحدة أو `--max-retries 5 --retry-ms 100 --retry-max-ms 2000` لفترة تعافٍ محدودة. ويسمح حذف عدد المحاولات باستعادة مستمرة. تعيد poll ناجحة ضبط عدد الإخفاقات المتتالية. غيّر فترة polling أثناء الخمول عبر `--poll-ms`. عند نفاد ميزانية retry، يظل listener الخاص بـmetrics متاحاً وتكون صحة المصدر صفراً. أعد تشغيل collector بعد إصلاح مصدر السجل. وتظل سجلات الجزئية والمشوهة خاضعة للمحلل المحدود والعدادات الحالية في collector. [خيارات retry والتسليم](../execution/README.md)
