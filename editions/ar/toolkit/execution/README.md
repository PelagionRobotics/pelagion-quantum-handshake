<!-- RTL: النص العربي يُعرض باتجاه اليمين إلى اليسار؛ تبقى الروابط والمعرّفات التقنية كما هي. -->
# تشغيل الفحوص عند ورود الأحداث

ثبّت wheel في بيئة Python قادرة على تشغيل probes وفحوص drift. انسخ `runner.example.json` واستبدل origin المثال بآخر تديره، وحدد مسارات baseline التي راجعتها ومسارات NGINX. تُحل المسارات في قائمة arguments للهدف نسبةً إلى المجلد الذي يحتوي registry. يستخدم runner مفسره الخاص للفحوص. يشغّل نوع الهدف `fixture` مجموعة pytest موثوقة بعد تحميل plugin. وجّه arguments إلى اختباراتك وثبّت اعتمادياتها، واضبط `PQTLS_PYTHON` إذا احتجت إلى مفسر helper منفصل. أبق شجرة عمل واختبارات هدف fixture ضمن حدود الثقة نفسها الخاصة بوظيفة CI.

## اختيار وضع التسليم

| الوضع | الإدخال والتنفيذ | المخرجات |
| --- | --- | --- |
| Event trigger | استدع `pqtls-run trigger` من hook بعد deploy أو reload ناجح. يوجّه كل نوع حدث إلى الأهداف المضبوطة له. | نتيجة JSON واحدة لكل هدف. ويمكن لرمز الخروج إيقاف pipeline. |
| Stream | مرر كائناً JSON واحداً لكل سطر إلى `pqtls-run stream`. يبدأ كل حدث مكتمل فوراً. | يفرغ نتيجة لكل هدف بعد معالجة كل حدث ما دام stdin مفتوحاً. |
| Batch | مرر التنسيق نفسه إلى `pqtls-run batch --batch-size 25`. يبدأ التنفيذ عند اكتمال batch أو إغلاق الإدخال. تعمل الأهداف بالتتابع. | كائن JSON لكل batch، والنتائج مجمعة بحسب حدث الإدخال. يفرغ EOF الجزء الأخير غير المكتمل. |
| Queued delivery | أضف `--queue /path/to/checks.sqlite` إلى أي وضع إدخال. تشترك admissions الخاصة بـbatch في transaction. | يؤكد producer بعد commit. ينفذ worker محلي منفصل الفحوص ويحفظ النتائج. |

في pipeline النشر، امنح كل حدث ID ثابتاً من pipeline نفسها. وفي hook إعادة التحميل، أرسل الحدث بعد نجاح reload فقط.

```sh
pqtls-run trigger --config checks.json --type deployment.finished --id "deploy-$CI_PIPELINE_ID"
pqtls-run stream --config checks.json < events.ndjson
pqtls-run batch --batch-size 25 --config checks.json < events.ndjson
```

سطر الإدخال النموذجي `{"id":"reload-42","type":"nginx.reloaded"}`. وفي مثال fixture، يختار الحدث `ci.test` مجموعة الرفع المرفقة عندما يكون registry في مجلد `execution` الأصلي. لا يتضمن الحدث سوى ID ونوعه المسجل. يتحكم المشغلون بنقاط النهاية وarguments والتوجيه من خلال registry. يمكن لخطوة CI أو service hook أو message consumer استدعاء CLI. ويحتاج مستقبل الأحداث المتاح عبر الويب إلى adapter مستقل.

## إعدادات retry

افتراضياً، تنفذ فحوص Python مرة واحدة. عيّن `retries` إلى عدد **المحاولات الإضافية**؛ فالقيمة 2 تسمح بـ3 محاولات إجمالاً. اضبط سياسة runner العامة تحت `retry`، وتجاوز نوع الفحص تحت `check_types`، واختيارياً `retry` لكل هدف. تندمج القواميس بهذا الترتيب. ثم تتجاوز العملية المسماة الإعدادات الفعالة للعملية. وقد تخفض ميزانية لكل سبب العدد الكلي. يحدد `deadline` للهدف مهلة الفحص المُدار كاملاً بما يشمل retries وbackoff (الافتراضي 120 ثانية).

| الحقل | المعنى | الافتراضي |
| --- | --- | --- |
| `retries` | الحد الأقصى للمحاولات الإضافية لكل عملية في وظيفة واحدة | 0 |
| `delay`, `factor`, `cap` | الانتظار الأول بالثواني، ومعامل المضاعفة (1 للتأخير الثابت)، وأقصى انتظار بالثواني | 0.25, 2, 10 |
| `jitter` | كسر من 0 إلى 1. اسحب كل انتظار بالتساوي بين `delay × (1 − jitter)` والتأخير الحالي بعد الحد الأقصى. | 0 |
| `operations` | تجاوز عمليات بعينها. الأسماء المتاحة `probe` و`resolve` و`config` و`hybrid_capable` و`classical_only` و`tls12` و`metrics` و`helper_start`. | Inherit |
| `reason_limits` | عدد المحاولات الإضافية المسموح بها لسبب واحد. استخدم 0 لتعطيل ذلك السبب. الأسباب المدعومة `timeout` و`dns` و`name_resolution` و`connection_error` و`nginx_timeout` و`io_transient` و`helper_timeout` و`helper_busy`. | Operation budget |

مثلاً، يمنح المثال probe الـAPI محاولة retry واحدة كحد أقصى بعد timeout، ويمنح كل الوظائف محاولة DNS واحدة كحد أقصى لسبب `dns` الخاص بـprobe، ويعطل retries لتفريغ إعداد NGINX. يستخدم resolver الخاص بـdrift السبب المنفصل `name_resolution`. وفي تسلسل مختلط من أخطاء عابرة، ينطبق كل حد لكل سبب والحد الإجمالي للعملية.

للأدوات المستقلة، ضع سياسة retry الداخلية في ملف JSON منفصل واستخدم الخيارات العامة أدناه. تندمج الإعدادات الافتراضية من البيئة `PQTLS_RETRY_JSON` مع الملف. ويتجاوز الخيار المستقل `--retries` أعداد retry العامة والخاصة بالعملية، مع بقاء حدود كل سبب. تستخدم الوظائف المُدارة سياسة registry المحلولة.

```sh
pqtls-check https://api.example.test --retry-config retry.json --require-hybrid
pqtls-drift check --baseline approved.json --config /etc/nginx/nginx.conf --retries 0
pytest --pqtls-retry-config retry.json --pqtls-helper-retries 2
```

التفاوض على classical وفشل التحقق من الشهادة ورفض TLS الصريح وdrift المؤكد ملاحظات نهائية للعمليات المعنية. تقتصر retries الخاصة بـhelper على startup. ولا تعيد retries العادية للفحوص تنفيذ assertion في pytest أو طلب التطبيق. قد تعيد استعادة crash تشغيل مجموعة queued كاملة، لذا اختر `--crash-retries 0` للاختبارات ذات الآثار غير القابلة للتكرار. قد يعيد خطأ عابر في كتابة snapshot النشر دون تكرار handshake. تكتب الأوامر المستقلة تحذيرات retry وأخطاء نفاد المحاولات بصيغة JSON على stderr. ويضمّن runner المُدار هذه التشخيصات في النتيجة.

## عمليات الطابور ومعالجة الإخفاق

أنشئ قاعدة البيانات في مجلد قابل للكتابة على تخزين محلي دائم، وشغّل worker على المضيف نفسه. يحفظ producer arguments كل فحص وسياسة retry المحلولة. أبق ملفات CA وbaseline والإعداد المشار إليها متاحة للـworker.

```sh
pqtls-run trigger --config checks.json --type nginx.reloaded --id reload-42 --queue ./checks.sqlite --capacity 500
pqtls-run work --queue ./checks.sqlite --follow --poll 0.5 --crash-retries 1
pqtls-run result --queue ./checks.sqlite --id reload-42
pqtls-run prune --queue ./checks.sqlite --older-than 604800
```

- تقبل قاعدة البيانات producers متزامنين وworker واحداً. تدخل جميع أهداف الحدث الواحد الطابور معاً. ينتج الحدث المتجاوز للسعة `queue_full` والخروج 2. اضبط producers على السعة نفسها وأعد إرسال الحدث المرفوض عند توفر مساحة. السعة الافتراضية 10,000 وظيفة معلقة.
- تعيد ID والنوع نفسيهما `duplicate` ما دام الحدث محفوظاً. ويؤدي نوع متعارض إلى `id_conflict`. تنفذ عمليات inline لكل إدخال، بما في ذلك IDs المتكررة.
- يحفظ worker النتيجة المكتملة قبل إصدارها. إذا انقطع قبل commit للنتيجة، فقد يعيد تنفيذ الوظيفة. يسمح الافتراضي ببداية إضافية واحدة. ويسجل `--crash-retries 0` خطأ صريحاً لوظيفة قوطعت عند الاستعادة. قد يواصل child إنهاء المحاولة إذا قُتلت العملية أثناء الفحص. اعتبر الآثار الخارجية مثل نشر metrics قابلة للتكرار. صُمم هذا الطابور للمعالجة المحلية at-least-once مع استعادة crash محدودة.
- يفرغ `work` الوظائف المعلقة ثم يخرج. ويحد `--limit N` التشغيل، أما `--follow` فينتظر أحداثاً إضافية. يعيد `result` حالة pending أو running أو completed وعدد مرات البدء وأي evidence محفوظ. يصف رمز خروجه نتيجة البحث. اقرأ رمز خروج الوظيفة المحفوظ لمعرفة نتيجة الفحص. يزيل pruning السجلات المكتملة وسجل إزالة التكرار الخاص بها.
- تنتج الأحداث غير الصالحة خطأ يحدد السطر، ثم تستمر المدخلات اللاحقة. وتنتج أخطاء إعداد runner أو التخزين، أو مهلة الوظيفة، أو فشل عملية الفحص أخطاء. يستخدم runner الخروج 2 لفحص غير حاسم أو إخفاق تشغيلي، و1 لمخالفة policy في وضع الإنفاذ، و0 للتنفيذ الناجح. قد يعيد probe في وضع التقرير فقط تحذيراً عن classical مع خروج 0. ويعرض هدف fixture نتيجة pytest ورمز الخروج وسطر الملخص الأخير. تخرج الاختبارات الفاشلة بالرمز 1، وتتحول أخطاء إعداد pytest أو جمع الاختبارات إلى 2. وفي batch أو drain يسود أكبر رمز خروج. يعني خروج producer queued بالرمز 0 تأكيد الإدخال فقط.
- تحمل كل وظيفة probe أو drift مكتملة أدلة TLS متاحة معها، حتى لو فشل نشر snapshot metrics. وقد تقاطع مهلة الوظيفة الصارمة الفحص قبل إصدار أدلة كاملة. قيّد الوصول إلى قاعدة البيانات والسجل بالمشغلين الذين يتعاملون مع تلك الأدلة.

## Collector والتكاملات

تتابع عملية Rust منفصلة سجلات NGINX باستمرار. تتحكم الخيارات `--poll-ms` و`--retry-ms` و`--retry-max-ms` و`--max-retries` في polling واستعادة المصدر لكل collector. الافتراضي poll كل 100 ms وretry ثابت كل 100 ms مع محاولات غير محدودة. تعيد القراءة الناجحة ضبط ميزانية الإخفاقات المتتالية. عيّن حداً أعلى للتأخير إذا أردت exponential backoff محدوداً. عند نفاد المحاولات يتوقف follower، ويُبقي endpoint metrics متاحاً ويبلغ `pqtls_live_log_source_up 0`. أعد تشغيله بعد إصلاح المصدر. تظل السجلات الجزئية والمشوهة خاضعة للمحلل المحدود والعدادات الحالية في collector.

يكشف مثال GitLab Pushgateway عن `PQTLS_PUSH_RETRIES` و`PQTLS_PUSH_RETRY_DELAY` و`PQTLS_PUSH_TIMEOUT` لتسليم curl. يظل Alertmanager مسؤولاً عن تجميع إشعارات Slack وإرسالها. تنطبق إعدادات retry الخاصة بالوظائف على الفحوص. اضبط توقيت الإشعارات في [تكامل Slack](../monitoring/slack/README.md).
