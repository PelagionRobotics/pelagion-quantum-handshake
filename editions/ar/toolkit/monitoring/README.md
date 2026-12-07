<!-- RTL: النص العربي يُعرض باتجاه اليمين إلى اليسار؛ تبقى الروابط والمعرّفات التقنية كما هي. -->
# مراقبة الانتقال إلى TLS

تنفذ الحزمة فحصاً لمرة واحدة بعد النشر أو تصدر أدلة جُمعت في تشغيل pytest قائم. للمصدرين تسميتا `check` مختلفتان. ينشر كل منهما snapshot لخدمة وبيئة ثابتتين. ولا تحتاج عمليات التطبيق إلى agent مراقبة أو SDK.

## تجربته على خدمة HTTPS منشورة

شغّل من البيئة التي تحتوي wheel المثبتة وPython 3.15+ المرتبط بـOpenSSL 3.5+ الداعم لـhybrid. استبدل URL المثال بخدمتك. قدم `--ca-file` لجذر ثقة خاص.

```sh
pqtls-check https://uploads.example.com \
  --service uploads-api --environment staging --metrics-file uploads.prom
```

ينفذ الأمر مصافحة TLS 1.3 واحدة، ويتحقق من سلسلة الشهادة واسم المضيف، ويطبع JSON يتضمن المجموعة المتفاوض عليها والمدة ورمز سبب محدوداً. ولا يرسل طلب HTTP. النتيجة النموذجية لـclassical هي `{"result":"classical","reason":"negotiated","group":"x25519","duration_seconds":0.031}`. تنتج إخفاقات DNS والمهلة والشهادة غير الصالحة وإخفاق TLS وبيئة التشغيل المحلية غير المناسبة رموز أسباب منفصلة ونتيجة `inconclusive`. كما تنتج نقطة النهاية التي لا تدعم إلا TLS-1.2 مصافحة TLS 1.3 غير حاسمة. يعرض probe مجموعة hybrid واحدة، X25519MLKEM768، إلى جانب ثلاث مجموعات classical. وتصف النتيجة المجموعة المختارة عبر مسار الاختبار، بما في ذلك أي نقطة إنهاء TLS.

افتراضياً، تعيد كل النتائج المبلّغ عنها بنجاح رمز الخروج 0. أضف `--require-hybrid` لإرجاع 1 لنتيجة classical أو 2 لنتيجة inconclusive. ولا تزال أخطاء الإدخال والإخراج تفشل الأمر. يُكتب ملف metrics قبل الخروج بسبب policy، لذلك يمكن لـCI نشر أدلة فحص فاشل.

### تفسير مخرجات probe

| نتيجة JSON والسبب | المعنى والفحص التالي |
| --- | --- |
| `hybrid / negotiated` | تفاوض probe على X25519MLKEM768. اقرأ `group` لمعرفة القيمة. |
| `classical / negotiated` | اختارت نقطة النهاية وprobe مجموعة classical معروضة. افحص سياسة المجموعات عند نقطة الإنهاء التي وصل إليها هذا probe. |
| `inconclusive / certificate_verification` | افحص سلسلة الثقة واسم المضيف في URL. |
| `inconclusive / tls_handshake` | فشل التفاوض. نقطة النهاية التي لا تدعم إلا TLS-1.2 سبب يمكن إعادة إنتاجه. |
| `inconclusive / dns` أو `connection_error` أو `timeout` | افحص حل الأسماء وإمكانية الوصول واستجابة المصافحة من مضيف probe. |
| `inconclusive / unsupported_runtime` أو `local_tls_configuration` أو `unrecognized_group` | افحص مفسر probe وملف CA ودعم المجموعة والمجموعة المبلغ عنها إذا توفرت. |

قد ينتج الخروج غير الصفري مع `--require-hybrid` نتيجة JSON كاملة وsnapshot. أما argument غير الصالح لسطر الأوامر فيخرج بالرمز 2 قبل جمع evidence. لا تنشر إلا snapshot كتبها الاستدعاء الحالي. راجع [دليل التحقق](../TESTING.md) لأوامر إعادة الإنتاج والنتائج المتوقعة.

## تصدير فحص pytest القائم

```sh
python -m pytest examples/test_upload.py \
  --pqtls-metrics-file client.prom \
  --pqtls-service upload-worker --pqtls-environment staging
```

يظل بإمكان `--pqtls-python` الإشارة إلى مفسر helper منفصل قادر. ومن دون `--pqtls-metrics-file` لا يصدر pytest بيانات telemetry. وبوجوده، لا يكتب snapshot النهائية إلا controller، متضمنة الأعداد من عمال xdist. اختر اختبارات التكامل التي تمثل عبء العمل. وستصدر اختبارات prototype المتعمدة الخاصة بالرجوع وفشل الثقة تلك الملاحظات إذا أُدرجت. يظل رمز خروج pytest محكوماً بتأكيدات الاختبارات. وقد يفشل تأكيد تطبيق غير مرتبط حتى مع نجاح hybrid للمصافحة.

## Metrics

| Metric | معنى العينة |
| --- | --- |
| `pqtls_last_run_observations{service,environment,check,result}` | Gauge يعد الملاحظات في التشغيل الأخير. النتيجة hybrid أو classical أو inconclusive. ينتج فحص endpoint ملاحظة واحدة. وفي fixture ينتج الاتصال المكتمل الحامل للطلب ملاحظة واحدة. تدخل إخفاقات المصافحة وfixtures بلا دليل ضمن inconclusive. وقد يبلغ تشغيل مختلط عن نتائج متعددة. |
| `pqtls_last_run_timestamp_seconds{service,environment,check}` | وقت الإكمال بوحدات Unix. استخدم هذا gauge للتمييز بين فحص اكتمل حديثاً وsnapshot قديمة ما زالت قيد scrape. |
| `pqtls_last_run_duration_seconds{service,environment,check}` | مدة فحص endpoint بما فيها إنشاء الاتصال، أو مدة جلسة pytest للـfixture. |

تكون `check` إما `deployed_endpoint` أو `client_fixture`. أبق producer واحداً وهدفاً واحداً لكل هوية service/environment/check. استخدم أسماء service ثابتة منفصلة لنقاط النهاية المراقبة كل على حدة. تُحذف أسماء المضيفين وURLs ومعرّفات pipeline وcommits والمستخدمون ورسائل الخطأ الخام من labels الخاصة بـmetrics. احتفظ بالتشخيص التفصيلي في artifact مهمة JSON. تمثل هذه العينات فحوصاً اصطناعية ومرور اختبارات. يتطلب تبني hybrid الفعلي لدى المستخدمين قياسات مرور منفصلة من نقطة إنهاء TLS.

## مراقبة drift

لتنبيهات مستقلة عن policy على القرص ووقت التشغيل، ثبّت [فحص drift الاختياري](../nginx/DRIFT.md). سجّل الفحوص المتوقعة ضمن الهوية الثابتة `policy_drift` لتنبيهات غياب التشغيل.

## الربط مع Prometheus وAlertmanager

لتوجيه تنبيهات toolkit إلى قناة وتلقي إشعارات التعافي، اتبع [إعداد Slack الاختياري](slack/README.md).

**Runner دائم.** إذا كان Node Exporter يعمل على المضيف، فعيّن مسار metrics إلى ملف `.prom` فريد في مجلد textfile collector المضبوط لديه. يستبدل tool الملف بصورة ذرية. استخدم مساراً منفصلاً لكل خدمة وبيئة وفحص. في نظام ملفات مشترك، نظّم الكتابة تسلسلياً لكل هوية.

**Runner CI مؤقت.** يستطيع [قالب GitLab](../ci/gitlab-pqtls.yml) المرفق نشر كل نتيجة إلى Prometheus Pushgateway عبر HTTPS PUT. ومن دون `PQTLS_PUSHGATEWAY` يحتفظ بآثار CI المحلية فقط. اضبط وصول runner إلى gateway وجذور الثقة. اضبط Prometheus ليسحب من gateway، ثم حمّل ملفات القواعد أدناه. يستطيع فريق المنصة وضع wheel المثبتة وبيئة Python وcurl في صورة CI مشتركة. مثال job بعد تضمين القالب:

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

صرّح بالمرحلة `verify` بين نشر staging والترقية. تصدر job النشر `DEPLOYED_URL` باستخدام تقرير dotenv. مرر URL الـgateway عبر إعداد المنصة. فعّل gate باستخدام `PQTLS_ENFORCE=1` عند الاقتضاء. حافظ على ثبات مسار شبكة runner والمصادقة بين التشغيلات. عند إيقاف الخدمة، أزل قاعدة inventory القديمة ومجموعة gateway أو ملف textfile.

حمّل [pqtls.rules.yml](pqtls.rules.yml) عبر `rule_files` في Prometheus. للفحوص المجدولة، انسخ [expected.example.yml](expected.example.yml) وسجّل هويات الخدمة/البيئة/الفحص التي تتوقعها فعلاً. اربط Prometheus بـAlertmanager القائم ووجّه التنبيهات وفق `severity` و`service`.

| التنبيه | المحفز وإجراء المشغل |
| --- | --- |
| `PQTLSHybridRegression` | High. رصد فحص حديث تبادلاً classical بعد تشغيل hybrid-only مسجل للهوية نفسها خلال آخر 24 ساعة. افحص النشر وإعداد TLS الخاص به. |
| `PQTLSClassicalObserved` | Warning. رأى فحص حديث تبادلاً classical دون baseline موثوقة حديثة. راجع تغطية الانتقال. يُحجب هذا التنبيه ما دام تنبيه regression سارياً. |
| `PQTLSCheckInconclusive` | Warning. يتضمن التشغيل الحديث مصافحة فاشلة أو دليلاً مفقوداً. اقرأ JSON الخاصة بـprobe أو فشل pytest لمعرفة السبب. |
| `PQTLSCheckMissing` | Warning. لا توجد عينة للفحص المتوقع أحدث من 30 دقيقة، باستمرار 5 دقائق. ويشمل ذلك فحصاً مسجلاً لم يسبق أن أبلغ. افحص runner والنشر وعمليات scrape. |

تفترض الحدود المرفقة فحصاً دورياً كل 10 دقائق تقريباً. وقد تبقى job تعمل عند النشر فقط هادئة لأيام. لا تسجلها لتنبيهات البيانات المفقودة إلا إذا منحتها cadence منتظمة أيضاً، أو عدّل النوافذ وفق جدولها. تزيل الملاحظات الحديثة الشرط المقابل عند تقييم القاعدة. وقد يفوت جمع snapshots انتقالاً قصيراً بين عمليتي scrape؛ تحفظ آثار CI بصيغة JSON كل تنفيذ.

## التحقق من القواعد

```sh
cd monitoring
promtool check rules pqtls.rules.yml expected.example.yml
promtool test rules pqtls.rules.test.yml
```

تغطي السيناريوهات أول ملاحظة classical وregression المؤكد والتعافي والملاحظة غير الحاسمة وsnapshot قديمة وخدمة لم تبلغ قط. لرسم التغطية الحالية في Grafana، استخدم جدول Prometheus للتعبير `pqtls_last_run_observations{check="deployed_endpoint",result="hybrid"} and on(service,environment,check) pqtls:recent_check`. ولعمر الفحص بالثواني استخدم `time() - pqtls_last_run_timestamp_seconds`.

المراجع: [مقاييس وظائف Prometheus](https://prometheus.io/docs/practices/pushing/)، [قواعد التنبيه](https://prometheus.io/docs/prometheus/latest/configuration/alerting_rules/)، [اختبارات القواعد](https://prometheus.io/docs/prometheus/latest/configuration/unit_testing_rules/).
