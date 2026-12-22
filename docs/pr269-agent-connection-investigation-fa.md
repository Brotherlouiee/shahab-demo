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

## Runbook بازتولید از checkout تمیز

این بخش ترتیب عملیاتی را از ابتدا می‌دهد تا اپراتور برای پیدا کردن ترتیب فرمان‌ها، نام فایل‌ها یا نشانهٔ موفقیت مجبور به حدس‌زدن نباشد. مسیرهای اختصاصی نصب باید از همان محیط حاضر خوانده شوند؛ هیچ مقدار secret، token، cookie، nonce یا محتوای فایل کلید در log یا گزارش چاپ نشود.

### مرحلهٔ ۰: انتخاب checkout و تثبیت نسخه

1. checkout PR269 را در مسیر worktree خودش باز کن: `C:\Users\Seven Computer\.codex\worktrees\shahab-session-auto\shahab-demo`.
2. branch باید `feat/adviser-scoped-public-read` باشد و base، `phase2/integration` باشد.
3. قبل از شروع، `git status --short` را بخوان. تغییرات کاربر را پاک نکن و روی آن‌ها reset نزن.
4. HEAD مورد تأیید گزارش اجرای قبلی `9d01867b725347c14765845b120fd738fce69ad7` بود؛ commitهای مستندات بعدی کد اجرایی را عوض نکردند.
5. اگر branch یا فایل‌های runtime از revision دیگری هستند، آزمون زنده را شروع نکن؛ اول revision را با PR تطبیق بده.

نمونهٔ کنترل checkout (فرمان‌های خواندنی):

```powershell
Set-Location 'C:\Users\Seven Computer\.codex\worktrees\shahab-session-auto\shahab-demo'
git branch --show-current
git rev-parse HEAD
git status --short
```

انتظار: branch بالا، HEAD متعلق به PR269، و هیچ تغییر ناشناخته‌ای که execution را عوض کند.

### مرحلهٔ ۱: بررسی command مؤثر Codex بدون چاپ راز

1. فایل تنظیمی که Codex همین محیط بار می‌کند را پیدا کن؛ صرفاً فایل دیگری با نام `config.toml` را فرض نکن.
2. فقط بلوک `shahab-local` را بررسی کن: `command`, `args`, working directory و environment variable **نام‌ها**.
3. مقدارهای `token`, `key`, `secret`, `password`, cookie و header را هرگز در console چاپ نکن.
4. `--discovery-only` باید غایب باشد. اگر وجود دارد، discovery-only را به‌عنوان runtime اجرایی قبول نکن.
5. command باید به MCP/Host فاز 2 موردنظر اشاره کند؛ به `unified_local_runtime.py` یا manifest نشست ثابت برنگردد.
6. هر تغییر config محلی را محدود به server `shahab-local` نگه دار؛ تنظیم FigCraft را لمس نکن.
7. بعد از هر تغییر config، Codex را واقعاً reload کن؛ مشاهدهٔ فایل روی دیسک به‌تنهایی ثابت نمی‌کند process جدید config تازه را بار کرده است.

نشانهٔ درست در مرحلهٔ بعدی `mode=BACKEND_V2` است. اگر `DISCOVERY_ONLY` دیده شود، همین‌جا توقف کن؛ POST/GET را از آن نشست امتحان نکن.

### مرحلهٔ ۲: بررسی endpoint محلی و اشغال پورت

Host فاز 2 این شاخه به‌صورت پیش‌فرض روی loopback (`127.0.0.1`) است و پورت CLI پیش‌فرض فایل Host `8769` است؛ اجرای مشاهده‌شده در این پرونده روی `8770` استفاده شد. این دو عدد را با command process حاضر تطبیق بده و هیچ‌یک را صرفاً از روی گزارش قدیمی کپی نکن.

قبل از start:

```powershell
Get-NetTCPConnection -State Listen -LocalPort 8769,8770 -ErrorAction SilentlyContinue |
  Select-Object LocalAddress,LocalPort,OwningProcess
```

اگر پورت اشغال است، PID را با command line بررسی کن:

```powershell
Get-CimInstance Win32_Process |
  Where-Object ProcessId -eq <PID> |
  Select-Object ProcessId,ExecutablePath,CommandLine
```

قانون تصمیم:

- اگر PID دقیقاً Host قدیمیِ همین پروژه و همین پورت است، ثبتش کن و فقط همان فرایند قدیمی را متوقف کن.
- اگر process identity یا مالک پورت روشن نیست، terminate نکن و Host دوم را روی پورت تصادفی بالا نیاور؛ ابتدا علت collision را مشخص کن.
- هیچ دستور broad مثل stop کردن همهٔ `python.exe`ها یا همهٔ listenerها اجرا نکن.

### مرحلهٔ ۳: پارامترهای Host فاز 2

فایل `scripts/phase2_tunnel_host.py` این CLI را تعریف می‌کند:

| پارامتر | اجباری | نقش |
|---|---:|---|
| `--runtime-scripts` | بله | مسیر `scripts` متعلق به runtime/venv نصب‌شده که Backend برای importهای واقعی استفاده می‌کند. |
| `--runtime-site-packages` | بله | `site-packages` همان runtime. نباید از packageهای تصادفی user-global استفاده شود. |
| `--runtime-base-site-packages` | خیر | مسیر base packages وقتی runtime نصب‌شدهٔ کاربر از آن استفاده می‌کند. |
| `--env-file` | خیر | فایل env مجاز؛ مقدار آن را چاپ نکن و از repo/commit نکن. |
| `--without-state-backends` | خیر | فقط برای Host فاز 2‌ای که رسماً این mode را پشتیبانی می‌کند؛ سرویس‌های پروژهٔ فاز 1 را بالا نیاور. |
| `--local-owner-20q` | خیر | mode محلی owner/20q؛ فقط وقتی acceptance plan همین mode را می‌خواهد. |
| `--adviser-profile` | خیر | profile اجرایی Adviser، اگر اجرای منتخب آن را لازم دارد. |
| `--adviser-private` | خیر | ریشهٔ state/evidence خصوصی و محدود ACL؛ مسیر و محتوای خصوصی را به گزارش عمومی نبر. |
| `--host` | خیر | default برابر `127.0.0.1`; به interface عمومی bind نکن. |
| `--port` | خیر | default برابر `8769`; با tunnel target باید یکی باشد. |

اجرای مشاهده‌شدهٔ این پرونده، Host را روی `127.0.0.1:8770` گذاشت. مقدارهای دقیق runtime scripts/site-packages باید از process/runtime نصب‌شدهٔ همان دستگاه بیاید؛ نباید حدسی از venv دیگری برداشته شود.

### مرحلهٔ ۴: شروع و readiness Host

1. Host را با Python همان environment که MCP Core/SDK مرجع دارد اجرا کن.
2. `--runtime-scripts` و `--runtime-site-packages` را از همان environment پر کن.
3. Host را فقط روی loopback و پورت یگانه‌ای bind کن.
4. اگر command می‌میرد، اول stderr/exit code محدود و بدون secret را بخوان؛ دوباره‌کاری با venv دیگر نکن تا خطای import/ABI مشخص شود.
5. healthz و readyz را جداگانه بررسی کن. healthz به معنی readiness نیست؛ readyz به معنی دسترسی به بانک هم نیست.
6. ثبت کن کدام PID، command line و پورت واقعاً فعال هستند.

نمونهٔ probe فقط برای health/readiness:

```powershell
Invoke-WebRequest -Uri 'http://127.0.0.1:<PORT>/healthz' -Method Get
Invoke-WebRequest -Uri 'http://127.0.0.1:<PORT>/readyz' -Method Get
```

انتظار: هر دو 200 و process فعال. این مرحله transport محلی را می‌سنجد؛ بانک‌خوانی هنوز انجام نشده است.

### مرحلهٔ ۵: اتصال به tunnel موجود

1. از admin profile و tunnel ID موجود همین محیط استفاده کن؛ secret را در command literal ننویس.
2. اگر management tool tunnel-client را executable تشخیص نداد، ابتدا path واقعی exe را از filesystem تأیید کن و ابزار را با آن path صدا بزن. فایل یا binary جایگزین نساز.
3. runtime target باید به `127.0.0.1:<PORT>` همین Host اشاره کند؛ پورت tunnel و Host باید دقیقاً منطبق باشد.
4. channel فعلی را نگه دار؛ اتصال FigCraft جدا و دست‌نخورده بماند.
5. در Tunnel MCP وضعیت process/health/ready و channel را بخوان.
6. اگر tunnel runtime process قدیمی را گزارش می‌دهد، `list_routes` را success حساب نکن؛ command target را با process واقعی تطبیق بده.
7. بعد از تغییر target، runtime را reload/reconnect کن و دوباره process/health/ready را بخوان.

انتظار از transport: tunnel process به Host همین checkout وصل باشد، نه manifest ثابت و منقضی.

### مرحلهٔ ۶: reload تنظیم Codex و کنترل discovery

1. Codex MCP server را reload کن؛ مطمئن شو PID/connection جدید است.
2. از خود Agent/Launcher ابزار `list_routes` را بخوان.
3. پاسخ باید `BACKEND_V2` باشد. `DISCOVERY_ONLY` یعنی config قدیمی هنوز در process است یا target اشتباه است.
4. در حالت idle ممکن است `get_sessions=[]`, `active_get=null`, `post_actions=[]` دیده شود. این پاسخ فقط وضعیت فعلی است؛ برای session inventory باید درخواست Backend واقعی آغاز شود.
5. `post_actions=[]` در حالت idle به‌تنهایی ثابت نمی‌کند هیچ قرارداد POSTی در profile نیست؛ بررسی profile فعال لازم است. پس از شروع درخواست، اگر action همچنان خالی باشد، علت را در قرارداد/اختیار فعال بررسی کن.

### مرحلهٔ ۷: درخواست زنده از خود Agent

برای GET acceptance، از سؤال عمومی و بدون دادهٔ حساب/ورود استفاده کن. Agent باید درخواست را تفسیر کند، از ابزارهای منتشرشده خودش انتخاب کند و آرگومان دقیق بدهد. Test harness نباید از پیش `tourism_services` را call کند و بعد آن را به Agent نسبت دهد.

مشاهدهٔ trace باید این زنجیره را مشخص کند:

1. سؤال وارد Agent شد.
2. Agent inventory ابزارهای نشست را خواند.
3. Agent ابزار و آرگومان را انتخاب کرد.
4. `open_get` نشست را باز کرد.
5. `call_get` با handle/tool/args متعلق به همان نشست انجام شد.
6. پاسخ از launcher/tunnel/backend به tool result برگشت.
7. Backend نشست را بست و settled receipt را تأیید کرد.

برای شاهد GET قبلی گردشگری: `tourism_services`, HTTP 200, TLS verified, freshness live, یک فراخوانی، یک درخواست HTTP، 55,965 بایت و `GET_ACCOUNTING_PASS`.

### مرحلهٔ ۸: معیار پذیرش POST (فقط در صورت action فعال)

درخواست POST را شروع نکن تا همهٔ شروط زیر هم‌زمان برقرار باشند:

1. Backend برای همان بانک و نشست، exact read-contract را از منبع معتبر فعال بار کند.
2. نشست محدودیت‌های مسیر، اثر read-only، schema آرگومان، budgets، TLS، redirect و زمان انقضا را تأیید کند.
3. Launcher در inventory همان نشست action مشخصی با bank/tool/arguments منتشر کند.
4. Agent خودش آن action را انتخاب کند.
5. Backend دقیقاً همان bank/tool/args را به `call_post` بپذیرد.
6. پاسخ واقعی HTTP و receiptهای کامل/settled ثبت شوند.

اگر یکی از شروط نباشد، اقدام را اجرا نکن. خطای `scope`, action خالی، policy غایب یا قرارداد Draft را با دست‌کاری profile/manifest دور نزن.

### مرحلهٔ ۹: تفکیک خطا با اولین نشانه

| نشانه | لایهٔ محتمل | بررسی بعدی |
|---|---|---|
| نام ابزارها هستند ولی `DISCOVERY_ONLY` | Codex config/Runtime selection | command و args بارشده را بررسی و server را reload کن. |
| Tunnel status process قدیمی را نشان می‌دهد | tunnel target | target/channel را با PID و command line Host تطبیق بده. |
| healthz fail | Host startup/bind | port owner، argv، Python env، stderr و exit code را بررسی کن. |
| healthz پاس، readyz fail | Host initialization/dependency | import/runtime package paths را بررسی کن؛ bank request نفرست. |
| `BACKEND_V2`, ولی session inventory خالی بعد از شروع request | Backend/PolicyReader/request path | بررسی کن درخواست به همان `AdviserTunnel` رسیده و Backend اختیار معتبر خوانده است. |
| GET action موجود، `call_get` با scope رد می‌شود | session handle, bank, tool یا args mismatch | درخواست مجدد با data تازه/همان inventory؛ هیچ handle قدیمی را replay نکن. |
| tool result آمده، ولی close fail | settlement/receipt | call دوم نفرست؛ receipt، worker final state و cancellation path را بررسی کن. |
| POST actions خالی | profile/policy active contract | `read_contracts` و current authorization را بررسی کن؛ draft را active تلقی نکن. |
| مانیفست hash یا session ثابت لازم می‌شود | target legacy | runtime target اشتباه است؛ به runtime Backend V2 برگرد. |
| بانک پاسخ 4xx/5xx یا freshness non-live | منبع/transport/response contract | نتیجه را failure/partial ثبت کن؛ retry خودکار ممنوع. |

### مرحلهٔ ۱۰: خروجی ثبت‌شده و پاک‌سازی

1. فقط request correlation ID، نام ابزار، status/freshness، HTTP status، شمارنده‌ها و نتیجهٔ settlement را ثبت کن.
2. cookie، nonce، token، raw body خصوصی، account fields یا secrets را log نکن.
3. برای trace چندپرسشی، هر سؤال باید correlation/receipt مستقل داشته باشد؛ یک receipt را به چند سؤال نسبت نده.
4. نشست را با close path Backend تمام کن. اگر process در میانه قطع شد، وضعیت را نامعلوم/مصرف‌شده فرض کن و همان bundle/session را replay نکن.
5. Host را پس از آزمون زنده طبق lifecycle همین محیط stop کن؛ tunnel ID را حذف نکن.
6. پیش از commit فقط فایل‌های موردنظر PR را stage کن؛ `outputs/` خصوصی یا محلی را به‌صورت دسته‌ای اضافه نکن.

## جدول ورودی/خروجی برای بازتولید

| گام | ورودی | خروجی قابل انتظار | خطای توقف |
|---|---|---|---|
| checkout | branch/commit PR269 | revision مشخص و working tree شناخته‌شده | branch یا artifact نامنطبق |
| config | effective `shahab-local` block | executable command بدون discovery-only | config بارشده قابل شناسایی نیست |
| port | `PORT` و owning process | Host فقط یک‌بار روی loopback | listener ناشناخته |
| Host start | runtime scripts/site-packages | healthz=200 و readyz=200 | import/runtime mismatch یا bind failure |
| tunnel | موجود tunnel ID/channel و `PORT` | tunnel target به همان Host | tunnel به legacy process می‌رود |
| Launcher | reload بعد از Host start | `BACKEND_V2` | `DISCOVERY_ONLY` |
| Agent GET | سؤال عمومی و tools inventory | Agent-selected tool call + real response | هیچ tool call یا پاسخ mock/replay |
| settlement | close path | همه receiptها complete و settled | outstanding receipt یا failed accounting |
| Agent POST | فعال بودن exact contract و action | Agent-selected exact action + real POST | `post_actions=[]`, DRAFT authority یا route mismatch |

## حد تضمین و شیوهٔ استفاده از این runbook

این runbook ترتیب و پیش‌شرط‌ها را تا حدی که از محیط، کد و شواهد قابل مشاهده بوده‌اند مشخص می‌کند و ابهام‌های رخداد قبلی را حذف می‌کند. «بدون هیچ آزمون و خطایی» را نمی‌توان صرفاً از روی سند تضمین کرد، چون tunnel state، owner approval، دسترسی شبکه و پاسخ سایت ممکن است پس از زمان مشاهده تغییر کنند. این Runbook برای جلوگیری از حدس و retries ناایمن است: هر check یک pass/fail دارد و failure به همان لایه محدود می‌شود؛ پاسخ خطا هرگز با موفقیت ساختگی جایگزین نمی‌شود.

## فهرست آدرس‌های مطلق روی همین سیستم

این مسیرها برای بازکردن مستقیم فایل‌ها از دستگاه ویندوز ثبت شده‌اند. مسیرهای بیرون از checkout فقط برای خواندن شواهد بررسی شده‌اند؛ گزارش حاضر آن‌ها را تغییر نمی‌دهد.

| موضوع | مسیر مطلق |
|---|---|
| همین گزارش تفصیلی | `C:\Users\Seven Computer\.codex\worktrees\shahab-session-auto\shahab-demo\docs\pr269-agent-connection-investigation-fa.md` |
| سند قراردادی Adviser public read | `C:\Users\Seven Computer\.codex\worktrees\shahab-session-auto\shahab-demo\docs\adviser-public-read.md` |
| تنظیم Codex کاربر | `C:\Users\Seven Computer\.codex\config.toml` |
| Host تونل فاز 2 | `C:\Users\Seven Computer\.codex\worktrees\shahab-session-auto\shahab-demo\scripts\phase2_tunnel_host.py` |
| bridge بین Launcher و session | `C:\Users\Seven Computer\.codex\worktrees\shahab-session-auto\shahab-demo\backend\app\application\tunnel_session.py` |
| SessionV2 و ساخت درخواست | `C:\Users\Seven Computer\.codex\worktrees\shahab-session-auto\shahab-demo\backend\app\application\mcp_session.py` |
| API/dispatch source | `C:\Users\Seven Computer\.codex\worktrees\shahab-session-auto\shahab-demo\backend\app\application\source_access.py` |
| آزمون lifecycle نشست | `C:\Users\Seven Computer\.codex\worktrees\shahab-session-auto\shahab-demo\backend\tests\test_mcp_session.py` |
| آزمون scope/اختیار | `C:\Users\Seven Computer\.codex\worktrees\shahab-session-auto\shahab-demo\backend\tests\test_public_read.py` |
| آزمون انتخاب ابزار از Launcher | `C:\Users\Seven Computer\.codex\worktrees\shahab-session-auto\shahab-demo\backend\tests\test_tunnel_session.py` |
| checkout محلی بررسی‌شدهٔ PR23 | `E:\shahab-mcp\live-pr23-final` |
| قرارداد کاندید Tourism | `E:\shahab-mcp\live-pr23-final\mcp core\reports\POST-READ-UNIFIED\owner\tourism\bank.json` |
| policy کاندید Tourism (DRAFT) | `E:\shahab-mcp\live-pr23-final\mcp core\reports\POST-READ-UNIFIED\owner\tourism\policy.json` |
| plan کاندید Tourism (DRAFT) | `E:\shahab-mcp\live-pr23-final\mcp core\reports\POST-READ-UNIFIED\owner\tourism\plan.json` |
| approval placeholder کاندید Tourism (DRAFT) | `E:\shahab-mcp\live-pr23-final\mcp core\reports\POST-READ-UNIFIED\owner\tourism\approval.json` |
| شاهد owner-run POST Tourism، 15 دسامبر | `E:\shahab-mcp\live-pr23-final\mcp core\reports\POST-READ-UNIFIED\owner\tourism\LIVE_POST_EVIDENCE_20261215.json` |
| شاهد installed owner-run Tourism، 16 دسامبر | `E:\shahab-mcp\live-pr23-final\mcp core\reports\POST-READ-UNIFIED\owner\tourism\LIVE_INSTALLED_MCP_EVIDENCE_20261216.json` |
| گزارش محدودیت‌های POST Tourism | `E:\shahab-mcp\live-pr23-final\mcp core\reports\POST-READ-UNIFIED\LIVE_POST_STABILIZATION_CLOSEOUT.md` |
| درس‌های اجرای دستی POST Tourism | `E:\shahab-mcp\live-pr23-final\mcp core\reports\POST-READ-UNIFIED\LIVE_POST_STABILIZATION_LESSONS.md` |
| پذیرش محلی Launcher PR23 و مرز IL06 | `E:\shahab-mcp\live-pr23-final\mcp core\reports\INDEPENDENT-MCP-LAUNCHER\LOCAL_LIVE_ACCEPTANCE.md` |

### مسیر دسترسی به گزارش از PR

نسخهٔ GitHub همین سند در PR269 این مسیر repository-relative را دارد: `docs/pr269-agent-connection-investigation-fa.md`. لینک در توضیحات PR قرار داده شده است. اگر صفحهٔ وب باز نشد، روی همین سیستم مسیر مطلق ردیف اول این جدول را در File Explorer یا editor باز کن؛ برای فایل‌های E: نیز مسیرهای جدول به checkout شواهد اشاره می‌کنند.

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
