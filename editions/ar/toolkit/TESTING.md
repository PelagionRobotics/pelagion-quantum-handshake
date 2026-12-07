<!-- RTL: النص العربي يُعرض باتجاه اليمين إلى اليسار؛ تبقى الروابط والمعرّفات التقنية كما هي. -->
# دليل التحقق من toolkit TLS · 0.8.0

## كيفية قراءة القياسات الثلاثة

| الأداة | مصدر الملاحظة | معنى النتيجة الإيجابية | مثال لا تثبته |
| --- | --- | --- | --- |
| `pq_tls_server` | المجموعة من جهة الخادم لطلبات GET أو POST ثابتة الطول التي تكتمل مع خادم loopback مؤقت. | اكتمل طلب واحد على الأقل، وكانت كل المجموعات المرصودة X25519MLKEM768، ولم تسجل fixture أي خطأ handshake. | هل يستخدم CDN الإنتاج هذه المجموعة. |
| `pqtls-check` | مصافحة TLS 1.3 واحدة بدأها probe بعد التحقق من الشهادة واسم المضيف. | اختار endpoint المجموعة X25519MLKEM768 من عرض probe عبر مسار الشبكة المختبَر. | هل يقدم عميل التطبيق العرض نفسه أو ينجح طلب HTTP الخاص به. |
| `pqtls-collector` | سجلات access-log مخصصة عند نقطة إنهاء TLS في NGINX. | كل زيادة في `hybrid` تمثل طلب HTTPS واحداً طابقت مجموعته المسجلة قائمة السماح الهجينة لدى collector. | عدد العملاء الفريدين أو المصافحات أو المرور عبر وصلة CDN غير المرصودة. |

**مثال:** قد تبلغ fixture وprobe كلتاهما عن hybrid بينما يسجل collector طلبات classical. استخدم الاختباران عميلين يدعمان hybrid. وقد يتفاوض عملاء آخرون يصلون إلى نقطة الإنهاء نفسها على X25519. تحقق من وصلة الشبكة المرصودة ومجموعة العملاء قبل اعتبار القياسات متعارضة.

تستهدف fixture وprobe المجموعة X25519MLKEM768. ويتعرف collector أيضاً على SecP256r1MLKEM768 وSecP384r1MLKEM1024، فضلاً عن معرّف hex لكل مجموعة hybrid من الثلاث. يظل نقص الأدلة ظاهراً كـ`inconclusive` في أدوات Python، وكـmetrics منفصلة `missing` أو `unknown` أو لسجلات غير صالحة في collector، وفقاً لما احتواه السجل.

## حالات يمكن إعادة إنتاجها

| المكوّن والحالة | الدليل المتوقع | طريقة الاختبار |
| --- | --- | --- |
| Fixture، وGET مع query وPOST فارغ وPOST حجمه 140,000 byte | ينتج اتصالان جديدان في كل حالة ملاحظتين hybrid. يمتد المحتوى الكبير على قراءات متعددة. | عميل HTTP للتطبيق ← مساعد TLS حقيقي على loopback. |
| Fixture، رفض HTTP | يعيد PUT ورفع chunked الرمز 501. ويعيد Content-Length سالب الرمز 400. لا يترك أي منهما دليلاً على طلب مكتمل. يضيف الرفع الصحيح اللاحق ملاحظة واحدة. | عميل HTTPS بالمكتبة القياسية والمساعد. |
| Fixture، TLS فاشل أو خامل | يترك عميل لا يدعم إلا TLS-1.2 خطأ handshake. لا تضيف مصافحة ناجحة بلا طلب HTTP ملاحظة مجموعة. وتصدر جلسة pytest مع fixture خاملة نتيجة inconclusive واحدة. | TLS فعلي، مع استدعاء pytest منفصل وفحص ملف metrics. |
| Fixture، مجموعات مختلطة وعملاء متوازيون | قد يتزامن نجاح HTTP مع مجموعة classical وفشل تأكيد hybrid. تجمع ملاحظات العمال المتوازيين مرة واحدة. | اختبارات الانحدار الحالية لـurllib/HTTPX وpytest-xdist. |
| Probe، خادم classical | يصدر الوضع الافتراضي JSON لـclassical ويخرج بالرمز 0. يصدر وضع الإنفاذ الملاحظة نفسها ويخرج بالرمز 1. لا ترسل probes الناجحة المتحقق منها أي بايتات HTTP، حتى عند وجود path في URL. | عملية CLI فرعية تتصل بخادم TLS محلي. |
| Probe، اسم مضيف خاطئ، سلسلة غير موثوقة، خادم لا يدعم إلا TLS-1.2 | يبلغ الاسم الخاطئ والسلسلة غير الموثوقة عن `certificate_verification`. ويبلغ اختلاف إصدار TLS عن `tls_handshake`. ويخرج الإنفاذ بالرمز 2. | شهادات محلية ومصافحات TLS حقيقية وفحص ملف metrics. |
| Probe، رفض اتصال، TLS متوقف، ملف CA مفقود | يبلغ على الترتيب `connection_error` أو `timeout` أو `local_tls_configuration`. تحتوي snapshot على قياس inconclusive واحد ولا قياس إيجابي. | منفذ loopback محجوز أو listener محلي صامت أو ملف CA محلي غائب. |
| Probe، وسائط غير صالحة | يفشل URL غير الصالح أو بيانات الاعتماد فيه أو المنفذ غير الصالح أو timeout غير الموجب أو غير المحدود عددياً أو labels metrics غير الصالحة قبل الاتصال. وتبقى snapshot الموجودة مسبقاً. | محلل CLI مع sentinel للاتصال. |
| Probe، DNS وتحليل URL لـIPv6 ومفسر أقدم | يتحول فشل resolver إلى `dns`. ويمرر URL IPv6 بين أقواس المضيف والمنفذ المتوقعين. ويؤدي تعذر فحص المجموعة إلى `unsupported_runtime`. | بدائل resolver والاتصال لاختبارات حتمية. كما يختبر Python 3.12 فحص القدرة الفعلية لبيئة التشغيل. لم تشمل هذه الجولة اتصال IPv6 الشبكي. |
| Collector، دورة حياة المصدر | يتابع الإدخالات الجديدة افتراضياً، ويعيد قراءة الملف عبر `--from-start`، ويعيد ضبط العدادات عند إعادة التشغيل، ويقرأ سجلاً أُنشئ بعد بدء التشغيل، ويستنزف الكتابات المتأخرة للسجل السابق أثناء التدوير. | الملف التنفيذي للإصدار مع ملفات مؤقتة حقيقية وعمليات HTTP scrape. |
| Collector، التحليل وlabels | ينتج تقسيم تدفق بايتات ممثل عند كل حد ممكن المجاميع نفسها. يُقبل سجل من 512 byte، ويزيد سجل من 513 byte عداد invalid مرة واحدة، ثم يُحتسب السطر الصحيح التالي. تبقى القيم المجهولة في series واحدة. | اختبارات Rust الوحدوية، بما فيها السجلات المشوهة وUTF-8 غير الصالح. |
| Collector، NGINX مباشر | ينتج كل إعداد سجل في NGINX (unbuffered وbuffered) عدّاً قدره 1 hybrid request و99 classical. يستخدم 98 من طلبات classical مقبس TLS نفسه. يُفحص العدد بعد flush بينما لا يزال NGINX يعمل. ويضيف طلب HTTP عادي واتصال handshake فقط صفراً من السجلات في هذا الإعداد. | NGINX وOpenSSL وعميل HTTPS بالمكتبة القياسية وHTTP scrape للملف التنفيذي المرفق. |
| قواعد التنبيه | تظل حصة classical البالغة 5% بالضبط دون شرط الإطلاق. وقد يؤدي المرور الذي يفتقد المجموعة فقط إلى تنبيه الأدلة. تُطلق تنبيهات السجل غير الصالح وتتعافى. وتغطي الفحوص السابقة المرور الخامل وفشل scrape وsnapshots القديمة وحالات regression. | مجموعتا قواعد Prometheus باستخدام سلاسل زمنية synthetic في `promtool`. |

## التحقق من إنفاذ نقطة النهاية

للملفين الاختياريين في NGINX مجموعة تكامل منفصلة على loopback. مع شهادتي RSA وECDSA P-256، تفاوض عميل لا يقدم إلا hybrid وعميل يرسل في البداية مشاركة مفتاح classical مع إعلانه hybrid على X25519MLKEM768. كما خدم الملف المفضل عميلي TLS 1.3 classical فقط وTLS 1.2 على listener الاختبار. ورفض الملف المطلوب كليهما قبل وصول أي طلب HTTP إلى المعالج. راجع [دليل السياسة](nginx/README.md) للتوافق وخطة الإطلاق.

```sh
python3.15 nginx/test_policies.py --nginx /usr/sbin/nginx
```

## التحقق من drift على القرص وفي وقت التشغيل

شغّل `python nginx/test_drift.py --nginx /usr/sbin/nginx` في بيئة تضم wheel المثبتة وPython واعياً بالمجموعات. يبدأ الاختبار بنقطة نهاية مطلوبة، ويعدّل policy المضمّنة لتفضيل hybrid، ويعيد التحميل، ثم يعيد الملف الصارم قبل إعادة التحميل، ويفحص كل تركيب لنتائج القرص ووقت التشغيل. كما يفحص baseline مفضلاً، وأدلة غير قابلة للقراءة أو غير صالحة، وحالة الشهادة غير الموثوقة، وmetrics المصدرة لكل بُعد. [تفسير النتائج](nginx/DRIFT.md)

## التحقق محلياً من تسليم Slack

يستخدم [اختبار دخان تكامل Slack](monitoring/slack/README.md#verify-locally) مستقبِل Slack الأصلي في Alertmanager وبديلاً loopback للـwebhook. يتوقع الاختبار أربعة إشعارات Slack بحالة firing وأربعة بحالة resolved، فضلاً عن تسليم منفصل إلى receiver موجود مسبقاً. يصل تنبيه التحكم غير المرتبط إلى receiver القائم وحده.

## تشغيل مجموعات الاختبار

فك الإصدار وابدأ من مجلد `pytest-pqtls`. تفترض الأوامر التالية POSIX shell وPython 3.15+ يدعم hybrid ومرتبطاً بـOpenSSL 3.5+. قد يتطلب تثبيت تبعيات الاختبار اتصالاً بالشبكة. تستخدم اختبارات التحقق من TLS loopback.

```sh
python3.15 -m venv .venv
. .venv/bin/activate
python -m pip install './dist/pytest_pqtls-0.8.0-py3-none-any.whl[test]'
python -m pytest -q -n 2 tests examples
```

لاختبار مفسر تطبيق أقدم، ثبّت wheel نفسها مع تبعيات الاختبار في بيئة Python 3.12 منفصلة. شغّل pytest باستخدام `--pqtls-python=/absolute/path/to/the/3.15/python`. يظل العميل على Python 3.12 ومكدس TLS الخاص به. وتتطلب حالات hybrid الإيجابية مكتبة TLS تدعم hybrid.

```sh
cargo test --manifest-path collector/Cargo.toml --locked --offline
python3 collector/tests/smoke.py bin/linux-x86_64/pqtls-collector --nginx /usr/sbin/nginx
promtool test rules monitoring/pqtls.rules.test.yml
promtool test rules collector/examples/pqtls-live.rules.test.yml
```

تحتاج أداة smoke إلى مضيف يدعم loopback وواجهة OpenSSL النصية وبناء NGINX HTTP SSL يدعم المجموعة الهجينة. احذف `--nginx` لتشغيل سيناريوهات متابعة الملف. لمعمارية Unix أخرى، ابنِ من المصدر عبر `cargo build --manifest-path collector/Cargo.toml --release --locked --offline` واستخدم `collector/target/release/pqtls-collector` كملف تنفيذي.

## نطاق التحقق

تغطي مجموعة Python أيضاً ميزانيات retry والاحتفاظ بالأدلة ومخرجات stream وbatch والقبول المعاملي للطابور وهوية الحدث والاستعادة بعد restart ومهل الوظائف. وتختبر مجموعة الملف التنفيذي للـcollector حدّ retry القابل للضبط للمصدر. راجع [دليل التنفيذ](execution/README.md).

شُغّلت النسخة على Linux x86-64 وPython 3.15.2 وPython 3.12.16 مع helper منفصل 3.15.2 وOpenSSL 3.5.9 وNGINX 1.26.3 وRust 1.85.1 وpromtool 2.53.3. تتحقق المجموعات من السلوك بهذه الإعدادات. يتطلب معدل إنتاجية الإنتاج وعبء التسجيل ومرور HTTP/2 أو HTTP/3 ونقاط إنهاء TLS الأخرى قياسات منفصلة.
