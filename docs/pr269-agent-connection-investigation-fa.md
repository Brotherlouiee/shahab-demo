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
