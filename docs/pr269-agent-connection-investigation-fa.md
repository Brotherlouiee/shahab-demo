# گزارش فنی اتصال Agent به MCP بانکی در PR269

## هدف و دامنه

این گزارش جزئیات مسیر اتصال Agent به MCP بانکی را در PR269 ثبت می‌کند: از تنظیم Codex و Runtime تونلی تا Launcher، Backend، نشست خودکار، اختیار خواندن، دریافت پاسخ زنده و تسویه. هدف از آن روشن‌کردن این است که کدام مشکلات واقعاً در اتصال وجود داشتند، کدام‌ها با تغییرات PR رفع شدند و کدام مرز هنوز به قرارداد فعال POST نیاز دارد.

این گزارش بر اساس وضعیت شاخه `feat/adviser-scoped-public-read` و شواهد محلی/CI تهیه شده است. PR269 روی `phase2/integration` باقی می‌ماند و Draft است. Core، Adapter، Bank Profile، Host Authority و کد Launcher در جریان اصلاح اتصال PR269 تغییر داده نشدند.

## خلاصه اجرایی

مسیر قدیمی Tunnel MCP در حالت discovery-only بود و Runtime تونلی دیگری با manifest ثابت اجرا می‌شد. این ترکیب به Agent امکان یک درخواست بانکی نشست‌محور را نمی‌داد. PR269 Backend را به مسیر اجرایی Launcher وصل کرد و Runtime تونلی به Host فاز 2 همان checkout اشاره می‌کند. Backend برای درخواست احرازشده نشست GET را خودکار ایجاد و مدیریت می‌کند؛ Agent خودش ابزار و آرگومان را از فهرست منتشرشده انتخاب می‌کند؛ Backend در پایان نشست را می‌بندد و رسیدها و تسویه را می‌سنجد.

یک خواندن واقعی گردشگری از Backend به Launcher و منبع رسمی رفت و برگشت: Agent ابزار `tourism_services` را انتخاب کرد، پاسخ HTTP 200 با TLS تأییدشده و تازگی `live` دریافت شد و نشست با `GET_ACCOUNTING_PASS` تسویه شد. آزمون زندهٔ پیشین ۲۰ پرسش نیز ۲۰ رسید تکمیل و تسویه‌شده دارد.

POST جداگانه است. در Launcher فعلی `post_actions` خالی است، چون پروفایل‌های فعال Tourism و Saman قرارداد `read_contracts` ندارند. در PR23 قرارداد و شاهد owner-run برای POST گردشگری پیدا شد؛ اما قراردادهای committed در همان بسته Draft هستند و شاهد PR23 می‌گوید ابزار را اپراتور انسانی انتخاب کرده است. این شاهد، فراخوانی POST توسط Agent یا مجوز فعال نشست Backend را اثبات نمی‌کند. برای Saman شاهد/قرارداد POST متناظر در آن گزارش پیدا نشد.

## معماری فعلی

```mermaid
flowchart LR
    A[Codex Agent]
    T[Shahab Launcher MCP]
    H[Phase 2 Tunnel Host<br/>phase2_tunnel_host.py]
    B[Backend API<br/>adviser/public-read]
    P[PolicyReader / AdviserRead<br/>اختیار حساب احرازشده]
    S[SessionV2<br/>ساخت و مدیریت خودکار نشست]
    C[Bank MCP Core + Adapter<br/>از artifact نصب‌شده]
    W[منبع رسمی بانک<br/>HTTPS با TLS]

    A -->|پرسش + tools/list| T
    T <-->|Tunnel channel / request-scoped inventory| H
    H -->|dispatch scoped request| B
    B --> P
    P -->|اختیار جاری و محدود| S
    S -->|ساخت/تمدید/لغو و تسویه| C
    C -->|GET مجاز یا POST دقیقِ دارای قرارداد| W
    W -->|پاسخ زنده| C
    C --> S
    S --> H
    H --> T
    T -->|ابزار و schema نشست| A
    A -->|انتخاب ابزار و آرگومان| T
```

در مسیر GET، چرخه از درخواست Backend آغاز می‌شود. Launcher فقط inventory نشست فعال را می‌بیند؛ inventory خودش مجوز صادر نمی‌کند. Agent ابزار را انتخاب می‌کند و `call_get` تنها در محدوده همان نشست، بانک، schema و بودجه dispatch می‌شود. پایان کار باید از مسیر `close_get` به Backend برگردد تا receiptها کامل و settled باشند.

در مسیر POST، همان زنجیره فقط وقتی action منتشر می‌کند که نشست Backend قرارداد دقیق `read_contracts` را از منبع معتبر بار کرده باشد. ابزار Launcher به‌تنهایی مجوز POST نمی‌دهد. اگر قرارداد فعال بار نشده باشد، `post_actions` خالی می‌ماند و Agent چیزی برای انتخاب ندارد.

## مشکلات اتصال و اصلاح‌ها

### ۱. تنظیم Codex روی discovery-only

**مشاهده:** تنظیم بارشدهٔ `shahab-local` از `--discovery-only` استفاده می‌کرد. در این حالت `list_routes` فقط کشف ابزار را نشان می‌داد و نشست اجرایی یا بانک‌خوانی آغاز نمی‌شد.

**اصلاح:** مسیر Runtime برای `shahab-local` به Host اجرایی فاز 2 متصل شد. FigCraft دست‌نخورده ماند. از همین تونل و channel موجود استفاده شد؛ تونل یا کلید جدید ساخته نشد.

**راستی‌آزمایی:** فهرست Launcher در Runtime متصل، `mode=BACKEND_V2` نشان داد. این به‌تنهایی موفقیت بانک‌خوانی محسوب نشد؛ بعداً خواندن واقعی GET از Agent/Launcher تا منبع بانکی اجرا و پاسخ زنده دریافت شد.

### ۲. Runtime تونلی قدیمی و متکی به manifest ثابت

**مشاهده:** کانال تونل به فرایند قدیمی `unified_local_runtime.py` و manifest نشست قدیمی وصل بود. آن manifest نشست GET مصرف‌نشده نداشت و مسیر `runtimes list` نیز alias محلی مورد انتظار را نشان نمی‌داد. این Runtime نمی‌توانست چرخه نشست خودکار Backend را نمایندگی کند.

**اصلاح:** Host فاز 2 از `scripts/phase2_tunnel_host.py` در همان worktree بالا آمد. مسیر قدیمی کنار گذاشته شد و Runtime تونلی به Host همین شاخه وصل شد. هیچ manifest ثابت برای نشست زنده ساخته نشد.

**راستی‌آزمایی:** healthz و readyz هر دو HTTP 200 شدند؛ درخواست Backend به همان نمونه `AdviserTunnel` رسید که Handlerهای Launcher را میزبانی می‌کرد.

### ۳. درگاه Host با فرایند قدیمی اشغال بود

**مشاهده:** شروع Host جدید روی 8770 با listener قبلی برخورد می‌کرد.

**اصلاح:** فقط PIDهای شناسایی‌شدهٔ همان Host قبلی که درگاه 8770 را اشغال کرده بودند متوقف شدند. پس از آن Host جدید روی 127.0.0.1:8770 شروع شد. هیچ سرویس نامرتبط یا FigCraft تغییر نکرد.

**راستی‌آزمایی:** readiness و health پاسخ 200 دادند و tunnel runtime فرایند جدید را گزارش کرد.

### ۴. تشخیص نادرست executable ویندوز توسط Tunnel MCP

**مشاهده:** ابزار Tunnel MCP مسیر `C:\Tools\tunnel-client\tunnel-client.exe` را executable تشخیص نمی‌داد و `codex status` به timeout می‌رسید. این مانع مربوط به پل مدیریتی Tunnel MCP در نشست بود، نه نبود خود tunnel-client یا نبود مسیر تونل.

**اصلاح/دور زدن امن:** Runtime فعال با ابزار پل موجود و tunnel/channel موجود وصل شد؛ تونل تازه یا کلید جدید ساخته نشد. برای اثبات، به موفقیت محلی `list_routes` اکتفا نشد.

**راستی‌آزمایی:** Agent از Launcher ابزارها را دریافت کرد و درخواست GET واقعی تا سایت رسمی گردشگری رسید.

### ۵. Backend و نشست اجرایی به هم سیم‌کشی نشده بودند

**مشاهده:** `SessionV2` قراردادهای لازم برای ساخت خودکار نشست، کنترل چرخه و تسویه را داشت، اما مسیر درخواست زنده مصرف‌کننده‌ای برای آن برقرار نکرده بود. در نتیجه دریافت لیست ابزارها به‌تنهایی به اجرای نشست Backend منتهی نمی‌شد.

**اصلاح:** کد PR269 همان نمونه `AdviserTunnel` را به Backend endpoint و Launcher متصل می‌کند. Backend از روی درخواست احرازشده و اختیار جاری نشست می‌سازد؛ ورودی Agent اختیار یا scope را ایجاد نمی‌کند. چرخه شامل محدودیت بودجه، تمدید فقط در محدودهٔ اختیار، لغو، بستن و تسویه است.

**راستی‌آزمایی:** درخواست واقعی از API Backend وارد `AdviserTunnel` شد؛ نشست GET به Agent عرضه شد؛ انتخاب ابزار توسط Agent برگشت؛ پاسخ زنده پردازش شد و Backend نشست را با `GET_ACCOUNTING_PASS` بست. یک اجرای ثبت‌شده شامل یک فراخوانی، یک درخواست HTTP و 55,965 بایت پاسخ decodeشده بود.

### ۶. انتخاب ابزار و آرگومان باید واقعاً از Agent بیاید

**مشاهده:** یک مسیر تست می‌تواند به‌اشتباه خودش ابزار را از پیش صدا بزند و چنین چیزی را به‌عنوان انتخاب Agent گزارش کند.

**اصلاح:** `AdviserTunnel.retrieve` تصمیم ابزار را به حلقه MCP واگذار می‌کند. Backend نام ابزار و آرگومان را از فراخوانی Agent می‌گیرد و در همان scope نشست validate می‌کند. برای GET چند ابزار مجاز می‌توانند در inventory همان نشست حضور داشته باشند؛ نام ابزار بیرون از schema یا آرگومان خارج از route رد می‌شود.

**ریزخطای آزمون:** fixture آزمون پل `Route` را بدون `arguments` تعریف کرده بود، ولی قرارداد واقعی `Route` آن فیلد را دارد. `inventory()` هنگام ساخت `accepted_arguments` به AttributeError می‌رسید.

**اصلاح:** fixture موجود با `arguments=()` مطابق نوع واقعی شد. آزمون `test_tunnel_session` سپس سبز شد؛ هیچ رفتار تولیدی برای پنهان‌کردن خطای fixture تضعیف نشد.

### ۷. fallback اعتبارسنجی آرگومان در Runtime کمینه

**مشاهده:** در runtime حداقلی آزمون، `SPECS` موجود نبود و دسترسی مستقیم به آن AttributeError می‌داد. fallback باز هم نباید آرگومان دلخواه را بپذیرد.

**اصلاح:** اگر schema منتشرشدهٔ Runtime موجود است، همان schema با validator بررسی می‌شود. اگر وجود ندارد، فقط آرگومان دقیق route از پیش‌مجاز پذیرفته می‌شود؛ هر اختلافی رد می‌شود.

**راستی‌آزمایی:** آزمون `test_reject_unlisted_arguments`، آزمون‌های scope، آزمون‌های `test_public_read` و `test_mcp_session` موفق شدند.

### ۸. Ruff: قالب tuple و ترتیب import

**مشاهده:** CI ابتدا در `tunnel_session.py` نوشتار unpack تک‌عضوی را به `(route,) = ...` الزام کرد. در اجرای بعدی نیز importهای `math` و `collections.abc` باید مطابق ترتیب Ruff مرتب می‌شدند.

**اصلاح:** هر دو قالب با Ruff هماهنگ شدند. هیچ منطق بانکی یا مجوزی تغییر نکرد.

**راستی‌آزمایی:** Ruff check و format روی فایل‌های تغییرکرده موفق شد و checkهای CI متناظر سبز شدند.

### ۹. mypy: `Task | None` هنگام بستن نشست

**مشاهده:** `read.task` اختیاری است. با وجود بررسی قبلی `match()`, mypy نوع آن را در فراخوانی `asyncio.shield` به‌طور قطعی non-null نمی‌دانست.

**اصلاح:** Task در نقطهٔ استفاده به متغیر محلی گرفته و `None` صریحاً رد/مدیریت شد. در مسیر POST نیز پیش از await همین guard وجود دارد. هیچ force-cast یا خاموش‌کردن mypy اضافه نشد.

**راستی‌آزمایی:** mypy check مربوط به Backend در CI نهایی سبز شد. اجرای سراسری mypy روی Windows به چند نماد POSIX در `local_ssh.py` گیر می‌دهد؛ این خطاها محیط‌وابسته‌اند و در runner لینوکس CI رخ ندادند.

### ۱۰. Host timestamp با timezone قدیمی

**مشاهده:** Ruff در `scripts/phase2_tunnel_host.py` استفاده از `datetime.now(timezone.utc)` را به alias `datetime.UTC` ترجیح می‌داد.

**اصلاح:** import و timestamp به `UTC` منتقل شد. معنای زمان عوض نشد.

### ۱۱. مرز POST و قراردادهای دستی Tourism

**مشاهده در Launcher زنده:** `post_actions` برابر `[]` بود. کد `call_post` در Backend و Launcher وجود دارد، اما نشست فقط قراردادی را منتشر می‌کند که از profile/policy معتبر و جاری آمده باشد.

**یافتهٔ PR23:** در `E:\shahab-mcp\live-pr23-final\mcp core\reports\POST-READ-UNIFIED\owner\tourism\bank.json` مسیر `branches` به `public_search` وصل است. `policy.json` کاندید، دو GET و سپس POST به صفحهٔ عمومی شعب Tourism را توصیف می‌کند. گزارش owner-run می‌گوید ۲ GET و ۱ POST با HTTP 200 و ۲۰ رکورد دیده شده است.

**حدود شاهد:** فایل `OWNER_LOCAL_LIVE_EVIDENCE.json` در PR23 می‌گوید ابزار `tourism_branches` را اپراتور انسانی پس از `tools/list` انتخاب کرد، نه Agent. اجرا از نظر فنی `PENDING_OWNER_REVIEW` است. فایل‌های committed `policy.json`, `plan.json`, `approval.json` در owner bundle هم DRAFT و فاقد `approval_ref` هستند. بنابراین این شاهد شکل قرارداد و موفقیت دستی Tourism را نشان می‌دهد، ولی مرجع فعال مجوز نشست Backend نیست.

**Saman:** در PR23 و دایرکتوری `POST-READ-UNIFIED/owner`، شاهد یا قرارداد POST متناظر Saman پیدا نشد. گزارش مربوط به اجرای دستی گردشگری است، نه هر دو بانک.

**اقدام انجام‌شده:** هیچ قرارداد DRAFT به پروفایل فعال کپی نشد و هیچ مجوز یا payloadی ساخته نشد. این محافظت ضروری است تا POST بدون قرارداد معتبر، از مسیر Backend یا Host Authority عبور نکند.

## راستی‌آزمایی زندهٔ GET

یک اجرای ثبت‌شدهٔ واقعی از Backend و Tunnel/Launcher به سایت Tourism انجام شد:

| مورد | نتیجه |
|---|---|
| بانک | Tourism |
| ابزار انتخاب‌شده توسط Agent | `tourism_services` |
| TLS | تأییدشده |
| freshness | `live` |
| HTTP | 200 |
| تعداد فراخوانی MCP | 1 |
| درخواست HTTP | 1 |
| بایت decodeشده | 55,965 |
| تسویهٔ Backend | `GET_ACCOUNTING_PASS` |

اجرای قبلی ۲۰ پرسش، ۲۰ رسید کامل و تسویه‌شده ثبت کرده است: در مجموع ۲۴ tool call و ۲۴ درخواست HTTP. نام ابزارهای تک‌تک پرسش‌ها در receipt خام persist نشده؛ بنابراین نباید آن اجرای قبلی را به‌عنوان فهرست دقیق انتخاب ابزارهای هر سؤال معرفی کرد.

## CI و تغییرات کامیت‌شده

اصلاح‌های مربوط به اتصال و کیفیت در همان شاخهٔ PR269 کامیت شدند:

- `16ffd52` پیاده‌سازی اتصال نشست Backend و مسیر GET/POST محدود.
- `ca1f2ff` اعتبارسنجی fail-closed آرگومان‌هایی که schema runtime برایشان نیست.
- `8a27231` قالب‌بندی اصلاح fallback schema.
- `202ce14` اصلاح Ruff/mypy در تسویهٔ TunnelSession.
- `576b76e` اصلاح lint در TunnelSession و Host timestamp.
- `9d01867` تکمیل fixture آزمون پل با فیلد واقعی Route.

روی HEAD `9d01867` checkهای GitHub Actions زیر سبز شدند: Quality gates، Adviser read boundaries، Security SAST/SCA/secret، frontend baseline و container build smoke. آزمون‌های `test_public_read` و `test_mcp_session` محلی 46/46 موفق شدند؛ آزمون پل `test_tunnel_session` نیز موفق شد.

## وضعیت باقی‌مانده

اتصال واقعی GET Agent → Tunnel → Launcher → Backend → بانک گردشگری اثبات شده است. POST دستی Tourism در شواهد PR23 ثبت شده، اما انتخاب توسط Agent نبوده و قرارداد committed آن Draft است. قرارداد/شاهد Saman در همان گزارش وجود ندارد. تا وقتی قرارداد دقیق هر POST در منبع فعال و معتبر نشست Backend در دسترس نباشد، Launcher آن action را منتشر نمی‌کند و این گزارش ادعای POST زنده از Agent نمی‌کند.

PR269 همچنان Draft و ادغام‌نشده است.

## ضمیمهٔ جزئیات رخدادها و مسیر تشخیص

### واژه‌های وضعیت در این گزارش

| عبارت | معنی دقیق |
|---|---|
| discovery | کشف نام ابزارها و schema؛ به‌خودی‌خود نشست یا درخواست بانک نیست. |
| نشست Backend | scope محدود درخواست که Backend با هویت/اختیار معتبر می‌سازد و lifecycle آن را کنترل می‌کند. |
| action منتشرشده | اقدام مشخصی که Launcher از inventory نشست فعال دریافت کرده؛ وجود یک ابزار در MCP به معنای مجازبودن همهٔ عملیات آن نیست. |
| اجرای زنده | درخواست واقعاً از مسیر runtime اجرا شده و به منبع بانکی رسیده؛ fixture، replay یا پاسخ مصنوعی در این معنا زنده نیست. |
| receipt تسویه‌شده | نتیجه‌ای که Backend پس از اتمام کار worker، شمارنده‌ها و بستن نشست آن را تأیید کرده است. |

### تفکیک لایه‌ها و این‌که خطا کجا بود

| لایه | مسئولیت | وضعیت مشاهده‌شده | کاری که انجام شد |
|---|---|---|---|
| Codex config | انتخاب command و آرگومان‌های MCP server برای `shahab-local` | command حالت discovery-only داشت | مسیر اجرایی tunnel/Host فاز 2 برای همین server بار شد. |
| tunnel-client | حمل پیام میان Tunnel و tunnel ID موجود | tunnel/channel قدیمی زنده بود، ولی target قدیمی را اجرا می‌کرد | از target/channel موجود برای Host جدید استفاده شد؛ tunnel و secret جدید ساخته نشد. |
| Host/Runtime محلی | اجرای MCP server و عبور درخواست به Backend | `unified_local_runtime.py` به manifest ثابت وابسته بود | Host فاز 2 از `phase2_tunnel_host.py` به‌عنوان runtime اجرایی بالا آمد. |
| Tunnel MCP tooling | عملیات مدیریت runtime و executable محلی | مسیر exe ویندوزی درست تشخیص داده نمی‌شد؛ `codex status` timeout می‌شد | از خود ابزار مدیریتی به‌عنوان تنها معیار موفقیت استفاده نشد؛ مسیر live از تونل موجود تا MCP ثابت شد. |
| Launcher | فهرست‌کردن GET session/POST action و dispatch درخواست انتخابی | ابتدا فقط discovery دیده می‌شد؛ پس از اتصال، `BACKEND_V2` اعلام شد | همان نمونه `AdviserTunnel` به Host و Backend متصل شد. |
| Backend API | تعیین هویت، خواندن اختیار، آغاز درخواست و ثبت پایان | مسیر اجرایی `SessionV2` فراخوانی تولیدی نداشت | اتصال نشست به مسیر درخواست Adviser در PR269 پیاده شد. |
| Policy/Host Authority | تعیین اختیار مستقل از ورودی Agent | اختیار نمی‌تواند از prompt یا آرگومان Agent ساخته شود | کنترل موجود حفظ شد؛ هیچ سیاست یا نقش مصنوعی ساخته نشد. |
| Bank MCP/Core/Adapter | اجرای route منبع رسمی با قرارداد و محدودیت مربوط | برای GET مسیر اجرا وجود داشت؛ POST فعال به قرارداد profile نیاز داشت | این اجزا تغییر داده نشدند. |
| بانک | پاسخ نهایی HTTP و محتوای عمومی | GET گردشگری واقعاً پاسخ زنده داد | HTTP 200، TLS verified، freshness live ثبت شد. |

این تفکیک دلیل دو نتیجهٔ متفاوت است: GET از مسیر کامل قابل اجرا شد؛ POST در سطح کد handler دارد، اما تا وقتی نشست Backend یک قرارداد دقیق POST را نگیرد، inventory آن خالی است.

## ترتیب زمانی تشخیص و رفع

### مرحلهٔ A: موجودبودن تونل، ولی Runtime اشتباه

1. در محیط محلی tunnel-client و channel `main` فرایند فعال گزارش می‌کردند.
2. بررسی Runtime نشان داد فرایند فعال، `unified_local_runtime.py` را با manifest قدیمی `mixed.json` اجرا می‌کرد.
3. آن manifest نشست ثابت/قدیمی داشت و GET مصرف‌نشده‌ای برای درخواست فعلی موجود نبود؛ این مدل با نشست خودکار Backend هم‌ارز نیست.
4. `runtimes list` هم alias محلی مورد انتظار برای راه‌اندازی تازه را نشان نمی‌داد.
5. نتیجه: «تونل زنده است» فقط وجود transport را ثابت می‌کرد، نه اتصال Agent به اجرای زندهٔ Backend.
6. Host تازهٔ فاز 2 در همان checkout به کار گرفته شد و target موجود به آن وصل شد. مسیر قدیمی از اجرای موردنظر خارج شد.

### مرحلهٔ B: مانع محلی درگاه Host

1. Host جدید می‌بایست روی `127.0.0.1:8770` گوش کند.
2. bind به پورت به‌دلیل listener قبلی موفق نمی‌شد.
3. PIDها با command line و محل فایل اجرایی تطبیق داده شدند تا معلوم شود listenerها همان Host قدیمی هستند.
4. فقط همان فرایندهای مالک 8770 متوقف شدند.
5. Host جدید پس از آن شروع شد؛ healthz و readyz هر دو 200 شدند.
6. tunnel-client در وضعیت runtime، فرایند Host و readiness را دید.

این اصلاح، حذف عام فرایندها یا راه‌اندازی Docker/Redis/DB نبود. Host فاز 2 مستقیماً همین Backend را در یک فرایند اجرا کرد.

### مرحلهٔ C: discovery به‌جای action اجرایی

1. تنظیم `shahab-local` با `--discovery-only` ابزارها را قابل‌دیدن می‌کرد، ولی اجرای درخواست بانکی را وارد چرخهٔ نشست نمی‌کرد.
2. ابزار `list_routes` در این حالت می‌توانست نام ابزارها را برگرداند و همچنان `DISCOVERY_ONLY` بماند.
3. پس از اتصال runtime جدید، پاسخ Launcher شامل `mode=BACKEND_V2` شد.
4. برای جلوگیری از ادعای کاذب، این مرحله هنوز به‌عنوان پذیرش بانک حساب نشد.
5. یک درخواست واقعی از API Backend وارد `AdviserTunnel` شد؛ فقط آن درخواست، انتخاب ابزار، پاسخ HTTP و تسویه برای تأیید GET استفاده شدند.

### مرحلهٔ D: اتصال Backend به نشست واقعی

1. `SessionV2.from_backend` به اختیار/PolicyReader نیاز دارد؛ این اختیار از ورودی مدل ساخته نمی‌شود.
2. Backend باید پیش از ارائهٔ action به Launcher نشست scoped را ایجاد کند.
3. `AdviserTunnel.retrieve` همان نشست را به MCP decision loop می‌دهد و انتظار تصمیم Agent را می‌کشد.
4. `inventory()` پس از آماده‌شدن نشست، GET session و schemaهای Runtime را می‌سازد.
5. `start()` نشست را باز می‌کند و پیش از dispatch routeهای مجاز را دوباره بررسی می‌کند.
6. `call_get()` فقط بانک/نشست/tool موجود و JSON محدودشده را می‌پذیرد.
7. Agent می‌تواند از ابزارهای منتشرشده یکی را انتخاب کند؛ Backend خودش ابزار را جای Agent انتخاب نمی‌کند.
8. `close()` پیام پایان را به worker می‌فرستد، منتظر پایان task می‌ماند و تکمیل/settled بودن همهٔ receiptها را بررسی می‌کند.
9. در صورت نبود رسید کامل یا تسویه، Backend پاسخ موفق نمی‌دهد.

## بررسی دقیق تغییرات کد و کنترل‌ها

### `backend/app/application/tunnel_session.py`

- `TunnelRead` مالک state یک retrieval است: SessionV2، correlation ID، receipts، handle تصادفی نشست، صف command و task دریافت.
- `decide()` commandهای انتخاب‌شده را از queue می‌گیرد و به callback `call()` می‌دهد؛ این callback همان مسیر scoped SessionV2 است.
- `retrieve()` در هر لحظه یک retrieval را نگه می‌دارد؛ اگر `pending` از قبل وجود داشته باشد `Denied("unavailable")` می‌دهد.
- `inventory()` در GET تنها schemaهای آماده را با accepted arguments متناظر منتشر می‌کند.
- اگر `read_contract` وجود نداشته باشد، GET inventory ساخته می‌شود؛ اگر قرارداد POST وجود داشته باشد، `post_actions` فقط یک route دقیق و آرگومان‌های از پیش‌مجاز آن را نشان می‌دهد.
- `start()` پیش از بازکردن GET، routeها را با `_check()` می‌سنجد.
- `call_get()` ورودی JSON نامتناهی یا غیر JSON را نمی‌پذیرد و ابزار بیرون از schema را رد می‌کند.
- `call_post()` فقط route یگانهٔ همان نشست، بانک یکسان، ابزار یکسان و آرگومان‌های عیناً برابر با route را می‌پذیرد. POST دلخواه از آرگومان Agent ساخته نمی‌شود.
- بستن POST نیز task را await می‌کند و برای نتیجه receipt کامل و settled لازم دارد.

### `backend/app/application/mcp_session.py`

- نشست برای دورهٔ کوتاه و سقف درخواست/بایت ساخته می‌شود؛ TTL یا سقف از خواستهٔ Agent بزرگ نمی‌شود.
- مقصدها، دامنه‌های رسمی، route ancestry، بودجه و policy current در Backend بررسی می‌شوند.
- برای قرارداد POST، محدودیت روش نهایی POST، تعداد route و call، seed، paging و expiry بررسی می‌شود.
- اگر پروفایل read contract نداشته باشد، مسیر POST نمی‌تواند با آرگومان مدل روشن شود.
- در اصلاح `ca1f2ff`، Runtime دارای `SPECS` با JSON Schema اعتبارسنجی می‌کند؛ runtime مینیمال فاقد schema فقط آرگومان دقیق route را می‌پذیرد.

### `scripts/phase2_tunnel_host.py`

- این Host، Backend فاز 2 و bridge را در process واحد اجرا می‌کند.
- timestamp رسید با `datetime.UTC` ساخته می‌شود.
- runtime از مسیر legacy مبتنی بر manifest ثابت استفاده نمی‌کند.
- Host نیازمند پایگاه‌دادهٔ فاز 1 یا سرویس جانبی آن نیست.

## ریزخطاهای CI و رفع هرکدام

| کامیت/مرحله | خطای مشاهده‌شده | علت | تغییر دقیق | نتیجهٔ بازآزمایی |
|---|---|---|---|---|
| `16ffd52` | تست `test_reject_unlisted_arguments` به `AttributeError` روی `SPECS` رسید | fixture Runtime در تست `SPECS` نداشت؛ کد فرض کرده بود همیشه موجود است | `getattr(runtime, "SPECS", None)` و fallback محدود به آرگومان دقیق route اضافه شد | تست adviser گذشت؛ سپس Ruff format در اجرای CI بعدی یک formatting issue داشت. |
| `ca1f2ff` | Ruff خواست شرط schema را یک‌خطی کند؛ `npm run quality` قرمز شد | formatting gate | شرط با قالب مورد انتظار Ruff نوشته شد | check بعدی در `8a27231` از این مورد عبور کرد. |
| `8a27231` | mypy: `Argument 1 to shield has incompatible type Task[str] | None` | نوع `read.task` اختیاری بود و narrowing روی property در await حفظ نمی‌شد | task محلی گرفته شد و نبود آن صریحاً رد/مدیریت شد | mypy موردی/CI بعدی گذشت. |
| `8a27231` | Ruff format روی دو `route, = ...` ایراد گرفت | unpack تک‌عضوی باید `(route,) = ...` باشد | هر دو unpack اصلاح شدند | format گذشت. |
| `202ce14` | Ruff ترتیب import را رد کرد و `timezone.utc` را legacy دانست | import order و توصیهٔ alias UTC | import مرتب شد و timestamp به `datetime.now(UTC)` منتقل شد | lint مربوطه در اجرای بعدی گذشت. |
| `576b76e` | تست `test_agent_selects_tools_repeatedly_and_backend_closes_session` با `AttributeError: 'Route' object has no attribute 'arguments'` شکست خورد | fixture Route از قرارداد واقعی `Route` ناقص‌تر بود | `arguments = ()` به fixture اضافه شد | آزمون پل 1/1 سبز؛ Adviser tests 46/46 سبز. |
| `04db6f5` | مستندسازی | گزارش اتصال نیازمند تفصیل و trace معماری بود | گزارش فنی اضافه شد | commit سند در شاخهٔ PR269 قرار گرفت. |

شکست Windows-only اجرای کل mypy روی `backend/app` در `local_ssh.py` به `os.getuid`, `os.geteuid`, `O_NOFOLLOW` و `O_CLOEXEC` مربوط است. این APIها POSIX هستند؛ اجرای Linux CI روی PR سبز شد. این مورد با خطای `Task | None` داخل فایل تغییرکرده یکی نیست.

## شواهد POST دستی PR23، با مرزبندی

دو شاهد Tourism در checkout محلی وجود دارد:

1. `LIVE_POST_EVIDENCE_20261215.json` وضعیت `LIVE_POST_OK` را ثبت می‌کند. گزارش تثبیت می‌گوید ۲ GET و ۱ POST، همه HTTP 200، ۲۰ رکورد و شش فیلد در یک صفحه؛ provenance آن transcript مالک است، نه capture مستقل raw HTTP.
2. `LIVE_INSTALLED_MCP_EVIDENCE_20261216.json` اجرای مالک با wheel نصب‌شدهٔ dev13 و SDK/STDIO/Host را خلاصه می‌کند: GET، GET و POST، همگی HTTP 200 و TLS verified؛ ۲۰ رکورد و complete=true. نتیجه `PENDING_OWNER_REVIEW` است و فایل تصریح می‌کند که capture خام/مقایسهٔ مستقل منبع ارائه نشده است.
3. فایل `OWNER_LOCAL_LIVE_EVIDENCE.json` در PR23 می‌گوید ابزار `tourism_branches` بعد از `tools/list` توسط `local_human_operator` انتخاب شد. پس این اجرا اثبات انتخاب مستقل ابزار توسط AI Agent نیست.
4. owner bundle committed در `POST-READ-UNIFIED/owner/tourism` شامل policy/plan/approval با `status=DRAFT` و `approval_ref=null` است. اجرای دستی مالک با approval خصوصی تازه ممکن است، ولی فایل‌های DRAFT حاضر را نمی‌توان به‌عنوان مجوز جاری Backend بازتعبیر کرد.
5. در PR23، `LOCAL_LIVE_ACCEPTANCE.md` می‌گوید پذیرش owner-run جایگزین IL06 نیست؛ IL06 نیازمند تماس واقعی external AI Agent است. PR23 نیز Draft مانده است.
6. مسیر `POST-READ-UNIFIED/owner/saman` وجود ندارد؛ در PR23 شاهد متناظر Saman پیدا نشد. این صرفاً نتیجهٔ بررسی artifactهای PR23 است و دربارهٔ گفتهٔ مالک که Saman را دستی آزموده حکم معکوس صادر نمی‌کند.

### نگاشت مفهومی اجرای دستی Tourism به Backend

| عضو شاهد دستی | مقدار ثبت‌شده | نیاز Backend برای انتشار action |
|---|---|---|
| بانک | `tourism` | bank identity از منبع معتبر |
| عملیات | `branches` / ابزار `tourism_branches` در گزارش مالک | ابزار exact و schema/route جاری |
| contract key | `public_search` | همان کلید باید در پروفایل فعال و policy جاری resolve شود |
| ورودی عملیات | province `8`, city `1110` | schema محدود و دادهٔ مجاز دقیق |
| ترتیب شبکه | GET initial → GET nonce → POST lookup | rule دقیق، مقصدها و bindingهای همان قرارداد |
| وضعیت شاهد | `LIVE_POST_OK` یا installed technical pass pending review | شاهد تاریخی به‌تنهایی approval جاری نیست |
| انتخاب ابزار | اپراتور انسانی در evidence PR23 | برای هدف کنونی باید Agent از inventory معتبر انتخاب کند |

## ماتریس پذیرش اتصال

| معیار | وضعیت | شاهد |
|---|---|---|
| Codex به مسیر اجرایی Tunnel/Host وصل باشد | پاس برای اجرای GET | runtime جدید و اجرای واقعی از Backend تا Launcher |
| مسیر قدیمی manifest ثابت، مسیر پذیرش نباشد | پاس برای Host فاز 2 | command Host همان `phase2_tunnel_host.py` |
| discovery به‌تنهایی به‌عنوان موفقیت حساب نشود | پاس | شاهد پذیرش شامل HTTP واقعی و settled receipt است |
| GET از Agent انتخاب شود | پاس برای خواندن ثبت‌شده | `tourism_services` در trace live انتخاب شد |
| Backend چرخه نشست را بسازد و ببندد | پاس GET | `GET_ACCOUNTING_PASS` |
| آرگومان خارج از scope رد شود | پاس | تست‌های `test_mcp_session` و `test_public_read` |
| ابزار POST برای Tourism از نشست فعال دیده شود | هنوز پاس نشده | runtime `post_actions=[]`; active profile فاقد `read_contracts` |
| POST از Agent به Tourism اجرا شود | هنوز انجام نشده | قرارداد committed Draft است؛ هیچ POST از Agent ارسال نشد |
| قرارداد POST Saman در PR23 متصل شود | شاهد پیدا نشد | owner bundle PR23 مربوط به Tourism است و owner/saman ندارد |
| CI شاخهٔ پیاده‌سازی | پاس روی commit `9d01867` | checkهای GitHub Actions سبز؛ commit `04db6f5` فقط مستندات را اضافه کرد |

## تصمیم‌های ایمنی که رفتار محصول را محدود نگه داشتند

- نام ابزار در prompt یا user message اختیار نمی‌سازد.
- `list_routes` ابزار را معرفی می‌کند، اما action POST فقط از نشست Backend دارای قرارداد دقیق بیرون می‌آید.
- قرارداد Draft حتی اگر شکل فنی کامل داشته باشد، جای policy/approval جاری را نمی‌گیرد.
- موفقیت HTTP 200 به‌تنهایی صحت همهٔ داده یا مجوز آینده را اثبات نمی‌کند.
- owner transcript یا owner-run artifact به‌عنوان اجرای مستقل Agent گزارش نمی‌شود.
- برای رفع mismatch نسخه یا target، Runtime/Launcher/Core/Adapter/Bank Profile تغییر جانبی داده نشد.

## جمع‌بندی نهایی

مانع GET از ترکیب discovery-only، Runtime قدیمی متکی به manifest و سیم‌کشی‌نشدن نشست Backend می‌آمد. تنظیم runtime و Host فاز 2 اصلاح شد، نشست خودکار در Backend به Launcher وصل شد، خطاهای جزئی type/format/test fixture رفع شد و خواندن زندهٔ GET با انتخاب Agent و تسویه Backend ثبت شد.

مانع POST متفاوت است: contract plumbing در کد وجود دارد، و artifact PR23 شکل قرارداد دستی Tourism و اجرای owner-run را ثبت کرده است؛ اما آن contract در پروفایل/policy فعال نشست فعلی resolve نشده و artifact committed مربوط Draft است. Saman نیز در گزارش PR23 شاهد متناظر ندارد. بنابراین گزارش حاضر اتصال GET را موفق، POST دستی Tourism را شاهد تاریخی owner-run، و POST Agent را هنوز اثبات‌نشده طبقه‌بندی می‌کند.
