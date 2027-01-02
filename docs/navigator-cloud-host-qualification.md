# احراز مستقل میزبان Navigator (فقط توسعه)

## مرز و نسخه واحد

در R84 تغییر محیط موقت GitHub از Azure به AWS سبب توقف امن پیش از درخواست شد؛ این شکست محتوای سایت قوانین نبود. همان DEV58 واحد در PR52 و PR348 باقی است. اصلاح قبلی ابزار احراز/آزمون را قابل انتقال کرد؛ اکنون DEV58 تنها نامزد متوالی است و فقط قابلیت OCR Core و pin تطبیقی Backend به‌روزرسانی شده‌اند. Backend application و نصب فعال تغییر نکرده‌اند. GitHub فقط محل سورس و CI است، نه الزام اجرای Navigator. همه مجوزهای زنده تاریخی و استثناهای Host بازنشسته‌اند. `ACTIVE_APPROVAL` و `ACTIVE_REVISION` همچنان `None` هستند؛ هیچ اجرای زنده یا پروداکشن مجاز نیست.

## یک مسیر مشترک احراز

هم CI و هم محیط Linux اختصاصی/WSL از `scripts/ci/scan_navigator_host.sh` استفاده می‌کنند. ابزار فقط در پوشه شاهد جدید می‌نویسد، sudo/apt update، نصب وابستگی، بارگذاری OCI، تماس با سایت، کلید و Secret ندارد. ابزارهای اسکن و DB رسمی با هش و حد تازگی ۲۴ ساعت احراز می‌شوند. مسیرها صریح هستند، نه `RUNNER_TEMP` یا `GITHUB_WORKSPACE`. احراز شامل Linux x86_64 Debian/Ubuntu یا Fedora 45 بومی، UID/GID غیر root، Docker socket محلی و تطابق kernel، موجودی دقیق بسته‌ها و SBOM قبل/بعد، Python و venv، تمام یافته‌ها از جمله related/ignored و تشخیص drift است. وجود Docker Desktop به تنهایی اثبات احراز نیست؛ Docker Server باید واقعاً با Host Linux منطبق باشد.

### قرارداد واحد DEB/RPM (v2؛ نامزد توسعه)

- هویت نسخه‌دار `shahab-navigator-host-qualification/v2` تنها قرارداد پذیرش جاری است. نام مدیر بسته (`deb` یا `rpm`) و inventory دقیق جزء fingerprint هستند؛ شواهد v1 تاریخی هستند و برای مجوز جدید پذیرفته نمی‌شوند. DEB، نام/نسخه/معماری و وضعیت کامل نصب را کنترل می‌کند. RPM، NEVRA کامل شامل epoch صفر/غیرصفر، version، release، arch و ورودی مستقل gpg-pubkey را کنترل می‌کند؛ install-only kernelهای چند نسخه‌ای قابل تفکیک و تکرار دقیق ممنوع است. Fedora فقط نسخه 45 بازبینی‌شده؛ distro ناشناخته fail-closed. نسخه جاری RPM kernel-core باید با uname و Docker Server منطبق باشد؛ یک OCI rootfs بدون کرنل بومی جایگزین Host نیست.
- snapshot فقط خواندنی از dpkg status یا پشتیبان سازگار SQLite RPM DB با WAL committed، در مسیر شاهد موقت؛ inventory قبل/بعد و SBOM نسخه/معماری/epoch/release دقیق تطبیق داده می‌شوند. تغییر یا mismatch صفر تحمل دارد. مالکیت هر فایل native و چهار binary موتور/CLI/runtime (docker, dockerd, containerd, runc) با NEVRA دقیق و هش ثبت می‌شود. در Fedora نبود یا unowned بودن یکی از چهار مسیر، یا drift مسیر/هش/مالکیت پیش از استفاده مجاز، مردود است. linked findings از همین inventory و گزارش خام بازبینی می‌شوند، نه از یک نتیجه مستقل یا کاهش محدوده. Provider تازه Fedora یا Ubuntu/Debian و سایر providerها و related/ignored همگی مطابق همان گیت الزامی‌اند.
- CI روی Ubuntu، آزمون رگرسیون DEB/RPM و SDK را ادامه می‌دهد. شغل مستقل Fedora RPM یک تصویر پایه رسمی با digest ثابت را **فقط برای probe سازگاری** query می‌کند، با SQLite snapshot و Syft، NEVRA مستقل را تطبیق می‌دهد و رد OCI به عنوان Host بومی را احراز می‌کند. این آزمون، ماشین Fedora واقعی، اسکن کامل کرنل/daemon/Backend/venv، Docker local gate، C02 یا مجوز زنده را فراهم نمی‌کند. تصویر Worker DEV58 و pin قبلی تغییری ندارند.
- [شاهد مقایسه مستقل و تصمیم پیشنهادی](https://github.com/Brotherlouiee/shahab-phase2-recovery/blob/mission/g68-g74-profile-lifecycle/reports/G68-G74/MINIMAL_NATIVE_HOST_DECISION_20270102_FA.md) نشان داد Fedora به‌روزشده برای نامزد میزبان اختصاصی امیدوارکننده است؛ نصب VM، انتخاب محیط و پذیرش native بعد از CI و تصویب مالک است. نه نصب موازی، نه تغییر Windows/Ubuntu، نه تضعیف سیاست.

### وابستگی دقیق تصویر Worker به artifact قابل احراز

فهرست به‌روزرسانی Fedora یک URL متغیر است؛ در CI روز ۲ ژانویه بازسازی DEV58 عمداً به دلیل تغییر هش repomd متوقف شد، با آنکه source و Wheel و تصویر آزموده‌شده تغییری نکرده‌اند. گیت ثابت repomd حذف یا تغییر نمی‌کند. آزمون ترکیبی Backend از OCI **همان** اجرای Core 53179104949، artifact 18418150133 و SHA256 ZIP `f8d01eee48479f4475a8d645e81750940096acef074cf96a993d8526c02ae492` استفاده می‌کند؛ پس از تطبیق head/tree/Wheel/هش فایل‌ها/گزارش اسکن و image ID، فقط fixture بدون اختیار منبع اجرا می‌شود. در صورت نبود artifact یا عدم تطابق، آزمون fail-closed است. artifact فعلی تا ۲ ژانویه 18:19 UTC اعتبار نگهداری دارد؛ retention کوتاه **راه‌حل بایگانی دائمی نیست**. نگهداری پایدار artifact دقیق در مقصد خصوصی یا registry مورد تأیید مالک و pin digest قبل از انقضا نیازمند تصمیم جداگانه است؛ هیچ release عمومی یا production publish از CI انجام نمی‌شود. هدف یک تصویر/نسخه واحد است نه rebuild متغیر یا artifact با tag شناور.

### آماده‌سازی محلی بعد از دسترسی و تصویب جایگزینی واحد

از همان checkout و محیط Python نصب‌شده و Wheel دقیق DEV58 استفاده می‌شود، نه نصب موازی. شماره نسخه و hashهای مستقل باید با PR و مرجع واحد منطبق باشند. مثال فراخوانی از Git checkout بک‌اند، با چهار مسیر واقعی بررسی‌شده و شناسه تصویر دقیق:

```bash
bash scripts/ci/scan_navigator_host.sh "$BACKEND_ROOT" "$CORE_ROOT" "$VENV_PYTHON" "$EVIDENCE_DIR" sha256:c4c794264549d1a6f666b58a86d4e22fc3b41471fd88625dfeeef8f79aecbfed
```

پارامتر آخر اختیاری و فقط برای تصویر دقیق DEV58 با SBOM و اسکن مستقل تأییدشده (آزمون‌های Worker در CI جداگانه) (نه tag متغیر) است. این مسیر همان تصویر موجود را با `--pull never --network none` و محدودیت‌های قبلی، بدون انتقال یا اجرای مرورگر روی سایت، برای موجودی RPM/Python و هش باینری بررسی می‌کند. SBOM و اسکن تازه باید دقیقاً با شناسه تصویر منطبق باشند؛ بازسازی با شناسه متفاوت نیازمند بررسی و pin صریح تازه است. کنترل واقعی cgroup، sandbox، gateway و آزمون زنده بعداً روی میزبان واقعی اجرا می‌شود؛ CI Core و fixtureهای پیشین جایگزین این پذیرش نیستند.

پس از PASS کامل Host و Worker، یک هویت اجرای محلی UUID4 ایجاد می‌شود؛ تنها در همان Host و مسیر خصوصی و بازبینی مستقل آن استفاده می‌شود. از checkout تمیز بک‌اند:

```bash
LOCAL_RUN_ID=$("$VENV_PYTHON" -I -B -c 'from uuid import uuid4; print(uuid4().hex)')
SHAHAB_CI_CORE_ROOT="$CORE_ROOT" "$VENV_PYTHON" -I -B scripts/ci/verify_dev54_cloud_live.py "$EVIDENCE_DIR" --local-run-id "$LOCAL_RUN_ID" --prepare-only
```

`prepare-only` فقط شاهد واحد و `host-code-binding.json` را تولید می‌کند. C02، signed envelope، DNS منبع، MCP واقعی، نشست، ثبت پروفایل یا مجوز زنده ایجاد نمی‌کند. مسیر source و wheel/manifest/lock نصب‌شده با validator موجود، کلیدهای کد، digest برنامه Backend، Docker image، باینری Chromium و seccomp بازبینی می‌شوند. خروجی به معنای `eligible_for_review_only` است. اجرای واقعی مستلزم تصمیم تازه مالک، pin شکل دقیق مجوز و محیط احرازشده، C02 کوتاه‌مدت امضاشده و تطابق دوباره تمام شواهد است. شناسه اجرا، head بک‌اند، Host fingerprint، Host و Worker scan digest در assessment امضاشده باید جداگانه و بدون تکرار/ابهام وجود داشته باشند. مجوز قدیمی GitHub در حالت local پذیرفته نمی‌شود؛ relabel محیط hosted هم مردود است. هیچ استثنای تاریخی امنیتی پذیرفته نمی‌شود. مجوز در صورت هر اختلاف، انقضا، یافته امنیتی یا نبود شاهد رد می‌شود، قبل از DNS/تماس منبع. پس از اجرای مجاز، marker غیرمحرمانه مانع استفاده مجدد از همان مسیر خصوصی تا زمان باقی بودن آن است. رسیدهای قبلی local از فایل canonical Host به‌صورت جمعی استخراج نمی‌شوند؛ داوری صرفاً با شناسه نشست همان اجرای مجاز است.

## وضعیت پذیرش

خروجی کنترل‌شده CI و گزارش اسکن به معنای احراز مکان واقعی کاربر نیست؛ وضعیت محیط محلی تا دسترسی و بازبینی کنترل Docker/WSL **BLOCKED** است. این مستند فرمان راه‌اندازی تونل نیست. پیش از هر راه‌اندازی/Restart تونل مرجع جاری `main` پروژه طبق سیاست رسمی باید دوباره خوانده شود و اقدام اولیه را مالک انجام دهد. تولید همچنان مسدود است.
