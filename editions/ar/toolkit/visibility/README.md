<!-- RTL: النص العربي يُعرض باتجاه اليمين إلى اليسار؛ تبقى الروابط والمعرّفات التقنية كما هي. -->
# لوحة المعلومات وتقارير النشر

## لوحة Grafana مباشرة

على مضيف Linux مثبت عليه Docker Compose وPython 3، شغّل `sh visibility/start.sh` من toolkit المستخرج. سجّل الدخول باسم `admin` باستخدام كلمة المرور الأولية في `visibility/.env`. افتح **TLS migration evidence** عند `http://127.0.0.1:3000/d/pqtls-overview`. يهيّئ script البدء Grafana وPrometheus ومصدّر textfile على loopback. أبق ملف البيئة خاصاً. تحتفظ وحدات التخزين الدائمة ببيانات Grafana وPrometheus. أوقف المجموعة عبر `docker compose stop` في مجلد visibility.

ابدأ collector بلغة Rust على المضيف نفسه بجوار NGINX. عنوان scrape الافتراضي هو `127.0.0.1:9469`. عيّن labels الخدمة والبيئة في `visibility/prometheus/collectors.json` والفحوص المتوقعة في `visibility/prometheus/expected.rules.yml`. أرسل snapshots الخاصة بـfixture وendpoint وdrift إلى ملفات `.prom` منفصلة في `visibility/snapshots/`، أو عيّن `PQTLS_SNAPSHOT_DIR` إلى مجلد موجود وقابل للقراءة قبل البدء. استخدم الخدمة والبيئة نفسيهما عند إنشاء snapshots. أعد تشغيل Prometheus بعد تعديل rules. مثال inventory هو uploads-api/staging.

تغطي لوحة المعلومات ملاحظات fixture وendpoint وdrift على القرص وفي وقت التشغيل وعمر evidence والمرور المباشر وحصة classical وصحة المصدر وscrape والفحوص المتوقعة المفقودة. تحتاج اللوحات إلى evidence من المصادر المضبوطة. في Grafana موجودة، استورد `grafana/dashboards/pqtls.json` من هذا المجلد، وهيئ مصدر Prometheus بـUID `pqtls-prom`، وادمج scrape jobs وinventory rules في Prometheus لديك. تفترض عناوين loopback في إعداد compose المرفق استخدام Linux host networking.

## ملفا HTML وPDF لكل عملية نشر

ثبّت wheel مع reports extra، الذي يتضمن ReportLab. اجمع الملفات التالية من عملية النشر نفسها في مجلد evidence جديد. حافظ على رموز خروج العمليات الأصلية حتى عند فشل الفحوص. يمكن حذف كل المصادر الاختيارية؛ وسيظهر المحذوف منها في التقريرين.

| المصدر | ملفات الإدخال |
|---|---|
| Fixture | `fixture.prom` من pytest و`fixture.exit` الذي يحتوي رمز خروج pytest |
| Endpoint probe | `probe.prom` و`probe.exit`؛ و`probe.json` اختياري من stdout |
| Drift check | `drift.prom` و`drift.exit`؛ و`drift.json` اختياري من stdout |
| Collector | `collector.prom` من scrape ناجح واحد للـcollector المقصود و`collector.time` الذي يحتوي وقت الالتقاط بوحدات Unix seconds |

```sh
python -m pip install 'dist/pytest_pqtls-0.8.0-py3-none-any.whl[reports]'
pqtls-report --service uploads-api --environment staging --deployment release-42 \
  --artifacts ./evidence --output ./reports/release-42
```

افتح `report.html` في متصفح أو شارك `report.pdf` أو افحص `report.json`. يجب أن يكون مجلد output جديداً. قد يعرض التقرير المكتمل evidence مفقوداً أو قديماً أو غير مكتمل. تصف حالة أمر التقرير إنشاء artifacts؛ أما حالات الفحوص الأصلية فتحدد سياسة pipeline. freshness window الافتراضية 1,800 ثانية. استخدم `--max-age` لتغييرها و`--since` لطلب evidence جُمع بعد وقت نشر معين. تغطي أعداد collector عمر العملية الحالية؛ استخدم لوحات Grafana ذات النافذة الزمنية لرؤية تغير المرور.

لـGitLab، عيّن `PQTLS_REPORTS=1` في job ترث القالب `.pqtls-check` وثبّت reports extra في صورة runner. تكتب job ملفات HTML وPDF وJSON ضمن artifacts المحتفظ بها تحت `pqtls-result/`. عيّن `PQTLS_EXTRA_EVIDENCE` إلى مجلد artifacts لوظائف fixture وdrift وcollector الموثوقة التابعة لعملية النشر نفسها. تحصل job على evidence الخاص بـendpoint بنفسها. لا ترسل القوالب والتقارير المثال رسائل إلى workspace خارجي.
