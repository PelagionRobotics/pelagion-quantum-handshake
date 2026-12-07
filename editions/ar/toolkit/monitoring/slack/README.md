<!-- RTL: النص العربي يُعرض باتجاه اليمين إلى اليسار؛ تبقى الروابط والمعرّفات التقنية كما هي. -->
# إرسال تنبيهات toolkit إلى Slack

فعّل هذا التكامل إذا أراد فريقك رسالة Slack عند إطلاق تنبيه TLS وأخرى عند زواله. يقيّم Prometheus قواعد toolkit، ويجمع Alertmanager إشعاراتها ويرسلها إلى القناة المختارة عبر Slack incoming webhook. يجري تسليم Slack بصورة مستقلة عن مسار طلبات NGINX. ويمكن تشغيل collector وprobe وfixture مع تعطيل Slack.

## ربط قناة

1. فعّل Incoming Webhooks في تطبيق Slack ضمن مساحة عملك. اختر **Add New Webhook to Workspace**، وحدد قناة الوجهة وامنح التطبيق الإذن. يرتبط incoming webhook الحديث بهذه القناة. [إعداد Slack incoming webhook](https://docs.slack.dev/messaging/sending-messages-using-incoming-webhooks/)
2. احفظ URL الكامل للـwebhook كسِرّ واربطه بملف يستطيع Alertmanager قراءته، `/run/secrets/pqtls-slack-webhook`. يجب أن يحتوي الملف على URL فقط. إذا رُبط السر بمكان آخر، غيّر `api_url_file` في receiver. لا تضع URL في Git أو CI artifacts.
3. ادمج [receiver.yml](receiver.yml) في قائمة **receivers** بإعداد Alertmanager الحالي. غيّر اسم القناة المثال ليطابق القناة المصرح بها لذلك webhook. ادمج [route.yml](route.yml) في **route.routes** قبل العناصر الحالية التي قد تستهلك التنبيهات نفسها. الملفان شذرتا قائمة YAML. [إعداد Alertmanager](https://prometheus.io/docs/alerting/latest/configuration/#slack_config)
4. شغّل `amtool check-config /path/to/alertmanager.yml` على الإعداد كاملاً، ثم أعد تحميل Alertmanager بإجراء النشر المعتاد. للتثبيت القائم، افحص أيضاً توجيه labels الخدمة عبر `amtool config routes test --config.file=/path/to/alertmanager.yml alertname=PqTlsLiveLogUnavailable job=pqtls-collector`.
5. حمّل [قواعد fixture وprobe](../pqtls.rules.yml) و/أو [قواعد collector المباشر](../../collector/examples/pqtls-live.rules.yml) إلى Prometheus. تأكد من أن Prometheus يمرر التنبيهات إلى Alertmanager. إذا كان هذا الربط موجوداً، فأعد استخدامه. مثال Prometheus أدنى للخدمات على المضيف نفسه:

   ```yaml
   alerting:
     alertmanagers:
       - static_configs:
           - targets: ["127.0.0.1:9093"]
   ```

للحاويات أو الأجهزة المنفصلة، استخدم عنوان خدمة Alertmanager الذي يمكن لـPrometheus الوصول إليه. تظل silences وقواعد inhibition ونوافذ وقت الإشعار الحالية سارية.

## ما الذي يظهر في Slack

| المصدر | مثال على التنبيه | السياق في الرسالة |
| --- | --- | --- |
| Deployment probe | `PQTLSHybridRegression` | الخدمة والبيئة والفحص وملخص القاعدة |
| pytest fixture مع تفعيل metrics | `PQTLSClassicalObserved` | الخدمة والبيئة والفحص وملخص القاعدة |
| Policy drift | `PQTLSPolicyDrift` | الخدمة والبيئة والفحص والبعد المتأثر (disk أو runtime) |
| NGINX collector المباشر | `PqTlsLiveClassicalShareHigh` | job وinstance عند توفرهما، وملخص القاعدة |

أثناء الحادث يبدأ عنوان الرسالة بـ`FIRING`. وعندما تزول المجموعة يبدأ بـ`RESOLVED`. يعني إشعار resolved أن شرط القاعدة قد زال. لكنه لا يثبت، مثلاً، أن كل عميل يتفاوض الآن على hybrid.

يطابق المسار بادئات أسماء التنبيهات `PQTLS` و`PqTlsLive`. ينتظر 30 seconds للمجموعة الأولية، ويجمع التغييرات اللاحقة كل خمس دقائق، ويذكّر بعد أربع ساعات للتنبيهات المستمرة. يستطيع المشغلون تغيير هذه الإعدادات. وبوجود `continue: true` يمكن لمسارات أشقاء لاحقة مطابقة أن ترسل الإشعار أيضاً. يُتجاوز receiver الأب المخصص كخيار احتياطي فقط حين يطابق child. إذا كان يجب أن تتلقى الوجهة الحالية هذه التنبيهات أيضاً، فاجعلها sibling مطابقاً صريحاً أو أضف إعداد Slack إلى receiver الحالي المناسب. تحقق من تنبيه toolkit ومن تنبيه غير ذي صلة على شجرة التوجيه المدمجة.

للتعطيل، احذف مسار Slack الفرعي وreceiver ثم أعد التحميل. ولتغيير القناة، أنشئ webhook مصرحاً للقناة الجديدة وحدّث السر المركّب وإعداد receiver.

<a name="verify-locally"></a>
## التحقق محلياً

عند توفر Alertmanager وamtool، شغّل الأمر التالي من جذر toolkit المستخرج:

```sh
python3 monitoring/slack/smoke.py --alertmanager alertmanager --amtool amtool
```

يتحقق الاختبار من إعداد مدمج، ويبدأ Alertmanager فعلياً، ويرسل تنبيهات synthetic عبر API، ويفحص payloads لمرفقات Slack التي تسلم إلى خادم HTTP محلي. ويفحص إشعارات firing وresolved للمصادر الأربعة، ويحافظ على وجهة سابقة، ويستبعد تنبيهاً غير ذي صلة من Slack. يقلل الاختبار فواصل التجميع ولا يحتاج إلى بيانات اعتماد Slack. يتطلب التسليم الفعلي إلى Slack webhook القناة ونشراً مفعّلاً.
