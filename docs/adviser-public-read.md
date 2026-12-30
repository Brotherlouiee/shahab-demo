# بازیابی عمومی Adviser و اختیار محدود

> **وضعیت این بازنگری: محتوای M02-T09 مورد تأیید مالک؛ شناسه سیاست SHAHAB-STARTUP-M02-T09-R1. اعمال مرجعیت اجرایی فقط پس از تصویب بسته انتشار M02-T10 و انتشار همین فایل در main.** تاریخ تدوین: ۲۴ دسامبر ۲۰۲۶. تأیید محتوای این سند، به‌تنهایی تأیید زنده نامزد یا اجازه اجرای فرمان نیست. نسخه مبنا: [PR269، کامیت 94b58b575aff563308e169fc1e2e6b3ee559c5ee](https://github.com/Brotherlouiee/shahab-demo/blob/94b58b575aff563308e169fc1e2e6b3ee559c5ee/docs/adviser-public-read.md)، شناسه Git فایل: edd5d1ec756dadef2d2ed6729509de39ff2ed7d4. تمام متن مبنا، از نخستین بخش تا انتهای آن، بدون حذف یا بازنویسی در ادامه حفظ شده است.
>
> پس از تصویب و انتشار این بازنگری، بخش «مرجع واحد راه‌اندازی» در همین سند، مبنای انتخاب مسیر راه‌اندازی خواهد بود. متن فنی بخش‌های بعدی همچنان معتبر در حدود نسخه، زمان، قرارداد و شواهد متعلق به خود است؛ هیچ دستور تاریخی یا گزارش قبلی، مجوز راه‌اندازی جاری نیست.

<a id="shahab-tunnel-startup"></a>

## مرجع واحد راه‌اندازی دستی تونل شهاب — M02-T09

### ۱. هدف، محدوده و تفکیک مسئولیت

راه‌اندازی اولیه تونل توسعه روی میزبان فعلی با **مالک** است. هدف این بخش این است که مالک یک بار مسیر معتبر همان محیط را راه‌اندازی کند و ایجنت‌های Codex، ChatGPT و Dot بدون انتخاب دوباره مسیر اجرایی، از اتصال آماده استفاده کنند. کنترل کامل راه‌اندازی فقط در شروع اولیه، تغییر محیط یا مشاهده عدم تطابق انجام می‌شود؛ استفاده روزمره مستلزم تکرار آن نیست.

|مسئول|وظیفه|خارج از اختیار در این فرایند|
|---|---|---|
|مالک|انتخاب و پذیرش نسخه و پروفایل، انجام پیش‌نیازهای محیط، ورود به محیط و اجرای فرمان واحد در PowerShell، زنده نگه داشتن تونل و در صورت نیاز تصمیم توقف یا راه‌اندازی مجدد|تلقی سلامت تونل یا اجرای قبلی به‌عنوان تضمین موفقیت درخواست تازه|
|ایجنت|مراجعه به مرجع جاری بدون تکرار ممیزی کامل، استفاده از اتصال آماده و بررسی سبک آمادگی، بازیابی مجاز ارتباط/پروتکل/نشست در محدوده امکانات موجود، طرح سؤال طبیعی از مسیر Backend، انتخاب مستقل ابزار، دریافت نتیجه و گزارش شاهد/مانع واقعی|شروع، توقف یا Restart فرایند تونل، تغییر پروفایل/پورت/کلید/محیط، انتخاب فرمان تاریخی، ساخت تونل جایگزین، بازپخش درخواست مبهم، دور زدن اختیار یا نشست/manifest دستی برای جبران خرابی مسیر محصول|
|Backend و اجزای فعلی شهاب|اجرای کنترل‌های مصوب اختیار، نشست در محدوده مجاز، انتخاب مسیر ابزار با تصمیم ایجنت و اجرای میزبان، دریافت و تسویه و کنترل خروجی|اعطای اختیار به صرف اتصال تونل یا ثبت نام ابزار|

این قرار عملیاتی، معماری محصول را تغییر نمی‌دهد. تونل OpenAI صرفاً انتقال توسعه‌ای است؛ انتخاب مدل و انتقال تولیدی نباید به این تونل، Windows یا رایانه مالک وابسته شوند. تفکیک هویت Windows، اعتبارنامه‌ها و تونل‌های متعدد، تغییر ACL و Task Scheduler در M02-T07 از دامنه فعلی خارج شدند. کنترل‌های امنیتی و اختیار موجود محصول برقرار می‌مانند.

### ۲. رجیستری اعتبار مسیرهای اجرایی (در همین سند)

«فعال بودن» یک process یا یک Tunnel ID، معادل تأیید مسیر نیست. مسیر فقط بر اساس وضعیت، نسخه‌ها، تنظیم مؤثر و محدوده پذیرش همین جدول انتخاب می‌شود.

|مسیر|وضعیت فعلی|حدود|
|---|---|---|
|نامزد واحد DEV33 + Backend R23؛ ادامه اکتشاف G61–G68|OWNER_APPROVED_LOCAL_LIVE_TEST؛ RELATED_CI_PASS؛ SOURCE_PRS_OPEN؛ OWNER_STOP_AND_EXACT_REPLACEMENT_REQUIRED|مالک ۱۶:۰۸:۱۵ تهران ۳۰ دسامبر DEV33/R23 و دو نشر دقیق جانشین پس از CI را تأیید کرد؛ [Core PR50](https://github.com/Brotherlouiee/shahab-mcp/pull/50) head `2be011c31bc4d3a4764d34574a17a0beec4400eb`، Wheel `cfec56241cbc7918bc70752520759bcda4d8fff3872fead86a06a87f516f2eef`، manifest `2b400dfba581b799026f942f8e1dea25dd328c6210bfb339701018b7f11f71d3`، lock `0c8c1a1f10c2cb9eeb75be9a1dc6153e21dafa3feef88c7723e8ee4ca45f471b`، Host `800ced4b2ab8fc11710d3e5770c7e19ad0f1bd486b870f7854415ae0a8794f51`، runtime `27ff8ffcf3e9f551074e4a06bce93f68b99facf101cb3c3a12a3ed9d449b2eb5`. [Backend PR330](https://github.com/Brotherlouiee/shahab-demo/pull/330) head `6d829bfc7cf035960b7899ca7cdfd4ff0e28c3ca`، app `526a91c863768df2ad4d6c54f37fe2f507c5bdbc7ec31102fdb7cd37c08ba3b4` (۱۱۸ فایل)، publisher `86a92f5dc87a0d86518fe3cddb118d90d2e060231506651d52f46ab7781e2c2f`. سه CI Core و CI متخصص Backend، Quality، Security، US13 سبز؛ Docker smoke همان pin قدیمی Alpine مستقل، پذیرش محلی مصوب نه استقرار تولید/ادغام. R65 امضاشده پیشنهادی `cdb49d2a7504a49818869e48cff357fd44729f9a4ca063ee7fd9ad05e6f9e26d` فقط دو scope: GET پاسارگاد با recipe دقیق config و URL عمومی جدید `presec.bpi.ir/wcm/api/Web/v1/home/InitializeWebsite` و timestamp مشاهده، POST خواندنی شعب شهر ۴/۱۰۶ مطابق قرارداد و بودجه قبلی؛ صفر BankProfile عملیاتی، انقضا ۱۸:۰۸:۱۵ تهران یا زودتر با انقضا/لغو حساب. GET مستقل قبلی 401 منبع؛ عدم دورزدن و عدم ادعای PASS محتوایی. R64 هرگز فعال نشده و محفوظ (`cbef808af9b5af9965e0a8ccbd5bff5e289904cf3543630a8832433cf55df2f2`)؛ فقط پین app از export با CRLF به بایت خام همان Git head تصحیح شد، هیچ تغییر سورس، اختیار، بودجه، قرارداد یا expiry. R63 تاریخی محفوظ؛ فقط بعد از توقف واقعی مالک، همان venv و checkoutها با نسخه دقیق جایگزین و R65 اتمی انتخاب شوند. YAML `f18701b47acdbe4f079721030438ece9af1de0edc9745d972c7b7acd0e8adc20`، کلید، پورت 18770، مسیر و فرمان بخش ۴ ثابت. راه‌اندازی فقط مالک پس از تطبیق دقیق هویت؛ هیچ PR کد ادغام نمی‌شود.|
|نسخه تاریخی DEV32 + Backend R22؛ موج‌های زنده G61–G68|LIVE_PARTIAL؛ SUPERSEDED_PENDING_OWNER_APPROVED_DEV33_R23؛ SOURCE_PRS_OPEN|مالک ۱۳:۱۹:۳۹ تهران ۳۰ دسامبر ۲۰۲۶ جایگزینی واحد، آزمون زنده GET و POST و بازماندن PRهای کد را تأیید کرد. [Core PR50](https://github.com/Brotherlouiee/shahab-mcp/pull/50) head دقیق `a1e118ddb165730f41ec7ea3072509e9fa42a8d3`؛ Wheel `3e7a2447e8f372b22bef534cc02c0f5dccd9bdedfeeb8577fb9acb2fccd4bc24`، manifest `64466b171d9ab560d3500e2d4281e2125f3ff1dd8eea009e0f31eaa167549faa`، lock `904bbe1aa0528baf8b1c552face93bcbcf8c9cbbe46639bbdd424e6b7bb6738a`، runtime `27ff8ffcf3e9f551074e4a06bce93f68b99facf101cb3c3a12a3ed9d449b2eb5`؛ [Backend PR330](https://github.com/Brotherlouiee/shahab-demo/pull/330) head دقیق `d0a42c6a0d304792e87e4c5d01337e15e304b8a9`، app `d07bd36698fe3b61479e0d68a78eda2feb208917458c59a0ced670c61dce7ced`، publisher `6d3c41dc4c0adb9e991830f867ddf169716ebc69198981f9f7ecb36ee9631128`. تمام CI Core، CI تخصصی Backend، Quality و Security سبز؛ Docker smoke مستقل همان اختلاف pin musl قدیمی Alpine و خارج از این اصلاح است؛ هیچ ادغام PR کد یا انتشار تولید مجاز نیست. توقف واقعی شهاب و آزاد بودن listener 18770 در جایگزینی قبلی احراز شد؛ FigCraft دست‌نخورده، DEV31 حذف از همان venv و فقط DEV32 نصب، artifact verify و pip check موفق. R62 تاریخیِ آزموده‌شده `d2aa6f370d341768efe11ae10a216556c199c380d8f49e0993c4d7f91eb41237`، ۴ اختیار موقت همان سایت‌ها، صفر BankProfile عملیاتی، GET دقیق بررسی‌شده API عمومی صفحه اصلی پاسارگاد؛ POST خواندنی شعب شهر بعد از انتخاب قرارداد جداگانه مورد تأیید مالک، در همان scope موقت و نه بانک عملیاتی. انقضای تازه تا ۱۷:۰۸:۳۰ تهران یا لغو/انقضای اختیار مستقل حساب؛ مالک ساعت ۱۵:۰۸:۳۰ نشر دقیق تازه با همان سیاست و بودجه و POST شهر را تصویب کرد. R60 تاریخی منقضی و محفوظ (`87261f418b644e2b27a405877c46459a7446ac6417a65173740629054f91b3c2`)، چهار نشست ناقص آن با ۷ درخواست واقعی تسویه شده‌اند؛ marker 60 قبل شروع جدید. R61 تاریخی منقضی و فعال نشده؛ جانشین پیشنهادی R63 `b68dc181af8a579c184df4fad4d87d5cfff137adb04f68b4a1df2d04e029dd31` با قرارداد POST دقیق شهر و فقط تاریخ اعتبار تازه، بعد از تسویه GET شهر بدون Restart قابل انتخاب است. پیش‌پرواز هر دو نشر امضاشده در ناشر واقعی و حالت ایزوله بدون listener و dispatch موفق؛ هویت محلی قبلی یک‌ساعته منقضی شده و Restart فقط توسط مالک لازم است. همان YAML `f18701b47acdbe4f079721030438ece9af1de0edc9745d972c7b7acd0e8adc20`، همان کلید، پورت و فرمان بخش ۴؛ فقط مالک فرمان را اجرا کند. موج R62/R63 پنج نشست تسویه کامل، ۱۸ درخواست واقعی، ۱۴ فراخوانی، ۵۶ گزاره مستقل و POST ۲۰ مرکز؛ داوری مستقل کامل POST و محتوای پاسارگاد هنوز باز است. R62/R63 فقط تاریخی پس از انتخاب DEV33؛ بازپخش ممنوع. G61–G68 کلی PASS نیست.|
|نسخه تاریخی DEV31 + Backend R21؛ موج اول G61–G68|LIVE_PARTIAL؛ SUPERSEDED_BY_DEV32_R22؛ SOURCE_PRS_OPEN|مالک ۱۲:۱۶:۲۷ تهران ۳۰ دسامبر ۲۰۲۶ جایگزینی واحد و آزمون زنده را با بازماندن PRهای کد تصویب کرد. [Core PR50](https://github.com/Brotherlouiee/shahab-mcp/pull/50) head دقیق `85cc43fa59e259a32b49eafde4696b9b338dc68b`؛ Wheel `6d03acfbc750885ad150a5ebc64ef8088634c15594ad9e67a8fb9ea6f815d3f3`، manifest `06d40e3fea7bbc3058e79a29edfa1a815a8c930900c18cc8a68425e6d7f9d6a8`، lock `c95c716d8e2a90bf9ec66d99357695e301f45d885610aa34493079f0e1a3bfb5`، runtime `27ff8ffcf3e9f551074e4a06bce93f68b99facf101cb3c3a12a3ed9d449b2eb5`؛ [Backend PR330](https://github.com/Brotherlouiee/shahab-demo/pull/330) head دقیق `be7746358475c762f69c79c26c1d80502771859a`، app `6e40d515551b7aa2686583b164b4862f204681f34419fd85fc66731bf62eef02`، publisher `54c80e7801e76c1129e8e33e7ccf6cb6a03433b34dcad4c94415c043def370e9`. تمام CI Core، Quality و CI تخصصی Backend سبز؛ Docker smoke مستقل به دلیل pin قدیمی musl شکست خورده و بدون تغییر مانده؛ این مجوز استقرار تولید یا ادغام هیچ‌یک از دو PR کد نیست. فقط DEV31 در همان venv، همان دو checkout، YAML `f18701b47acdbe4f079721030438ece9af1de0edc9745d972c7b7acd0e8adc20`، listener 18770، همان کلیدها و فرمان بخش ۴؛ FigCraft دست‌نخورده. R58 امضاشده پیشنهادی `48b341586cb9c1b1329f2c6da74f0d4159cb3c60286a5050d10cef6af07c660d`، چهار اختیار موقت اکتشاف عمومی ملل، خاورمیانه، پاسارگاد و شهر؛ صفر BankProfile عملیاتی؛ اعتبار تا ۱۴:۱۷:۵۴ تهران یا لغو/انقضای هویت مستقل. R57 خالی قبلی محفوظ؛ پیش‌پرواز بایت و امضا/سیاست و نصب واحد بدون dispatch موفق. موج اول با R58/R59: چهار بانک فاقد پروفایل، ۶ نشست تسویه‌شده، ۲۵ درخواست واقعی و ۴۷ تطبیق گزاره مستقل. نقص تغییر نسل، پیوند کوتاه، SPA و فرم POST احراز شد. R59 تاریخی `70aa4b8bd9ba38c505c032a4d79490d45768debfc3c6d6defde5e100d5c7c5a6`؛ DEV31 جایگزین شده و مجوز راه‌اندازی جاری نیست؛ پذیرش کلی G61–G68 باز است.|
|نسخه تاریخی DEV29 + Backend R20؛ انتخاب امن IP عمومی از DNS مختلط|LIVE_SCOPED_PASS؛ SOURCE_MERGED؛ G60_CLOSED_OWNER_APPROVED|[Core PR49](https://github.com/Brotherlouiee/shahab-mcp/pull/49) merge `0660d61e7c336d957d6ef0e85e01fd519e61740f`، head آزموده `e5ffe6447296ae9f574f68d849a40fd7843ea7c3`، صفر فایل متفاوت؛ Wheel `0700e3c0471aae19e86454807b597bf46f217bc2f038479ffb8cb5d0849c6a06`، manifest `57fce6727207a889871fd575fc021e09094784f0fbfece95cca89a6e1cab949f`، lock `bdc144c0cf373ce24c70efb65175758b7b9fc784b7f95646ef4cafeaa0048ada`. ۲۱ آزمون هدفمند، دو build بیتی برابر، CI Windows/Linux سبز؛ نصب ترتیبی در همان venv، DEV28 حذف شد. [Backend PR321](https://github.com/Brotherlouiee/shahab-demo/pull/321) merge `58d3c82a16a21eaa2b3b61dba1a921cc9a9783be`، head آزموده `96531a2565450b43d65cb8a89697b8e9f1b8b5cf`، app `703f56bc1ea07e322a9733c9bededf5b6ce6761b98ec9519ce790dfea9de6af9`؛ بدون تغییر Backend/publisher/YAML/کلید/پورت/فرمان. سیاست: از یک DNS lookup فقط IP عمومی معتبر، منع اتصال غیرعمومی، pin literal و تطبیق peer مستقیم، TLS و کنترل‌های موجود؛ بدون استثنای بانکی. [شاهد واقعی R56/R57](https://github.com/Brotherlouiee/shahab-phase2-recovery/blob/4b329f37845c3478e32453d670b9d0eadcb84304/reports/G54-G60/G60_R56_R57_DEV29_QMB_LIVE_WITNESS.json) QMB همان فایل تاریخی PNG، یک GET HTTP200/TLS، ۴۵۱۳۹ بایت، ۱۰۲۳×۲۹۵ و یک فریم، هش منبع و decoder برابر؛ [داوری مستقل Pillow و بایت خام](https://github.com/Brotherlouiee/shahab-phase2-recovery/blob/d0e43b6d3756bbbd72c6ead83ff58616cec8869f/reports/G54-G60/G60_QMB_INDEPENDENT_PILLOW_ORACLE.json) SHA دقیق و شش خصیصه برابر، verify/load موفق؛ هش Agent/Backend exact، receipt کامل. R57 signed `2388722af9c5f8526a4ba30b065e7107d5d19a719519ea8b8f4a7ccbe211d4f8`، durable57 خالی، نشر QMB بازنشسته؛ درخواست تازه مستلزم اختیار معتبر. مالک ۰۰:۴۲:۲۳ تهران ۳۰ دسامبر ۲۰۲۶ ادغام و خاتمه G60 در دامنه مصوب را تصویب کرد؛ ۸۴ درخواست موفق واقعی ایجنت، ۵۶ هش دقیق، ۴۵ نشست موفق/۴۶ receipt کامل، داوری مستقل جداگانه. نه پذیرش تولید، نه G61. |
|نسخه تاریخی DEV28 + Backend R20؛ اصلاح کوکی POST تجارت|LIVE_SCOPED_PASS_EXECUTED_MATRIX؛ SOURCE_MERGED؛ SUPERSEDED_BY_DEV29_R20|[Core PR48](https://github.com/Brotherlouiee/shahab-mcp/pull/48) merge `95776c916e48ec399b836fad12ae3d3b753284f5`، head آزموده `5e4e0518cf877c4abd3e55b514764d33942d4f66`، صفر فایل متفاوت؛ Wheel `cb8d7bcccff86b6f9c0995c0e92c5584d8b4bc88ba7a716f8e800d780fbc777e`، manifest `22b58e260b96837ca9b59368d899da6d424afc851b037086c96319c2e418ef1b`، lock `00e8de58c337d529559a2d5d8d386d5e7c9c80c4f574643d7b81ff1e9fa64b6c`. ۹ آزمون هدفمند و همه CI Windows/Linux سبز؛ نصب واحد DEV28 جایگزین DEV27 پس از تصویب مالک. [Backend PR321](https://github.com/Brotherlouiee/shahab-demo/pull/321) merge `58d3c82a16a21eaa2b3b61dba1a921cc9a9783be`، head آزموده `96531a2565450b43d65cb8a89697b8e9f1b8b5cf`، app `703f56bc1ea07e322a9733c9bededf5b6ce6761b98ec9519ce790dfea9de6af9`؛ بدون تغییر Backend/publisher/YAML/کلید/پورت/فرمان. [شاهد واقعی R54/R55](https://github.com/Brotherlouiee/shahab-phase2-recovery/blob/c14b1dd1356c4eb518ef7fe6634f22d86c2a8583/reports/G54-G60/G60_R54_R55_DEV28_TEJARAT_SDMX_LIVE_WITNESS.json): تجارت GET و POST، ۸/۸ دسته/تعداد؛ Bundesbank SDMX POST، ۲ دوره؛ سه HTTP200/TLS، دو هش exact و receipt کامل. R55 signed `420c2801d9b7f9450db733c577cf10bf325797c384089a0667417ff6b54f85ea`، durable55 خالی؛ دو نشر بازنشسته و هر درخواست تازه مستلزم اختیار معتبر. مالک ۰۰:۰۲:۴۰ تهران ۳۰ دسامبر ادغام و همگام‌سازی را تأیید کرد؛ در آن زمان QMB به دلیل DNS مختلط باز ماند. اکنون DEV29 جانشین واحد و QMB در R56/R57 زنده موفق و مستقلاً احراز شده است. |
|نسخه تاریخی DEV27 + Backend R20؛ اصلاح تشخیص علت RAR|LIVE_SCOPED_PASS_EXECUTED_MATRIX؛ SOURCE_MERGED؛ SUPERSEDED_BY_DEV28_R20|[Core PR47](https://github.com/Brotherlouiee/shahab-mcp/pull/47) merge `80c9f57539e9cd5de1d025afeed11a32812312c2`، head آزموده `d0b4406d444d02caf198b1f6a1beb62309789537`، Wheel `f5f4c4d7229e713705518d9ef93089aabfc3cb034793e79e6931962736f3ed0f`، manifest `ff08bf9be8b980a0c12fbb8c4fda0f5345fc65938184392351a6c6411a19cdb3`، lock `0ead6a083e05f3799a68aa41b8b862f174372875c7167c661a0e19675f635d1b`؛ [Backend PR321](https://github.com/Brotherlouiee/shahab-demo/pull/321) merge `58d3c82a16a21eaa2b3b61dba1a921cc9a9783be`، head آزموده `96531a2565450b43d65cb8a89697b8e9f1b8b5cf` app `703f56bc1ea07e322a9733c9bededf5b6ce6761b98ec9519ce790dfea9de6af9`؛ صفر فایل متفاوت با هر head آزموده؛ publisher/YAML/پورت/فرمان واحد ثابت. [شاهد واقعی R52/R53](https://github.com/Brotherlouiee/shahab-phase2-recovery/blob/117555ec3dd52812472f32f952650d129258bdd4/reports/G54-G60/G60_R52_R53_DEV27_R20_RAR_LIVE_WITNESS.json)، یک GET واقعی RAR، دو عضو دقیق و receipt تسویه، R53 خالی. CI هر دو سبز؛ علت ثابت decoder در منفی Native حفظ شد؛ fail-closed. DEV27/R20 در زمان R53 تنها نصب بود؛ اکنون DEV28 جانشین واحد است. تجارت و SDMX در R54 موفق شدند و QMB سپس در R56/R57 موفق شد؛ [احراز مستقل امضای پاسخ Storeware](https://github.com/Brotherlouiee/shahab-phase2-recovery/blob/b29d956b54b05dd5e078be8e96d0f8e327d70f44/reports/G54-G60/G60_STOREWARE_RESPONSE_SIGNATURE_INDEPENDENT_WITNESS.json) PASS، در زمان R53 G60 هنوز خاتمه رسمی نداشت. هیچ مسیر موازی فعال نیست.|
|نسخه تاریخی DEV26 + Backend R19؛ اصلاح C02 صفحه‌بندی معمولی GET|LIVE_SCOPED_PASS_EXECUTED_MATRIX؛ SUPERSEDED_BY_DEV27_R20|head آزموده‌شده PR321 `2e99a15df71eaa7b8d31ea258a88afad3db786f4`، app `58a53542886e23406d3a2f4e0e714636756344b907a7fa89776b3aea907c85a3`، publisher ثابت `639785d88fa6e18e9f2dd3c1ecbeba8904b9354b39abf74ea2c8b78f220a6882`. [R47–R49](https://github.com/Brotherlouiee/shahab-phase2-recovery/blob/b1adce803226e354d6348c7352318819857d78a4/reports/G54-G60/G60_R47_R49_LIVE_WITNESS.json) و [R50–R51](https://github.com/Brotherlouiee/shahab-phase2-recovery/blob/0f8c6205645980ca66ded8b135e04d04a374d03b/reports/G54-G60/G60_R50_R51_RAR_LIVE_WITNESS.json): چهار قرارداد باقی‌مانده زنده موفق، RAR دو عضو دقیق و receipt تسویه، همه نشر موقت بازنشسته، R51 خالی. با نصب متوالی DEV27/R20 این نسخه بازنشسته شد؛ در زمان R51 G60 هنوز بسته نشده بود. |
|نسخه واحد DEV26 + Backend R18؛ فعال‌سازی قراردادهای دقیق GET خواندنی|LIVE_SCOPED_PASS_8_OF_11؛ SOURCE_PR_OPEN|[PR321 head آزموده‌شده](https://github.com/Brotherlouiee/shahab-demo/commit/b3687abe681ef75213469b75db4cc319411d7f30)، app `9a6a2e65c1742c8a84c8264b1387aaaa0540fffa846cd2b34a877240b6ed1f5e` و publisher `639785d88fa6e18e9f2dd3c1ecbeba8904b9354b39abf74ea2c8b78f220a6882`؛ [شاهد واقعی R43–R46](https://github.com/Brotherlouiee/shahab-phase2-recovery/blob/811931e822a2e7c555c139963971cbee7582565d/reports/G54-G60/G60_R43_R46_GET_LIVE_WITNESS.json)، هشت GET زنده، ۸ هش و تسویه؛ سه تلاش ناموفق باز. همه نشرهای فنی بازنشسته، R18 تنها نسخه فعلی، بعد از جایگزینی مصوب فقط مرجع بازگشت.|
|نسخه واحد DEV26 + Backend R17؛ ترجیح تمدید نسل پیش از مسیر GET چندمنبعی|LIVE_SCOPED_PASS؛ SOURCE_MERGED|[PR318 ادغام‌شده](https://github.com/Brotherlouiee/shahab-demo/pull/318)؛ [شاهد واقعی R26](https://github.com/Brotherlouiee/shahab-phase2-recovery/blob/f897c04208ead4966c3bd3f215f3327faa26474f/reports/G54-G60/G57_DEV26_R26_LIVE_WITNESS.json)؛ ۱۶ HTTP200/TLS، ۴ هش و دو receipt کامل؛ G57 بسته در دامنه مصوب. G58 باز.|
|نسخه واحد DEV26 + Backend R16؛ قرارداد پایان Cursor و حفاظت موقعیت‌های بازیابی‌شده|LIVE_SCOPED_PASS؛ SOURCE_MERGED؛ HISTORICAL_ROLLBACK_REFERENCE|[PR46 ادغام‌شده](https://github.com/Brotherlouiee/shahab-mcp/pull/46)، [شاهد واقعی](https://github.com/Brotherlouiee/shahab-phase2-recovery/blob/f2f9e6ec86b583b4e824d256bdbbf2d283f31c05/reports/G54-G60/G56_DEV26_R24_R25_LIVE_CURSOR_WITNESS.json)؛ دو نشست مستقل، ۸ HTTP200/TLS، ۳۰/۳۰ شناسه، ۲ هش دقیق و ۲ receipt کامل؛ TED فقط آزمون فنی و در R25 لغوشده. G56 در دامنه مصوب بسته؛ G57 باز.|
|نسخه واحد DEV25 + Backend R16؛ اصلاح تحویل نتیجه حامل MCP|LIVE_SCOPED_PASS؛ SOURCE_MERGED؛ HISTORICAL_ROLLBACK_REFERENCE|[GET](https://github.com/Brotherlouiee/shahab-phase2-recovery/blob/e197f19a455dc35a9f794eecfcde5d51ba303886/reports/G54-G60/MCP_DELIVERY_LIVE_GET_WITNESS.json) و [POST](https://github.com/Brotherlouiee/shahab-phase2-recovery/blob/9f02b779a27d95cb9806882abca1530b96d37cd2/reports/G54-G60/MCP_DELIVERY_LIVE_POST_WITNESS.json) واقعی، ۱۹ HTTP200/TLS، ۶ هش دقیق، ۳ receipt کامل؛ بازیابی نتیجه هم‌هویت پس از قطعی طبیعی، بدون بازپخش. [PR45](https://github.com/Brotherlouiee/shahab-mcp/pull/45) و [PR313](https://github.com/Brotherlouiee/shahab-demo/pull/313) در شاخه‌های توسعه مسئول ادغام شدند؛ شاهد تاریخی رفع حامل و Cookie/Token، تکمیل‌شده با G56 DEV26.|
|نسخه واحد DEV24 + Backend R15؛ G53 اصلاح timeout Windows مالک|LIVE_SCOPED_PASS؛ HISTORICAL_ROLLBACK_REFERENCE|۴۱ درخواست واقعی (۴۰ HTTP200 و یک 302 مجاز)، ۱۸/۱۸ هش و ۱۳۱/۱۳۱ گزاره/فیلد و دو جدول؛ دو نسل طبیعی سامان و چهار receipt تسویه، revision ۱۶ بدون Restart. [شاهد واقعی](https://github.com/Brotherlouiee/shahab-phase2-recovery/blob/005ab4ce47a6dea94a7bd1eca965bdb100ff8dc4/reports/G47-G53/G53_DEV24_R15_LIVE_WITNESS.json)؛ نوع دقیق خطای خارجی قدیمی احراز نشده و در این اجرای تازه timeout منبع رخ نداد.|
|نسخه واحد DEV23 + Backend R14؛ G53 Windows مالک|LIVE_SCOPED_PASS؛ HISTORICAL_ROLLBACK_REFERENCE|۲۳ درخواست تازه HTTP200/TLS در سه نشست کامل؛ ۱۳/۱۳ هش و طول پاسخ و ۱۰۴/۱۰۴ گزاره/فیلد مستقل؛ revision ۱۴ پس از تسویه GET بدون Restart. [شاهد واقعی](https://github.com/Brotherlouiee/shahab-phase2-recovery/blob/c532e4549156e5b4a40512da1d89615a2171f992/reports/G47-G53/G53_DEV23_R14_LIVE_WITNESS.json)؛ نشرهای قبلی فقط تاریخی؛ تکرار ممنوع، نه پذیرش تولید.|
|نسخه واحد DEV21 + Backend R13؛ G52 Windows مالک|LIVE_NATURAL_GENERATION_PASS؛ HISTORICAL_ROLLBACK_REFERENCE|دو نشر دقیق revision ۱۲، تعویض طبیعی نسل ۱→۲ در سامان، ۲۱ شبکه و دو رسید تسویه؛ گردشگری ۴ درخواست و تسویه سالم؛ یک timeout حمل بدون بازپخش. [شاهد نهایی](https://github.com/Brotherlouiee/shahab-phase2-recovery/blob/8936d69c15f6af64227564eeccec9c83ccf876fd/reports/G47-G53/G52_DEV21_R13_LIVE_WITNESS.json)؛ نشرها منقضی؛ نه مسیر راه‌اندازی جاری یا تولید.|
|نسخه واحد DEV21 + Backend R12؛ G52 آزمون تاریخی Windows مالک|NEAR_LEASE_DISPATCH_DENIED؛ HISTORICAL_ROLLBACK_REFERENCE|۱۴ درخواست واقعی، رد detail پیش از شبکه و receipt settled=true/completed=false؛ انتقال catalog timeout ولی trace موفق. revision ۱۱ شاهد، نه مسیر راه‌اندازی جاری.|
|نسخه واحد DEV20 + Backend R12؛ G52 آزمون تاریخی Windows مالک|LIVE_CONTINUITY_PASS؛ NATURAL_GENERATION_FAIL؛ HISTORICAL_ROLLBACK_REFERENCE|۲۱ درخواست زنده در دو نشست، ۵۵/۵۵ داوری؛ آزمون جداگانه عمر نسل ۲۴۰ثانیه ۱۸ درخواست واقعی و رسید تسویه‌نشده. revisionهای ۹ و ۱۰ فقط شاهد؛ جایگزین با DEV21 مصوب.|
|نسخه واحد DEV20 + Backend R11؛ تفکیک C02 و انتشار پایدار سامان|LIVE_REUSABLE_C02_PASS؛ REVOCATION_PASS؛ NATURAL_EXPIRY_PASS|سه سؤال مستقل ۱۷ درخواست تازه و لغو معتبر؛ آزمون مستقل نشر تازه ۲ درخواست پیش از انقضا و رد پس از انقضای طبیعی. ۶/۶ هش، چهار نشست تسویه‌شده. نشر نخست لغوشده، نشر دوم منقضی؛ نه پذیرش تولید.|
|نسخه واحد DEV20 + Backend R10؛ G51 Windows مالک|LIVE_TOOL_CHOICE_PASS؛ HISTORICAL_C02_CONSUMED|۱۷ HTTP200/TLS تازه، دو نشست و تسویه مستقل؛ ۶/۶ هش، ۴۷/۴۷ گزاره و رفع هر دو نقص سامان. دو C02 مصرف‌شده، نه مجوز راه‌اندازی دوباره یا تولید.|
|نسخه واحد DEV19 + Backend R10؛ G50 Windows مالک|LIVE_DYNAMIC_PUBLICATION_PASS؛ HISTORICAL_C02_CONSUMED|۱۷ HTTP200/TLS تازه، چهار revision بدون Restart، سه نشست و تسویه مستقل، حذف سامان و رد انتخاب تازه، گردشگری سالم؛ سه C02 مصرف‌شده، نه مجوز راه‌اندازی دوباره و نه تولید.|
|نسخه واحد DEV19 + Backend R9 آزموده‌شده G49؛ Windows مالک|LIVE_CONCURRENT_HTTP_PASS؛ SEMANTIC_READ_PASS؛ HISTORICAL_C02_CONSUMED|۱۵ درخواست واقعی، دو هم‌پوشانی دقیق HTTP، دو نشست و دو تسویه مستقل؛ ۵ هش exact و ۳۹ گزاره مستقل. R9 مصرف‌شده، نه مجوز راه‌اندازی دوباره و نه تولید.|
|نسخه واحد DEV19 + Backend R6؛ G48|SCOPED_LIVE_PASS؛ HISTORICAL_C02_CONSUMED؛ ROLLBACK_REFERENCE|انتخاب متوالی دو بانک احراز شد، ۴۱ درخواست واقعی شامل تلاش ناقص سامان؛ نقص داده سامان محفوظ. چهار فرزند یتیم G48 با تأیید مالک پس از احراز سه رسید تسویه‌شده خاتمه یافتند؛ بازپخش ممنوع.|
|نسخه مشترک DEV19/R5؛ آزمون بازیابی مستقل P06 در Windows Sandbox|HISTORICAL_C02_CONSUMED؛ LIVE_GET_POST_PASS؛ RESTORE_BASELINE_ONLY|۱۳/۱۳ معیار بازیابی مستقل در دامنه مصوب؛ ۱۰ درخواست واقعی و تسویه در GET/POST گردشگری. دو نشر مصرف‌شده، بازپخش ممنوع.|
|نسخه مشترک Core DEV19 + Backend R5 (تثبیت نهایی P05؛ Windows و Linux)|FINAL_CONSOLIDATION_LIVE_4_OF_4_PASS؛ HISTORICAL_C02_CONSUMED؛ DEVELOPMENT_BASELINE_ONLY|یک Core و Backend/Runtime/Host مشترک در Windows و Linux؛ چهار حالت خواندنی آزمایش شدند و دیگر مجوز فعال‌سازی یا بازپخش نیستند. کاربرد عملیاتی یا تولیدی نیازمند مجوز تازه و انتخاب مالک طبق همین مرجع است.|
|پروفایل محلی shahab-local.yaml → Backend فاز ۲ / SessionV2، DEV17 Linux اصفهان R5 (P05)|HISTORICAL / CONSUMED_EXPIRED؛ LIVE_POST_PASS؛ OWNER_STOP / ROLLBACK_REFERENCE|پذیرش تاریخی اصفهان ۴ مرکز، ۲۴/۲۴ فیلد در شاهد مستقل؛ C02 مصرف‌شده و منقضی ۱۶:۴۳:۳۵ تهران. فرایند تاریخی در صورت باقی‌ماندن صرفاً با توقف مالک؛ بازپخش ممنوع.|
|پروفایل DEV17 Linux اصفهان R4 (P05)|ACTUAL_AGENT_ADMISSION_DENIED؛ NO_BANK_DISPATCH؛ HISTORICAL / EVIDENCE_ONLY|رد صحیح توسط Host به علت محاسبه مهلت نشست بیش از انقضای مطلق C02؛ هیچ ابزار بانکی اجرا یا تسویه بانکی ثبت نشد. پس از تأیید و توقف مالک، شواهد تاریخی حفظ؛ درخواست ردشده بازپخش خودکار نمی‌شود.|
|پروفایل محلی shahab-local.yaml → Backend فاز ۲ / SessionV2، DEV19 اصلاح Sitemap و News|WINDOWS TARGETED LIVE PASS؛ HISTORICAL / ROLLBACK_REFERENCE|فقط آزمون انجام‌شده دو اصلاح GET خواندنی گردشگری. تا توقف و انتخاب دقیق مالک دست‌نخورده، بعد از آن فقط مرجع بازگشت.|
|پروفایل محلی shahab-local.yaml → Backend فاز ۲ / SessionV2، DEV17 نهاییِ اتصال امضا و ادامه‌پذیری|HISTORICAL / ROLLBACK_REFERENCE؛ P04 WINDOWS PASS|مصوبه مالک ساعت ۲۲:۱۰:۵۹ تهران، شش مسیر بررسی‌شده در جدول جاری پایین؛ در هر زمان فقط یک پروفایل، انتخاب و توقف/راه‌اندازی دستی توسط مالک. هیچ دسترسی اضافه یا تغییر فاز یک.|
|پروفایل DEV17 POST گردشگری پیشین|HISTORICAL / ROLLBACK_REFERENCE؛ LIVE_POST_SCENARIO_PASS|شاهد زنده ۲۰ شعبه، ۱۲۰ فیلد، ۳ HTTP 200/TLS و تسویه و پاک‌سازی؛ بازگشت فقط با تصمیم مالک.|
|پروفایل محلی shahab-local.yaml → Backend فاز ۲ / SessionV2، DEV17 و اختیار C02 برای GET گردشگری|HISTORICAL / ROLLBACK_REFERENCE؛ LIVE_GET_SCENARIO_PASS|شاهد زنده ۲۶ دسامبر: ۶ فراخوانی، ۶ درخواست، ۳۴۷۹۰۳ بایت، تسویه و تکمیل ۶/۶؛ مسیر کوتاه ازدواج ۳۰۲ و ادامه فراخوانی احراز شد. نه پذیرش کل P04 یا تولید؛ بازگشت فقط با تصمیم مالک.|
|پروفایل محلی shahab-local.yaml → Backend فاز ۲ / SessionV2، نامزد اصلاح Redirect گردشگری DEV15|HISTORICAL / ROLLBACK_REFERENCE|مصوبه تاریخی ۲۵ دسامبر؛ پس از انتخاب DEV17 مسیر جاری نیست. سابقه و دستور بازگشت فقط با تصمیم مالک محفوظ است.|
|نامزد آزمایشی ثبات ۱۸۰ ثانیه‌ای ۲۴ دسامبر، قبل از اصلاح Redirect|HISTORICAL / ROLLBACK_REFERENCE|نسخه قبلی با دو خواندن زنده موفق و رد لینک کوتاه؛ برای راه‌اندازی جاری پس از انتخاب مالک استفاده نشود.|
|نامزد T20 با سقف ۶۰ ثانیه|HISTORICAL / ROLLBACK_REFERENCE|نسخه پیشین و شواهد کنترل‌شده محفوظ‌اند؛ پس از انتخاب نامزد ۱۸۰ ثانیه‌ای، برای راه‌اندازی جاری استفاده نشود.|
|نامزد پیشین shahab-local.yaml → Backend فاز ۲ / SessionV2|HISTORICAL / ROLLBACK_REFERENCE (پس از انتخاب مالک)؛ EXPERIMENTAL_CANDIDATE تاریخی؛ از نظر ایستا نامزد معتبر، پذیرش زنده مجدد UNKNOWN|پذیرش این نامزد مشخص: گردشگری، خواندن عمومی GET، محیط LOCAL و کنترل‌های موجود؛ شاهد پذیرش تولید، POST یا سایر بانک‌ها نیست. این محدودیت به دامنه پذیرش همین نامزد مربوط است، نه ممنوعیت توسعه یا آزمون مجاز پروفایل سایر بانک‌ها.|
|مسیر عملیاتی پذیرفته‌شده|NOT_ESTABLISHED|پس از پذیرش زنده مستقل، ثبت نسخه و تأیید مالک قابل تعیین است. خودکار به وضعیت Operational ارتقا نمی‌یابد.|
|مسیر تولیدی|NOT_ESTABLISHED|نیازمند معماری و قبول مستقل تولید؛ هویت و سیاست واقعی Backend و مسیر اجرایی مستقل از فروشنده مدل/تونل.|
|مسیرهای قبلی PR24/PR27 و manifest دستی|HISTORICAL / RETIRED_FOR_OPERATIONAL_USE|حفظ شواهد تاریخی و استفاده محدود در مأموریت رگرسیون مجازِ جداگانه؛ نه راه‌اندازی مسیر محصول.|

**نسخه اجرایی جاری G53 — DEV24 واحد / Backend R15؛ مالک ۱۲:۲۵:۲۹ تهران ۲۹ دسامبر ۲۰۲۶ تصویب کرد، همه هفت CI سبز و پذیرش زنده دامنه مصوب PASS؛ ادغام سورس مشروط به تأیید مالک.**

[هویت دقیق و سه سند تازه](https://github.com/Brotherlouiee/shahab-phase2-recovery/blob/dd08238ee9ea6ee1bb6abbc7a07c2cf41b4fc2c1/reports/G47-G53/G53_DEV24_R15_TIMEOUT_REMEDIATION_IDENTITY.json)؛ [CI exact](https://github.com/Brotherlouiee/shahab-phase2-recovery/blob/3bfaa9979b360961595e64cb4b959081db9cfa91/reports/G47-G53/G53_DEV24_R15_CI_WITNESS.json)؛ [Core PR44](https://github.com/Brotherlouiee/shahab-mcp/pull/44) و [Backend PR309](https://github.com/Brotherlouiee/shahab-demo/pull/309) هنوز ادغام نشده‌اند. مهلت مستقل منبع اول با مهلت Host اشتباه گرفته نمی‌شود؛ ادامه فقط برای مقصد مستقل مجاز با reserve واقعی، خطای timeout تسویه‌شده صفر بایت با ledger تطبیق و پاسخ جزئی صریح. خطای اختیار و شواهد جعلی fatal، بدون بازپخش یا افزایش بودجه. نوع دقیق خطای خارجی قدیمی ثبت نشده بود؛ رگرسیون نقض نرم‌افزاری اثبات شد.

|جزء|هویت دقیق مصوب جاری|
|---|---|
|Core DEV24|head `f3c710bfce0921f9f653b4df3c0bc92d1316313a`؛ Wheel `e7c034cd16ad52bf8cf06d9b7ca64751bb65050155db635101b2c5ae543ebe0e`؛ manifest `238b18df01336b7d996713f2ad5d49580ee6a51bcbedcc62395ac37c44c0870b`؛ lock `c70052ccecf6429ee41942dd4c249364e01c73df21fdf06eaddc4173aec3e8a0`؛ ۵۵ مورد exact، تنها نصب DEV24 و runner.verify PASS.|
|Backend R15|head `f53bb2978ac3265974e3a825d4eb81faa3902c30`؛ app `6828a52e2b243eef504ae3a18b9350a068a01da80668bdda13c0e300fe9f195f`؛ publisher `1a8f85c3251079bc26558f3fc460ae1a234c3ceccdf79e073978dc6583805cc7`.|
|سامان GET|پروفایل ثابت `0b63855a7a924c2c4bbe818c341eca183fc13af1e1c7f215bfd4d88bd5a5be90`؛ نشر `b16d9c38169a07cc71cfa9a7ec0e62401483141d3b39e255b3ba516f2b940ee5`، همان C02 و بودجه ۲۴/۴۸/۱۰۰MB برای چندمنبعی و نسل ۲۴۰ثانیه.|
|گردشگری GET|پروفایل ثابت `c1d95be8e5006d6e94cf4bed1a7a928893053a1eea8b3bfa9bd4b804c4297b72`؛ نشر `16fef3f2bb91afdc354ea596f63cd5764d89bf670ebeb83553e0c1c468c887e2`، همان C02 ۱۲/۲۴/۸۰MB.|
|گردشگری POST|پروفایل استاندارد خواندنی شعب اصفهان `f77616be38afb6993fb1186264acb99a502847f2fdc7d9694bd989bbfea83f9b`؛ نشر `fb528cd68e8ee36d0df01910f025c938843719bb47516a546b99b28fd8e507b2`، فیلتر ۴/۱۰۶، بودجه پیشین ۱/۳/۳MB، انقضای مطلق قرارداد ۱۴:۳۰ تهران؛ فقط پس از پایان و تسویه GET با revision امضاشده تازه جایگزین، بدون Restart و بدون دو پروفایل هم‌زمان همان بانک.|
|رجیستری|revision ۱۵ GET امضاشده SHA256 `b85dc7f8fbf8af8e6f4402d7b7376e8562d1dedf59b192b766de909536116998`، سپس بعد از تسویه دو بانک revision ۱۶ POST امضاشده SHA256 `fd1201f31d35734e7f9f98920d12d691a386c10b6d30789309642e39ddb0a25d`، durable ۱۶؛ GET گردشگری بازنشسته و POST دقیق مصرف‌شده، سامان تا انقضا `2026-12-29T13:25:29+03:30` یا لغو معتبر، پس از آن هیچ اجرای تازه با این نشر. [snapshot POST](https://github.com/Brotherlouiee/shahab-phase2-recovery/blob/7722cf89ba7a190568f0d162e5265a3b3ee69f70/reports/G47-G53/G53_DEV24_R15_SIGNED_POST_SNAPSHOT.json).|
|YAML و کلید|همان YAML G50 SHA256 `f18701b47acdbe4f079721030438ece9af1de0edc9745d972c7b7acd0e8adc20`، همان پورت 18770 و کلید و فرمان واحد بخش ۴؛ FigCraft مستقل.|


**نسخه تاریخی آزموده‌شده G52 — همان Core DEV21 و Backend R13؛ هر سه PR ادغام شدند؛ نشرهای تاریخ گذشته فقط شاهد و بازگشت مصوب.**

[PR304 Backend](https://github.com/Brotherlouiee/shahab-demo/pull/304) head `47060bc72f60a2ff72bd21487de6bf683391601e` روی شاخه PR269، چهار CI سبز و ۲۹/۲۹ کنترل SessionV2/G52 exact نهایی. [شاهد واقعی R12/DEV21](https://github.com/Brotherlouiee/shahab-phase2-recovery/blob/9c91cabe0d6e345e5aa224887658e2eb57158fd6/reports/G47-G53/G52_DEV21_NEAR_LEASE_FAILURE.json): ۱۴ درخواست واقعی، انتقال فهرست timeout ولی trace موفق، انتخاب ابزار جایگزین بدون بازپخش، detail نزدیک پایان نسل رد پیش از شبکه و receipt تسویه‌شده اما ناقص؛ در fixture واقعی Host مهلت باقیمانده کمتر از timeout موجود منجر به رد reserve بدون dispatch شد. R13 پیش از انتخاب GET واقعی، مهلت فنی را با timeout معتبر پروفایل مقایسه و در صورت ناکافی بودن، با اختیار و حسابداری تجمعی همان درخواست نسل تمیز را تسویه و تجدید می‌کند. metadata محلی بدون renewal زودهنگام، خطاهای واقعی و بودجه/اختیار پایان‌یافته fail-closed، هیچ سقف جدید، حلقه یا replay. Core DEV21، Launcher و ناشر R12 ثابت.

|جزء|هویت دقیق تاریخی G52|
|---|---|
|Core DEV21|همان head PR43 و Wheel/manifest/lock/Host جدول تاریخی DEV21 زیر؛ **همان یک نصب، بدون نصب یا build تازه**.|
|Backend R13|app SHA256 `cc82cd1c04ecd5d4098b1f3e751de3934d0cfd63b72a9e9e36892f7baca4db87`؛ ناشر ثابت SHA256 `d13120f7caee5ecc4b30dad3b236b288bed1abdc3e88cacba2fc1f893905da10`. تنها یک فایل app تغییر؛ همان checkout.|
|سامان|پروفایل ثابت `0b63855a7a924c2c4bbe818c341eca183fc13af1e1c7f215bfd4d88bd5a5be90` و [سیاست exact R13](https://github.com/Brotherlouiee/shahab-phase2-recovery/blob/76207e96924db16d432f3618d30dea7900fe347c/development-pins/g52/saman-policy-r12.proposed.json) SHA256 `76bde63a7534de3fbc2a52e56a9b17248912cfa81e6f4d2fcb113a2dea672cfa`، همان نسل ۲۴۰ ثانیه و بودجه ۳۶۰۰s/۲۴/۴۸/۱۰۰MB برای چندمنبعی.|
|گردشگری|پروفایل ثابت `c1d95be8e5006d6e94cf4bed1a7a928893053a1eea8b3bfa9bd4b804c4297b72` و [سیاست exact R13](https://github.com/Brotherlouiee/shahab-phase2-recovery/blob/c4866e3b5d1dcd736a08d142a081744c1ab6f3a7/development-pins/g52/tourism-policy-r12.proposed.json) SHA256 `87d90c94f5435714c2941f05b62ff989ba2d5712cf53413c92d5fcf837705970`، همان قواعد و بودجه ۱۲/۲۴/۸۰MB و نسل ۳۶۰۰ ثانیه.|
|YAML و کلید|همان YAML G50 SHA256 `f18701b47acdbe4f079721030438ece9af1de0edc9745d972c7b7acd0e8adc20` و همان کلید عمومی مدیریت SHA256 `ffd9966302c5786bcaffc3ecb0ac1367f2d4e7883a4db3fda07f2d45e032adce`؛ هیچ تغییر کلید، پورت، فرمان یا FigCraft.|
|رجیستری|snapshot امضاشده revision ۱۲ SHA256 `7276617be8a52010633a0c287251c9f88811b995d3ddbee55e74f9b63b853b8a`، انقضای مطلق 2026-12-29T02:50:40+03:30 یا لغو؛ revisionهای قبلی فقط تاریخی. [پیش‌پرواز ناشر واقعی](https://github.com/Brotherlouiee/shahab-phase2-recovery/blob/a11e65fd91a5e8c8afd3e44b85f097a580071dee/reports/G47-G53/G52_DEV21_R13_PREFLIGHT_WITNESS.json)، ۳۳۰/۱۰۵ route و صفر شبکه، نصب یگانه DEV21 و تأیید app R13؛ رجیستری قبل از جایگزینی revision ۱۱؛ در آزمون زنده durable revision ۱۲ احراز شد.|

**نامزد تاریخی G52 — یک Core DEV21 و Backend R12 (پس از CI، مالک ساعت ۰۱:۲۰:۳۲ تهران ۲۹ دسامبر ۲۰۲۶ تصویب کرد؛ شاهد تاریخی).**

[PR43 Core](https://github.com/Brotherlouiee/shahab-mcp/pull/43) head `9bb085de343a2600895c623a0370c43067a7a9a7` روی شاخه توسعه PR22؛ [PR304 Backend](https://github.com/Brotherlouiee/shahab-demo/pull/304) head `05471e9df4098076a1d5ef4f2be1a487743f6ba5` روی شاخه PR269 فقط pin و رگرسیون. شش CI هر دو مخزن سبز. [شاهد واقعی شکست طبیعی R12/DEV20](https://github.com/Brotherlouiee/shahab-phase2-recovery/blob/1a9ed93b49b483ad0ab3c0e064ce54f9869635aa/reports/G47-G53/G52_R12_NATURAL_GENERATION_FAILURE.json): ۱۸ درخواست و هشت فراخوانی موفق، رد فراخوانی نهم در پایان واقعی نسل، رسید تسویه‌نشده؛ Host پایان طبیعی بیکار را failure ثبت می‌کرد. DEV21 فقط پایان طبیعی بیکار GET را بدون رزرو/IPC/مجوز/جریان معلق به‌شکل امن بازنشسته می‌کند؛ admission مجوز منقضی و شکست واقعی همچنان fail-closed. نسخه DEV21 جایگزین تنها نصب قبلی، نه موازی. Backend app و ناشر R12 ثابت، پروفایل بانک و قواعد بودجه مصوب بدون تغییر.

|جزء|هویت دقیق مصوب جاری|
|---|---|
|Core DEV21|Wheel `9a39cd792f7b10c1124a34f77a097ed732cc922cc976a843b1e3d293018ee358`؛ manifest `73faf3d41db8dca4220eb773648405d72e809d2cd60eb515a9cab5ff25b0cce9`؛ lock `b2942726afe3264ab8e2278ecc0f3ab82b82f135f278428dc7d553b401cf94ef`؛ ۵۰ ورودی و دو build بیتی برابر. Host SHA256 `f8ba27e723c4a3387dc715e3e54b5caa5572a6e56ed58b3f597de2878c482b84`. همان venv، حذف نصب DEV20 هنگام جایگزینی؛ آثار قدیمی فقط برای بازیابی.|
|Backend R12|app SHA256 `93ce2a3761f0fdfcb5676cea1c227bf4b077a16190e5c7c320e025a1ac4faa22` و ناشر SHA256 `d13120f7caee5ecc4b30dad3b236b288bed1abdc3e88cacba2fc1f893905da10`، هیچ تغییر اجرایی نسبت به R12 قبلی.|
|سامان|پروفایل ثابت `0b63855a7a924c2c4bbe818c341eca183fc13af1e1c7f215bfd4d88bd5a5be90`، [سیاست exact DEV21](https://github.com/Brotherlouiee/shahab-phase2-recovery/blob/a43dbfa5a7a665da523a9a6f568ca8bb7350b148/development-pins/g52/saman-policy-r12.proposed.json) SHA256 `c4541f05d966e151488dda4ee93945045f74609f87b79c6132776b702ad7d507`؛ عمر Worker ۲۴۰ ثانیهٔ قابل renouvel طبق تصمیم ۰۱:۰۳:۳۱، عمر کل اختیار ۳۶۰۰ ثانیه و بودجه مصوب مستقل بدون تغییر (چندمنبعی ۲۴/۴۸/۱۰۰MB، تماس ۸/۱۲/۵۰MB).|
|گردشگری|پروفایل ثابت `c1d95be8e5006d6e94cf4bed1a7a928893053a1eea8b3bfa9bd4b804c4297b72`، [سیاست exact DEV21](https://github.com/Brotherlouiee/shahab-phase2-recovery/blob/7cabad8e324e55e0e294dec0bfa6728197f86297/development-pins/g52/tourism-policy-r12.proposed.json) SHA256 `668e2a74a696816acaa60a9cb53197f76cd0234574b6b9353c04537f192edb9f`؛ ۱۲/۲۴/۸۰MB و نسل قبلی بدون تغییر.|
|YAML و کلید|همان YAML G50 SHA256 `f18701b47acdbe4f079721030438ece9af1de0edc9745d972c7b7acd0e8adc20` و همان کلید عمومی مدیریت SHA256 `ffd9966302c5786bcaffc3ecb0ac1367f2d4e7883a4db3fda07f2d45e032adce`، بدون تغییر پورت، کلید، فرمان یا FigCraft.|
|رجیستری|snapshot امضاشده revision ۱۱ SHA256 `49a8a3abc7762ddba09559f26fbe451cd777ade7f342d364c8249fd2ccc93224`، انقضای مطلق 2026-12-29T02:20:32+03:30 یا لغو؛ نسخه‌های قبلی فقط تاریخی. [شاهد امضا و بررسی ۵۰ ورودی](https://github.com/Brotherlouiee/shahab-phase2-recovery/blob/ac49fcdffd294b7627e8078eccd34204907a3fb4/reports/G47-G53/G52_DEV21_SIGNED_SNAPSHOT.json)، پیش‌پرواز ناشر actual بعد از تعویض همان نصب و پیش از شروع مالک الزامی. هیچ replay.|

**نامزد تاریخی G52 — یک Core DEV20 و Backend R12 در همان checkout (CI و پیش‌پرواز PASS؛ شاهد تاریخی).**

مالک ۲۹ دسامبر ۲۰۲۶ ساعت ۰۰:۳۹:۵۸ تهران دو سیاست reusable و جایگزینی مشروط را تأیید کرد؛ پس از اصلاح دو خطای CI سطح گسترده، ساعت ۰۰:۴۴:۵۰ هویت دقیق اصلاح‌شده را تأیید کرد. [PR304](https://github.com/Brotherlouiee/shahab-demo/pull/304) روی شاخه توسعه PR269، head `79ac3941691ad450214d84efc36f7784634f997d`، چهار CI سبز و ۲۷/۲۷ رگرسیون هدفمند نسخه اصلاح‌شده. تفکیک نسل فنی از اختیار درخواست، تسویه و تعویض نسل فقط در صورت نیاز و انتخاب ایجنت، حسابداری تجمعی همان درخواست، رد بی‌خطر انتخاب نامعتبر قبل از dispatch؛ لغو، انقضا، ابهام و شکست واقعی همچنان fail-closed. Core/Launcher واحد بدون تغییر؛ هیچ سقف ثابت تازه یا replay.

|جزء|هویت دقیق مصوب جاری|
|---|---|
|Core DEV20 و Launcher|همان Wheel/manifest/lock جدول G51؛ هیچ نصب موازی یا Wheel جدید.|
|Backend R12|app SHA256 `93ce2a3761f0fdfcb5676cea1c227bf4b077a16190e5c7c320e025a1ac4faa22` و ناشر SHA256 `d13120f7caee5ecc4b30dad3b236b288bed1abdc3e88cacba2fc1f893905da10`؛ چهار فایل app و ناشر در همان checkout واحد. R11 صرفاً مرجع بازگشت.|
|سامان|پروفایل ثابت `0b63855a7a924c2c4bbe818c341eca183fc13af1e1c7f215bfd4d88bd5a5be90`؛ [سیاست reusable](https://github.com/Brotherlouiee/shahab-phase2-recovery/blob/3b8e69ea6c7ed7433f72bfa5654b08987383dd74/development-pins/g52/saman-policy-r12.proposed.json) SHA256 `7cbf811ea7c07c812d9fa805c05b09d201fd3022d3798abf4665214935aea884`، تماس ساده ۸/۱۲/۵۰MB و چندمنبعی و fallback مصوب ۲۴/۴۸/۱۰۰MB.|
|گردشگری|پروفایل ثابت `c1d95be8e5006d6e94cf4bed1a7a928893053a1eea8b3bfa9bd4b804c4297b72`؛ [سیاست reusable](https://github.com/Brotherlouiee/shahab-phase2-recovery/blob/8d030dba0d3608738ded25d75ae4083177bab658/development-pins/g52/tourism-policy-r12.proposed.json) SHA256 `b23878db3cbe36981a201d42fcb06486e880d56849875503d271cc8472c45a9b`، ۱۲/۲۴/۸۰MB. هر سؤال ارزیابی مستقل Backend؛ تعداد ابزار از نیاز واقعی و تصمیم ایجنت.|
|YAML و کلید|همان YAML G50 SHA256 `f18701b47acdbe4f079721030438ece9af1de0edc9745d972c7b7acd0e8adc20` و همان کلید عمومی مدیریت SHA256 `ffd9966302c5786bcaffc3ecb0ac1367f2d4e7883a4db3fda07f2d45e032adce`، بدون تغییر کلید/پورت/فرمان.|
|رجیستری|snapshot امضاشده revision ۹ SHA256 `e7e2030f1cc8d7a51113374f6e16d8f74cf817c226ae74b65210bcc39e43b04d`، دو نشر مستقل، انقضای مطلق 2026-12-29T01:44:50+03:30. revision ۸ منقضی و پنج marker تاریخی حفظ؛ هیچ بازپخش.|
|شاهد|[پیش‌پرواز واقعی ناشر](https://github.com/Brotherlouiee/shahab-phase2-recovery/blob/f92f03b66ea93d5c9613ce8a2eb0ea9a5e19747d/reports/G47-G53/G52_R12_PREFLIGHT_WITNESS.json)، ۳۳۰/۱۰۵ route، ارزیابی سه نمونه بودجه مستقل ۱۲/۴۸/۲۴ درخواست، صفر شبکه؛ رجیستری فعال قبل از جایگزینی revision ۸. پذیرش واقعی G52 هنوز باز است.|

**نسخه پذیرفته‌شده اصلاح مستقل C02 پیش از G52 — Core واحد DEV20 ثابت، Backend R11 و سیاست reusable سامان (پذیرش زنده و دو رفتار لغو و انقضای طبیعی PASS).**

مالک ۲۸ دسامبر ۲۰۲۶ ساعت ۲۳:۳۳:۴۶ تهران تفکیک چرخه انتشار بانک و صدور اختیار هر سؤال را تصویب و ساعت ۲۳:۵۰:۳۷ همان روز سیاست یک‌باره دقیق سامان و جایگزینی R11 پس از CI را تأیید کرد. [PR301](https://github.com/Brotherlouiee/shahab-demo/pull/301) مقصد شاخه توسعه PR269، چهار CI سبز و ۹۳ رگرسیون آفلاین Windows. نشر معتبر تا لغو یا انقضای مطلق باقی می‌ماند؛ Backend در هر سؤال به‌طور مستقل قواعد مصوب بودجه را ارزیابی، C02 و SessionV2 تازه صادر و در همان رسید حسابداری ثبت می‌کند. انتشار قدیمی یک‌بارمصرف به reusable تبدیل نمی‌شود؛ کنترل scope، حساب، بودجه، TTL، لغو و تسویه محفوظ. سیاست قاعده‌محور این محدوده به معنی ارزیاب semantic کامل یا آستانه‌های تولیدی نیست.

|جزء|هویت تاریخی آزموده‌شده؛ نشر reusable لغوشده|
|---|---|
|Core واحد DEV20|همان head PR42 و Wheel/manifest/lock جدول G51؛ هیچ نصب یا Wheel تازه.|
|Backend R11|head `171314b123177ea2fea3a521648337840fb46de5`، app SHA256 `91246c93a8c669d3ef9abae6f9c7adf491dba491d052cb839cc810163a76f4ef`، ناشر SHA256 `b667630ea095532d8b4cf3ae09cd463a9b18913b0e21c962265814d186dd5293`؛ فقط سه فایل app و ناشر در همان checkout موجود تغییر می‌کند. R10 قبلی صرفاً برای بازیابی.|
|سامان|همان پروفایل G51 digest `0b63855a7a924c2c4bbe818c341eca183fc13af1e1c7f215bfd4d88bd5a5be90`؛ [سیاست مستقل reusable مصوب](https://github.com/Brotherlouiee/shahab-phase2-recovery/blob/ac103080e7aa77712d47930d2e78b8026e22a70b/development-pins/c02-reusable/saman-policy-r11.proposed.json) SHA256 `6884b25e4761b0b3f336fabb2e70d13158485a73825f378f987b830ef93a5361`. قواعد بودجه مصوب: تماس ساده ۸ واحد/۱۲ درخواست/۵۰MB؛ نیاز چندمنبعی و fallback صریح ۲۴ واحد/۴۸ درخواست/۱۰۰MB. ابزار، آرگومان و تعداد انتخابی عامل تحمیل نمی‌شود.|
|YAML و کلید|همان YAML G50 SHA256 `f18701b47acdbe4f079721030438ece9af1de0edc9745d972c7b7acd0e8adc20` و همان کلید عمومی مدیریت SHA256 `ffd9966302c5786bcaffc3ecb0ac1367f2d4e7883a4db3fda07f2d45e032adce`؛ کلید خصوصی و YAML منتشر نشده‌اند.|
|رجیستری|revision ۶ فقط سامان SHA256 `99258e41bbe6b46a80e348bedb9ba2d5a346d6544e398c835f2036f1d7eabb80`؛ revision ۷ حذف سامان برای احراز لغو SHA256 `456434afe4e75fd20e914abfc231c0ea37414a65522224c5a1f6b56431a536f1`. انتشار معتبر تا 2026-12-28T21:20:37+00:00 یا لغو؛ پنج marker تاریخی حفظ، هیچ بازپخش. revision ۷ در آزمون زنده بدون Restart اعمال شد؛ revision ۶ از اعتبار خارج شده و انتخاب دوباره آن ممنوع است.|
|شاهد|[پیش‌پرواز ناشر و snapshot امضاشده](https://github.com/Brotherlouiee/shahab-phase2-recovery/blob/c7d56fdb32685bc3017ee2e3aa5f28e0404fcd40/reports/G47-G53/C02_R11_REUSABLE_POLICY_PREFLIGHT.json): ۳۳۰ route واقعی، سه C02 و SessionV2 مستقل با بودجه ۱۲/۴۸/۱۲، لغو revision ۷، صفر شبکه؛ رجیستری واقعی هنوز revision ۵. پذیرش واقعی در شاهد زیر احراز شد.|

**نتیجه واقعی R11 (PASS در دامنه انتشار پایدار و C02 مستقل):** مالک ساعت ۲۳:۵۷:۱۸ تهران شروع دستی را اعلام کرد. سه سؤال طبیعی سامان (تماس و نشانی، تسهیلات سرمایه در گردش و شرایط، اداره تجریش) با یک publicationIdentity ثابت، سه assessment digest و سه session/receipt مستقل؛ بودجه درخواست ۱۲،۴۸،۱۲ و هزینه ۸،۲۴،۸ واحد؛ شمار واقعی ۲،۱۳،۲ درخواست تازه HTTP200/TLS verified/live، ۵ فراخوانی، ۵/۵ هش و طول پاسخ برابر trace، سه receipt settled/completed/evidence_complete. سامان پس از هر نشست بسته‌شده در inventory باقی ماند؛ snapshot ۷ لغو مصوب در همان PID تونل 15064 و Backend 13460 اعمال شد، درخواست تازه پیش از ایجاد نشست/dispatch با scope_or_execution_denied رد و هیچ receipt یا trace تازه ایجاد نشد. پنج marker تاریخی بدون تغییر. ۵ GET مستقل رسمی جدا از ۱۷ درخواست عامل؛ ۲۶/۲۷ گزاره پیشنهادی تطبیق؛ نسبت شماره 021-61974000 به اداره تجریش اثبات نشد (کارت رسمی فقط نشانی و نمابر 021-61974001 را دارد). انتساب حدسی تلفن ممنوع؛ این محدودیت داده جدا از پذیرش چرخه اختیار است. [شاهد واقعی](https://github.com/Brotherlouiee/shahab-phase2-recovery/blob/7572efebfe878fd6e07ef2341c111de6357c4f2e/reports/G47-G53/C02_R11_LIVE_WITNESS.json)، [پاسخ‌های واقعی](https://github.com/Brotherlouiee/shahab-phase2-recovery/blob/4f24635f7be3ef15c5ec592aaaa549fce86332d1/reports/G47-G53/C02_R11_LIVE_AGENT_RESULTS.jsonl). **نشر سامان لغوشده است؛ هیچ راه‌اندازی تازه یا انتخاب مجدد با همین digest مجاز نیست.** انقضای طبیعی شواهد مستقل جداگانه زیر را نیز دارد؛ G52 در نامزد جاری بالا دنبال می‌شود، G53 آغاز نشده است.

**آزمون جداگانه انقضای طبیعی R11 (PASS):** مالک ساعت ۰۰:۱۱:۴۲ تهران ۲۹ دسامبر همان سیاست مصوب و پروفایل سامان را برای انتشار تازه و اعتبار واقعی ده‌دقیقه‌ای تأیید کرد؛ فقط approval_ref و digest نشر جدید، snapshot امضاشده revision ۸ SHA256 `6c9761993d9ea2247ae3cbc88a81192817c989ddb4e7f0ffc50b598d80a8b33f` و publication digest `65d7590faafbdd09b3a459cc2233dc6860376cfa0a55886bc65c0f2f5addc826`؛ انقضای مطلق 2026-12-28T20:51:42+00:00. در همان process و R11/DEV20، قبل از انقضا سؤال طبیعی تماس با انتخاب مستقل sb_contact و channel_type=phone، ۲ HTTP200/TLS تازه، ۱/۱ هش و طول برابر trace، receipt settled/completed/evidence_complete، بانک پس از پایان نشست موجود. پس از عبور ساعت واقعی میزبان از انقضا و در حالی که توکن حساب هنوز معتبر بود، list_routes بدون بانک و submit_question تازه با scope_or_execution_denied رد شد؛ هیچ نشست، receipt، trace یا dispatch تازه. snapshot ۸ و SHA ثابت، پنج marker تاریخی، PID تونل 15064 و Backend 13460 ثابت، بدون لغو یا Restart. [شاهد واقعی قبل](https://github.com/Brotherlouiee/shahab-phase2-recovery/blob/d14e5c090e9aa23c0f5c6cad30fccb53d34ef410/reports/G47-G53/C02_R11_EXPIRY_BEFORE.json) و [شاهد واقعی بعد](https://github.com/Brotherlouiee/shahab-phase2-recovery/blob/1c66fc02c0d25f6a67c04de26168d03246a01426/reports/G47-G53/C02_R11_EXPIRY_AFTER.json). نشر revision ۸ اکنون منقضی است؛ باقی‌ماندن snapshot در فایل به معنی اعتبار نیست. هیچ انتخاب/اجرای دوباره با digest لغوشده revision ۶ یا منقضی revision ۸ مجاز نیست.

**نامزد پذیرفته‌شده G51 — Core واحد DEV20، Backend R10 ثابت (شاهد تاریخی؛ دو C02 مصرف‌شده).**

مالک ساعت ۲۳:۰۶:۱۵ تهران ۲۸ دسامبر ۲۰۲۶ توقف شهاب، دو C02 دقیق و جایگزینی DEV20 پس از تمام CIهای سبز را تصویب کرد. [PR42 Core](https://github.com/Brotherlouiee/shahab-mcp/pull/42) روی شاخه توسعه PR22؛ [PR298 Backend](https://github.com/Brotherlouiee/shahab-demo/pull/298) فقط pin دقیق Core و آزمون روی شاخه PR269. هر دو نامزد با CI سبز Windows/Linux و رگرسیون Backend موفق. نسخه DEV19 از همان venv حذف و فقط DEV20 نصب شد؛ Wheel تاریخی برای بازیابی حفظ شده نه نصب موازی. پروفایل سامان فقط selector نشانی واقعی و alias فارسی دسته موجود را توصیف می‌کند؛ پروفایل گردشگری ثابت، کنترل اختیار و Host unchanged؛ هیچ مسیر موازی یا کلید جدید ایجاد نشده است.

|جزء|هویت تاریخی آزموده‌شده G51|
|---|---|
|Core واحد DEV20|head PR42 `49745a617cd2a9a30e1b40cde45627ca02bc1f64`، Wheel `e3db677be1e725474a9b5569322e126ee0cc8b01799b7e52dc627694a94a1695`، manifest `8f68bee508b5fc24bef0fcbc05bf0aec821f2318169cf5f35d67f5b834443a3f`، lock `dea415d387b191a492f640eae951cbadb4b8081e5f1c9022088d9f33d53a8fea`؛ ۵۰ ورودی و دو build بیتی برابر، یک نصب در همان venv.|
|Backend R10|head PR298 `411a96c008872454e0990c9efd81876e2b0bf60c`؛ app `370220fa8d89818e0b351cf3206d09090854a85a7540c8718efe3c829c80c2db`، publisher ثابت `57b2a0033461658f127ffcd99b9b38f1d18c1997efffa7c1c39bfac5ed470999`.|
|سامان|پروفایل واقعی اصلاح‌شده `0b63855a7a924c2c4bbe818c341eca183fc13af1e1c7f215bfd4d88bd5a5be90`؛ C02 تازه `e8452b70842e54533fd9bda49ae6032f974cf32a3ff1463fa4897bf6cb37cd50`، ۲۴ واحد هزینه/۴۸ درخواست/۱۰۰MB.|
|گردشگری|پروفایل ثابت `c1d95be8e5006d6e94cf4bed1a7a928893053a1eea8b3bfa9bd4b804c4297b72`؛ C02 تازه `b1ba40856cb320ca6462962493ad41b8892968df10a5ab66e7ef1d1425535947`، ۱۲ واحد هزینه/۲۴ درخواست/۸۰MB.|
|YAML و کلید|همان YAML G50 SHA-256 `f18701b47acdbe4f079721030438ece9af1de0edc9745d972c7b7acd0e8adc20` و همان کلید عمومی مدیریت با SHA-256 `ffd9966302c5786bcaffc3ecb0ac1367f2d4e7883a4db3fda07f2d45e032adce`؛ هیچ کلید خصوصی یا محتوای YAML منتشر نشده است.|
|رجیستری|snapshot امضاشده revision ۵ SHA-256 `b549587e0a41b8101f50d725eaed7b98330466b41b003e41384a05c8d14daf9a`؛ دو نشر مستقل، انقضای مطلق 2026-12-28T20:36:15+00:00؛ revision ۴ و همه markerهای مصرف G50 محفوظ؛ revision ۵ تاریخی مصرف شده و برای انتخاب یا راه‌اندازی تازه مجاز نیست.|
|شواهد|[هویت دقیق](https://github.com/Brotherlouiee/shahab-phase2-recovery/blob/48d50ca6d119984f589195a9750001a28eb5fa88/reports/G47-G53/G51_DEV20_R10_PROPOSED_IDENTITY.json)، [پیش‌پرواز ناشر واقعی](https://github.com/Brotherlouiee/shahab-phase2-recovery/blob/f10db06b0eeae78d01d2bf208bd4f3fc32bbe25a/reports/G47-G53/G51_DEV20_R10_PREFLIGHT_WITNESS.json) هر دو binding و ۳۳۰/۱۰۵ مسیر بدون شبکه؛ گیت زنده در شاهد زیر احراز شد.|

**نتیجه واقعی G51 DEV20/R10:** مالک ساعت ۲۳:۱۳:۵۶ تهران ۲۸ دسامبر ۲۰۲۶ شروع دستی را اعلام کرد. ایجنت ۱۵ ابزار هر بانک و schemaهای واقعی را کشف کرد؛ سؤال طبیعی سامان با query «وام» دسته موجود loans را برگرداند (metadata محلی بدون شبکه، نه داده تازه بانکی)، سپس شناسه دسته و خدمت واقعی از نتایج انتخاب شد، هفت گزینه سرمایه در گردش و شرایط/مدارک واقعی، دو نشانی دقیق ادارات مرکزی و شماره تماس رسمی استخراج شدند، بدون متن منو. سؤال طبیعی گردشگری، انتخاب مستقل خدمت خرید کالای بادوام و جزئیات واقعی مبلغ، مدت، شرایط و مدارک. ۱۷ درخواست تازه HTTP200/TLS (۱۵ سامان، ۲ گردشگری)، ۶ فراخوانی، ۶/۶ هش و طول پاسخ برابر trace، دو receipt settled/completed/evidence_complete؛ ۵ GET مستقل رسمی جدا از ۱۷ درخواست و ۴۷/۴۷ گزاره تطبیق. [شاهد واقعی G51](https://github.com/Brotherlouiee/shahab-phase2-recovery/blob/02dc60bedd9a2fbafa1ce90e79feb89105887020/reports/G47-G53/G51_DEV20_R10_LIVE_WITNESS.json). یک نصب DEV20 و Backend R10 ثابت؛ دو اختیار تازه مصرف‌شده، markerهای سه اختیار G50 محفوظ، inventory نهایی خالی. **راه‌اندازی دوباره یا بازپخش هر دو C02 G51 ممنوع است.** G52 و G53 نیازمند احراز مستقل و انتشار معتبر طبق چرخه R11 هستند، نه تأیید دستی برای هر سؤال.

**نامزد پذیرفته‌شده G50 — Core DEV19 ثابت، Backend R10، مدیریت پویای انتشار (شاهد تاریخی؛ سه C02 مصرف‌شده).**

مالک ساعت ۲۲:۲۵:۲۹ تهران ۲۸ دسامبر ۲۰۲۶ توقف شهاب، سه C02 دقیق، کلید مدیریت محلی محافظت‌شده و جایگزینی R10 پس از تطبیق مرجع را تصویب کرد. [PR295 Backend](https://github.com/Brotherlouiee/shahab-demo/pull/295) روی شاخه توسعه PR269، چهار CI سبز و پنج آزمون هدفمند؛ پذیرش زنده زیر انجام شد. همین رجیستری ناشر Backend با snapshot امضاشده مالک و کلید عمومی pinشده، تعویض اتمی binding، لغو نشست نسخه حذف‌شده و حفظ اختیارهای ثابت را انجام می‌دهد. هیچ ابزار مدیریت ایجنت یا سرویس احراز هویت جدا اضافه نشده است. کلید خصوصی فقط تحت DPAPI و ACL مالک نگهداری می‌شود؛ هیچ کلید یا YAML خصوصی منتشر نشده است.

|جزء|هویت آزموده‌شده تاریخی R10|
|---|---|
|Core و لانچر واحد|همان DEV19 و لانچر G49 زیر؛ merge PR41 `e319c3308bb94c837ab61d05d53f08b1163a696e`، بدون تغییر Wheel/manifest/lock.|
|Backend R10|PR295 head `be810ec990f6a675a7a8a7402455e4fe0d462e86`؛ app SHA-256 `370220fa8d89818e0b351cf3206d09090854a85a7540c8718efe3c829c80c2db`؛ ناشر `57b2a0033461658f127ffcd99b9b38f1d18c1997efffa7c1c39bfac5ed470999`، بدون overlay خصوصی سورس.|
|نشر سوم گردشگری|پروفایل `c1d95be8e5006d6e94cf4bed1a7a928893053a1eea8b3bfa9bd4b804c4297b72`؛ C02 `bca10d1c5734c6f61653d64d6afd8a1f37da8952fb666b7c5d62233c57c0873e`، ۱۲ واحد/۲۴ درخواست/۸۰MB.|
|نشر سامان اولیه|پروفایل `f2d244bb3e1591fea6ab87247df64f4df8006cdd1d80b7d0fdc9069aac8b9975`؛ C02 `b1629aa5ba58fd500fc536a6f994ca029beaf1e69ef044c6f9bef65cdee29f5d`، ۸ واحد/۱۲ درخواست/۵۰MB.|
|نشر سامان اصلاح‌شده|پروفایل `83a3435b7f0800316cdd4b6253adc72cba0fa299e04607c66a65dafc01da97f9`؛ C02 `03d4ac6bdf0817c8e70b4192d394a8a749ea0c61c1fee95de4c00893e34976c9`، ۲۴ واحد/۴۸ درخواست/۱۰۰MB.|
|هویت YAML|SHA-256 `f18701b47acdbe4f079721030438ece9af1de0edc9745d972c7b7acd0e8adc20`؛ فقط scalar فرمان فرزند عوض شد؛ کلید، انتقال، health، port 18770 و Tunnel ID ثابت.|
|رجیستری مالک|SHA-256 کلید عمومی `ffd9966302c5786bcaffc3ecb0ac1367f2d4e7883a4db3fda07f2d45e032adce`؛ revision ۱ گردشگری؛ ۲ افزودن سامان اولیه؛ ۳ جایگزینی سامان اصلاح‌شده؛ ۴ حذف سامان. هر چهار snapshot دقیق امضاشده با انقضای مطلق 2026-12-28T19:55:29+00:00؛ هیچ بازپخش C02 مصرف‌شده یا تغییر خودسرانه مجاز نیست.|
|شاهد|[هویت/سه C02](https://github.com/Brotherlouiee/shahab-phase2-recovery/blob/90901938eb2c301fb5327421676c41e8b10dbef8/reports/G47-G53/G50_R10_PROPOSED_IDENTITY.json)، [پیش‌پرواز ناشر واقعی](https://github.com/Brotherlouiee/shahab-phase2-recovery/blob/6b0e386e444a09a7cd088dc06a85e64b26362493/reports/G47-G53/G50_R10_PREFLIGHT_WITNESS.json): چهار revision درست، هویت گردشگری بدون تغییر، صفر درخواست خارجی.|

**نتیجه واقعی G50 R10 (۲۸ دسامبر ۲۰۲۶): PASS در دامنه مدیریت پویای انتشار.** راه‌اندازی یک‌باره مالک ساعت ۲۲:۳۱:۴۷ تهران؛ revision ۱ فقط گردشگری، ۲ افزودن سامان اولیه و پرسش تماس (۲ HTTP200/TLS)، ۳ جایگزینی دقیق سامان اصلاح‌شده و پرسش سرمایه در گردش (۱۳ HTTP200/TLS؛ هفت خدمت و شرایط/مدارک)، ۴ حذف سامان و رد انتخاب تازه؛ گردشگری همچنان فعال و پرسش تسهیلات ضروری (۲ HTTP200/TLS). هفت فراخوانی، ۷/۷ هش و طول پاسخ برابر trace، سه receipt settled/completed/evidence_complete، ۵ GET مستقل رسمی جدا از ۱۷ درخواست و ۴۴/۴۴ گزاره تطبیق. PID تونل 16340، Backend 6216 و listener 18770 از ابتدا ثابت؛ Core و YAML بدون تغییر. سه marker مصرف موجود و inventory نهایی بدون اختیار تازه. [شاهد واقعی R10](https://github.com/Brotherlouiee/shahab-phase2-recovery/blob/7b0a852574f937ac295843279fbb13f9ed7fa924/reports/G47-G53/G50_R10_LIVE_WITNESS.json). **سه C02 جدول بالا مصرف شده‌اند؛ هیچ راه‌اندازی تازه، بازپخش یا آزمون مجدد با آنها مجاز نیست.** دو نقص غیرمسدودکننده داده (نشانی سامان اولیه و انتخاب دسته فارسی) به مأموریت مرتبط آینده ارجاع دارند؛ G51 آغاز نشده است.

**نامزد پذیرفته‌شده G49 — Core DEV19 ثابت، Backend R9 (شاهد تاریخی؛ دو C02 مصرف‌شده).**

مالک ساعت ۲۱:۳۲:۲۹ تهران ۲۸ دسامبر ۲۰۲۶ توقف تونل، دو نشر C02 دقیق R9، انتشار مرجع و جایگزینی تنها نامزد پس از CI را تصویب کرد. [PR41 لانچر](https://github.com/Brotherlouiee/shahab-mcp/pull/41) همان head بدون تغییر و [PR290 Backend](https://github.com/Brotherlouiee/shahab-demo/pull/290) روی شاخه‌های توسعه صحیح بازند؛ چهار CI Backend سبز. R9 تنها ابهام مسیرهای مجاز هم‌پوشان را با والد شاهد رجیستری پذیرفته‌شده همان نشست حل می‌کند؛ بررسی مستقل Host، scope، بودجه، Wheel و هر دو پروفایل ثابت. چهار آزمون رگرسیون محلی موفق، ناشر واقعی هر دو نشر تازه را پذیرفت و digest نامصوب را رد کرد؛ صفر درخواست خارجی در پیش‌پرواز. این پیش‌پرواز پذیرش زنده نیست.

**نتیجه تاریخی زنده R7 در ۲۸ دسامبر:** ۵ فراخوانی، ۱۵ HTTP200/TLS، دو رسید settled/completed، هر دو نشست فعال هم‌زمان، بستن مستقل گردشگری با باقی‌ماندن سامان و پایان inventory خالی؛ ۵/۵ هش پاسخ برابر trace و ۳۴/۳۴ گزاره مشاهده‌شده با منابع رسمی. دو جفت فراخوانی ایجنت هم‌پوشانی زمانی داشتند ولی بازه HTTP مشاهده‌شده هم‌پوشانی نداشت؛ منشأ دقیق در انتقال واقعی نامشخص است. جزئیات لینک‌شده سامان در ابزار ایجنت استخراج نشد. PASS دامنه همزمانی نشست و تسویه؛ AC04 در دامنه سخت‌گیرانه PARTIAL تا تصمیم مالک. [شاهد واقعی](https://github.com/Brotherlouiee/shahab-phase2-recovery/blob/123c1f82c158c9e25beaf1a69584e310c64d1c07/reports/G47-G53/G49_LIVE_WITNESS.json). **هر دو C02 R7 مصرف‌شده‌اند و برای فراخوانی تازه یا Restart معتبر نیستند.**
**نتیجه تاریخی واقعی R8:** یک RPC call_parallel با درخواست‌های تازه سایت، هم‌پوشانی دقیق HTTP دو بانک ۲۰۷۸ms، ۱۴ درخواست HTTP200/TLS، ۴۲ خدمت گردشگری و ۸ آیتم دسته وام سامان، ۴/۴ هش پاسخ موفق برابر trace. جزئیات گردشگری کامل، سامان با شناسه درست پیش از HTTP به علت سه scope هم‌پوشان رد شد؛ دو رسید settled، گردشگری completed=true، سامان completed=false و گردشگری بعد از خطای سامان همچنان فعال بود، سپس inventory خالی. [شاهد واقعی R8](https://github.com/Brotherlouiee/shahab-phase2-recovery/blob/2616da15fbaa08e1030010fa5c9c77db14dfffea/reports/G47-G53/G49_R8_LIVE_WITNESS.json). **هر دو C02 R8 مصرف‌شده‌اند.**

**نتیجه واقعی نهایی R9:** ۱۵ HTTP200/TLS تازه، دو هم‌پوشانی دقیق ۲۸۴۰ms و ۲۱۹۰ms برای خدمات و جزئیات دو بانک؛ هر دو service_details واقعی موفق، ۵/۵ هش و طول پاسخ برابر trace، دو receipt settled/completed/evidence_complete. پس از بستن گردشگری سامان فعال بود و سپس inventory خالی؛ دو درخواست مستقل داوری به همان دو صفحه رسمی، ۱۹/۱۹ گزاره گردشگری و ۲۰/۲۰ گزاره سامان برابر خروجی ایجنت. [شاهد واقعی R9](https://github.com/Brotherlouiee/shahab-phase2-recovery/blob/567b0d3e61f12fcc5e64405273d5ff98f3bef370/reports/G47-G53/G49_R9_LIVE_WITNESS.json). **هر دو C02 R9 جدول زیر نیز مصرف‌شده‌اند؛ هویت جدول شاهد آزمون و بازیابی است، نه مجوز شروع تازه یا Restart.**

|جزء|هویت تاریخی R9|
|---|---|
|Core و لانچر مشترک|0.2.7.dev19؛ Wheel `ee2e62cb659a68f7cc2e1e56b1d47b4c6718a8f9c62688913b80c74a0401df9d`، manifest `372277dceaedaddd3b1a02ef27b72199c7542c1909225e9511056d6922c26aee`، lock `a6ffee6554127e4b48e9a708d52962fe50d99065be218730084dfad259b7b587`. PR41 head `43967cd3e42e30aa58642edad8928967664c802f`؛ pin لانچر `5eab3f858d247ac40f579bc30de60afee64aaafc1d2da988b25d20f206e05c1c`؛ ۵۰ ورودی build ثابت، نه بسته دوم.|
|Backend R9|PR290 head `c3136b1c9719986da2afbe5ba681bdb9c3c61e76`؛ app SHA-256 `4a9ceb9c78c89657c2d4317f88a06d9a81aedbec4bc9a476d7c476b82999c5ea`؛ ناشر خصوصی با فقط دو pin مصوب `c5a384b5a896a86c2b33c7b376799850231d36f7a4d2beca9c9172e6d96db502`. سورس عمومی بدون pin خصوصی.|
|گردشگری|همان پروفایل `c1d95be8e5006d6e94cf4bed1a7a928893053a1eea8b3bfa9bd4b804c4297b72`؛ C02 تازه `14885e1ac3f6bf29c9eeb78c636b0de4e03d41a52c2caa35b470aba1bd89333a`؛ ۲۴ واحد هزینه/۳۲ درخواست/۱۰۰MB.|
|سامان|پروفایل اصلاح‌شده `83a3435b7f0800316cdd4b6253adc72cba0fa299e04607c66a65dafc01da97f9`؛ C02 تازه `e2aa500f062ff11c20a2ffaac277ddc51ef855082830fca6bf83caa62902495f`؛ ۲۴ واحد هزینه/۴۸ درخواست/۱۰۰MB.|
|YAML دقیق G49|SHA-256 `5bddf52f0ac8df53f7878ee739f27207cc35c5eaf5aea7b4f6ce7af0c07b2352`؛ فقط command فرزند با refs دقیق R9 و دو نشر جایگزین شد؛ مقادیر کلید، Tunnel ID، انتقال، پورت Backend 18770، سلامت و لاگ عین نسخه منتخب قبلی. هیچ محتوای YAML یا کلید منتشر نشده است.|
|مدارک|[هویت دقیق R9](https://github.com/Brotherlouiee/shahab-phase2-recovery/blob/259beee2771fad639b3b8cc419ceb955ffa7413a/reports/G47-G53/G49_R9_PROPOSED_IDENTITY.json)، [پیش‌پرواز ناشر](https://github.com/Brotherlouiee/shahab-phase2-recovery/blob/72eb5c8b4a1f12b8a8ca3c4989d7c0f05ad437b0/reports/G47-G53/G49_R9_PREFLIGHT_WITNESS.json).|

**مرجع تاریخی G48 — DEV19 + R6؛ انتخاب متوالی دو بانک در دامنه G48 پذیرفته و C02 مصرف‌شده است.**

تأیید تاریخی مالک در ۱۸:۰۵:۰۴ تهران ۲۸ دسامبر ۲۰۲۶: دو نشر C02 وقت، مرجع راه‌اندازی و جایگزینی دقیق پس از تطبیق هش. [PR3 خصوصی](https://github.com/Brotherlouiee/shahab-phase2-recovery/pull/3) فقط checkpoint تاریخی بازیابی؛ C02 G48 مصرف‌شده است. ۵۰/۵۰ آزمون آفلاین، هر دو ناشر واقعی و Host/SessionV2 پیش‌پرواز با صفر درخواست بانک موفق، digest نامصوب رد شد. نه تولید و نه G49 احراز نشده است. دو نشر مستقل در یک Backend و یک تونل، نه دو نسخه جعبه ابزار. تمامی اجرای P05 و P06 در ادامه صرفاً شواهد تاریخی/بازیابی‌اند و مجوز فعال‌سازی نیستند.

|جزء|هویت نامزد تاریخی G48|
|---|---|
|Core مشترک|0.2.7.dev19؛ سورس بسته `0cb9aca2388c7027335425767f82fdd41fcdf308`، HEAD fixture-only `0efabc1934877d4cf7582809ac08bbf49d9a44b3`؛ Wheel `ee2e62cb659a68f7cc2e1e56b1d47b4c6718a8f9c62688913b80c74a0401df9d`؛ manifest و lock همان P05.|
|Backend R6|کامیت خصوصی `465d99430df6f1b1df703ffc487771b774768859`؛ app SHA-256 `019ed53a36dc2779cf95d5f179126de60b766981686a0787ab13b5546246ded8`، ناشر `b309a5041ae1ed9b237f31fb00dd7a995a0e0214ec646d299af2d443c666ef8a`؛ همان خط R5، فقط دو pin مصوب بعد از اصلاح انتخاب بانک.|
|گردشگری|پروفایل `c1d95be8e5006d6e94cf4bed1a7a928893053a1eea8b3bfa9bd4b804c4297b72`؛ C02 `6c02cc1ff055815851a63c54dbb9d533154f157d9be2a16c7b211cc55d70f542`؛ ۲۴ واحد هزینه/۳۲ درخواست/۱۰۰MB.|
|سامان|پروفایل استاندارد `f2d244bb3e1591fea6ab87247df64f4df8006cdd1d80b7d0fdc9069aac8b9975`؛ C02 `c50aef521b40445bb8f6a1c873c7c91c2012c26f23940951ba5a6b238b535471`؛ ۲۴ واحد هزینه/۴۸ درخواست/۱۰۰MB.|
|YAML دقیق G48، اصلاح پورت محلی|SHA-256 `7fb2493b6f35f0acbd2097a33b52b02a6c2f9a56543b7cbacf377f63bb02e2ef`؛ فقط `--port 8770` به `--port 18770` تغییر کرد؛ ۲۲ آرگومان و سایر مقادیر عین نسخه قبلی. YAML `3a2d39cc648ed587a4c78a5a192e23a82268a82669e278f6e6807323f470f77f` شاهد شکست bind است، نه مسیر اجرا؛ حفظ هر دو نسخه پیشین برای بازگشت. هیچ محتوای YAML یا کلید منتشر نشده.|
|مدارک|[رجیستری پیشرفت یکپارچه](https://github.com/Brotherlouiee/shahab-phase2-recovery/blob/465d99430df6f1b1df703ffc487771b774768859/reports/G47-G53/MISSION_PROGRESS.md).|

**اصلاح صرفاً پورت میزبان Windows:** راه‌اندازی واقعی ساعت ۱۸:۱۱ تهران با `WinError 10013 / Errno 13` هنگام bind روی `127.0.0.1:8770` متوقف شد. محدوده رزروشده TCP IPv4/IPv6 سیستم عامل 8734–8833 شامل 8770 است. bind تشخیصی پورت 18770 روی 127.0.0.1 موفق و بلافاصله بسته شد (هیچ listener یا سرویس دوم ساخته نشد). هیچ سؤال بانکی/dispatch رخ نداد؛ سلامت انتقال 200 اما initialize ثبت نشده. تطبیق ۲۲ آرگومان فرزند و تشخیص آفلاین STDIO initialize و ۶ ابزار موفق؛ Core/Backend/C02، کلید، Tunnel ID و FigCraft بدون تغییر. پس از تأیید دقیق مالک و توقف همان تونل شهاب، فقط پروفایل دارای پورت 18770 جایگزین و بازخوانی main، سپس فرمان واحد بخش ۴ توسط مالک اجرا شود. برای موفقیت، رزرو پورت سیستم عامل حذف یا تغییر نمی‌کند.

**مرجع تاریخی نامزد واحد نهایی P05: DEV19 + Backend R5، مصوبه مالک ۱۷:۱۱ تهران ۲۷ دسامبر.**

از لحاظ Git، DEV19 ادامه DEV17 و DEV18 است؛ ۴۶/۵۰ ورودی build یکسان، تنها تغییر نسخه و سه فایل Sitemap/News. Fixture اصلاح‌شده Linux در همان خط DEV19 (commit تست-only) حفظ شده؛ Backend R5 شامل clamp انقضای مطلق POST و چهار digest مصوب تازه است. نصب بسته و ۱۵ آزمون متمرکز آفلاین از جمله کنترل native در **هر** پلتفرم موفق؛ چهار نشر دقیق و رد digest نامصوب نیز در پیش‌پرواز ناشر موفق. چهار آزمون هدفمند واقعی ترکیب نهایی در بانک گردشگری موفق شدند: Windows GET و Linux GET هر کدام دو فراخوانی، هفت HTTP200/TLS، پنج خبر صحیح و شش منبع سایت‌مپ؛ Windows POST و Linux POST هر کدام یک فراخوانی، سه HTTP200/TLS (GET/GET/POST)، چهار مرکز اصفهان با ۲۴/۲۴ فیلد منطبق. مجموع ۶ فراخوانی موفق، ۲۰ درخواست واقعی و ۶ هش خروجی منطبق؛ چهار نشست کامل و تسویه‌شده. تلاش اولیه Windows GET بدون dispatch و با تسویه صفر، جداگانه ثبت شده است. شواهد حفاظت‌شده و محدودیت داوری در ماتریس خصوصی مرجع بالا ثبت شده‌اند. شواهد P05 قبلی ۲۰/۲۰ در هویت تاریخی محفوظ؛ این مرجع مجوز تکرار آزمون ۲۰سؤالی، استفاده تولیدی یا شروع P06 نیست.

| جزء | هویت مشترک دقیق |
|---|---|
|Core و آزمون|سورس بسته `0cb9aca2388c7027335425767f82fdd41fcdf308`؛ commit fixture-only `0efabc1934877d4cf7582809ac08bbf49d9a44b3`؛ شاخه خصوصی منتخب همان DEV19.|
|Wheel / Manifest / Lock|0.2.7.dev19؛ SHA-256 Wheel `ee2e62cb659a68f7cc2e1e56b1d47b4c6718a8f9c62688913b80c74a0401df9d`؛ manifest `372277dceaedaddd3b1a02ef27b72199c7542c1909225e9511056d6922c26aee`؛ lock `a6ffee6554127e4b48e9a708d52962fe50d99065be218730084dfad259b7b587`.|
|Backend و ناشر|commit `c31dc9a8bfd235f1e09e2f468b427691624fa01f` در همان خط خصوصی R5؛ app `8d241df8fa69edc8376db53a0269e253decaa44f693652ee29fc2f653a8882fe`؛ publisher `05b37568b75e99ede6d0b308391f6bd0fafc6085a2a3c976008490401fc5ff60`. تنها اضافه‌شدن چهار pin دقیق، منطق expiry و سایر کنترل‌ها دست‌نخورده.|
|منبع عمومی GET و POST|پروفایل GET `c1d95be8e5006d6e94cf4bed1a7a928893053a1eea8b3bfa9bd4b804c4297b72`؛ POST `f77616be38afb6993fb1186264acb99a502847f2fdc7d9694bd989bbfea83f9b`؛ هر دو بدون تغییر و مشترک بین OSها.|
|Linux script|SHA-256 `f20619f1d2f23bec9bb8e9700b322f4aa8638169514b2f5f8422620851c528e4`؛ یک اسکریپت برای دو حالت GET/POST تحت همان فرایند تونل.|
|مرجع حفاظت|[ماتریس delta و پذیرش](https://github.com/Brotherlouiee/shahab-phase2-recovery/tree/checkpoint/p05-acceptance/reports/P05)؛ [۹ تنظیم تازه رمزگذاری‌شده و بازدریافت‌شده](https://github.com/Brotherlouiee/shahab-phase2-recovery/blob/890300f00a2c134c4475b5c158f1d80179783e59/reports/P05/P05-FC-private-configs.tar.gz.gpg)، SHA-256 `58e0c15b4b1ebc6bddba25c12fbbe384fa3f74e8f7d8bd6f20049da349c26678`؛ هیچ راز خام در این سند نیست.|

چهار **انتشار تاریخی دقیق C02** (نه چهار نسخه نرم‌افزار؛ همگی آزموده و مصرف‌شده): GET در هر محیط ۲۴ واحد هزینه/۳۲ درخواست/۱۰۰MB برای بخش‌ها و خبرهای عمومی گردشگری؛ POST اصفهان ۴/۱۰۶ در هر محیط یک واحد/سه درخواست/۳MB، مقدار مطلق اعتبار `2026-12-27T14:40:02.062346+00:00` برابر ۱۸:۱۰:۰۲ تهران، Worker یک GiB و Linux swap0 مطابق اختیار. هر دو POST مصرف‌شده و منقضی؛ دو GET نیز در سناریوی مصوب مصرف‌شده‌اند. فعال‌سازی و بازپخش چهار انتشار ممنوع. هیچ سقف جدید محصول یا ترتیب فراخوانی تحمیلی ایجاد نشده است.

|حالت آزموده‌شده|SHA-256 انتشار C02|SHA-256 YAML بررسی‌شده|
|---|---|---|
|Windows GET|`2eb8b40f4f2274c276eee31044c1ff3bf1e4b60bfbfbd2c804c622021e72acf1`|`1c6853ef4d9918a28daf78e564989b244702613c45644392cbdbe0b9c431b041`|
|Windows POST|`07f5921fbc6c1e6d1f6b8cdf17832bc7afed5a4aa55b745076b8b4d111041f93`|`0a3aef3e5f1fc990aaf35020c5954a73f44ad145419d45c5d9bab60ad7e39d7d`|
|Linux GET|`fc8cbf45fba3150981ec99f61d3b695481ac2570a89f148f9a6971253a35bf7d`|`ab8d287d56c8ab47ade715f36e422cc44394797f4d28e8a42e452b15afb1e705`|
|Linux POST|`4c1172751b7b7c493ce2e2f2ce20542f3a9fe318e4530aa37c9b278be3a406c2`|`732a4500d8324b67dd35e5b80e5c700c27ce97fba34f65f3264ce29bd16ba6f6`|

با مصوبه مالک، PR282 و چهار جایگزینی دقیق مرحله‌ای انجام شد؛ برای هر مرحله توقف/راه‌اندازی با مالک و نسخه قبلی محفوظ بود. آخرین آزمون Linux GET تسویه شد و واحد اجرا پس از آزمون inactive، MainPID=0 و cgroup غایب احراز شد. آخرین YAML دقیق Linux GET صرفاً نقش مرجع شواهد دارد؛ انتخاب نسخه توسعه DEV19/R5 به معنای مجوز اجرایی یا استقرار تولید نیست. هیچ پروفایل دیگری همزمان فعال نشود؛ برای هر آزمون یا استفاده بعدی، اختیار و پیکربندی تازه و تأیید مالک ضروری است. بازپخش این چهار انتشار یا انتشارهای تاریخی ممنوع.

**مرجع تاریخی بازیابی مستقل P06 در Windows Sandbox؛ دو آزمون پذیرش انجام‌شده و نشرها مصرف‌شده‌اند.**

بازیابی مستقل از مراجع GitHub روی مهمان پاک Windows Sandbox، همان DEV19 و Backend R5 (نه شاخه اجرایی موازی)، 50/50 ورودی build، دو build بیتی exact، 106/106 بسته Windows و PostgreSQL 17.12 بازیابی‌شده، 35 controlled + 7 Native مؤثر و چهار آزمون Host/persistence با restart واقعی PostgreSQL احراز شدند. بازیابی روی همان سخت‌افزار اما مسیرها/هویت مهمان مستقل است؛ پذیرش زنده هنوز باز است. مالک در 14:43:22 تهران ۲۸ دسامبر ۲۰۲۶ دقیقاً دو انتشار زیر را تصویب کرد. فقط دو pin به ناشر R5 اضافه شد (AST سایر بخش‌ها، Core، Wheel، manifest، lock و Backend app عین مرجع). هر دو انتشار واقعی در پیش‌پرواز ناشر قبول و digest غیرمصوب رد شد؛ هیچ سرویس یا درخواست بانک اجرا نشده است. منبع رسمی و پروفایل بانک عین P05؛ مجوزهای تاریخی ممنوع. اسناد و [patch دقیق pin](https://github.com/Brotherlouiee/shahab-phase2-recovery/blob/f05a7b4053e0e15a2ebf6b618d80e49463338956/reports/P06/P06_C02_OWNER_PINS.patch)، [بسته خصوصی رمزگذاری‌شده چهار فایل](https://github.com/Brotherlouiee/shahab-phase2-recovery/blob/05a0e06dcd4f2ac86b9b562e37212606a1ffed8b/reports/P06/P06-fresh-C02-private-configs-v1.tar.gz.gpg)، SHA-256 `ad476290ca3f2091e3118c6ddf12e94afb3b3813ee2be10f89ba2d7453588764`، readback بایت‌به‌بایت و roundtrip احراز شد. ناشر اصلی `05b37568b75e99ede6d0b308391f6bd0fafc6085a2a3c976008490401fc5ff60`؛ ناشر exact pin-only `47117093297fcc31a8636137b93b42471213d2fb172e0fba0a920df5f99f1612`؛ app همان `8d241df8fa69edc8376db53a0269e253decaa44f693652ee29fc2f653a8882fe`.

|حالت انتخاب مالک|SHA-256 انتشار تازه C02|SHA-256 YAML بازبینی‌شده مهمان|حدود C02|
|---|---|---|---|
|P06 Windows GET|`d71da85f6c10bba1ec319a24e597e02ad45fca411236d3f595626df4f25df3b3`|`970f7d036c26a20bdb42c17d1fd595fc9ddc1d162532d79b2cc7d839e837ece2`|بخش‌های جاری سایت و اخبار رسمی گردشگری؛ 24 واحد هزینه، 32 درخواست، 100MB، حداکثر 3600s بر اساس اختیار واقعی.|
|P06 Windows POST|`ba105b2ba56ee72ea5c454e12c26bb1a44275be91a00b7ab94d619fcb2022b7d`|`e5e7a8edb0206a5607e9ce115ce32d558889ae5accd4328d28c198dd346d1ad5`|شعب اصفهان 4/106 فقط خواندن عمومی؛ 1 واحد، 3 درخواست، 3MB، انقضای مطلق `2026-12-28T13:30:00+00:00` برابر 17:00 تهران و همان کنترل منابع.|

**اصلاح ارجاع کلید در مهمان (۲۸ دسامبر، پیش از هر dispatch):** راه‌اندازی اولیه طبق PR284 قبل از شروع فرایند با خطای parse `control_plane.api_key` متوقف شد زیرا ارجاع file: به مسیر رایانه قدیمی اشاره داشت. فایل کلید از بسته حفاظت‌شده P02 در همین مهمان بازیابی و بایت/هش و تطابق source_path با هر دو ارجاع تاریخی احراز شد. تنها مقدار *مسیر ارجاع* `control_plane.api_key` به فایل همان کلید در محیط مهمان منتقل شد؛ مقدار کلید، Tunnel ID، base_url، ناشر، Wheel، C02 و تمامی دیگر فیلدها بدون تغییر. دو YAML قبلی `f88536c0b98e4d972c83733d3f512e0ab88ea0c856e020b8f06099552e255b9f` و `b69f8a46fca969522673e1fa245bf6e3cb8c8ed87e31a9c94cbb25869263f760` فقط شواهد توقف و غیرقابل فعال‌سازی‌اند؛ هش‌های جدول بالا جایگزین دقیق برای انتخاب تازه مالک هستند. [بسته خصوصی دو YAML اصلاح‌شده](https://github.com/Brotherlouiee/shahab-phase2-recovery/blob/8b3b1fd90b11dceb9db4a54f1db727f1712d1df1/reports/P06/P06-credential-reference-relocation-v1.tar.gz.gpg)، SHA-256 `01a6e391d9bcf279030d29d44a41eff70a01970df59e125a2e8699e5f5612ddb` و readback/roundtrip exact. هیچ secret خام، تغییر منطق یا درخواست بانکی اجرا نشده است.

**اصلاح نحو فرمان فرزند STDIO در مهمان (۲۸ دسامبر؛ بدون dispatch):** پس از اصلاح ارجاع کلید، لاگ واقعی ساخت TunnelServiceClient و شکست start stdio command قبل از شنونده Backend را نشان داد: executable پس از parsing فرمان پیدا نشد. در آزمون تشخیصی روی رشته قبلی، separatorهای backslash هنگام تفسیر POSIX-style حذف شدند؛ پروفایل موفق تاریخی نیز از forward slash استفاده داشت. Python 3.12.10 با مسیر forward slash واقعی اجرا شد؛ همه مسیرهای فایل/پوشه موجود، parsing به argv دقیق و تنها فیلد `mcp.commands[0].command` در هر دو YAML اصلاح شد، نه آرگومان معنایی، C02، پروفایل بانک، ارجاع کلید یا رفتار محصول. YAMLهای PR285 `51d7a15f5a94328339c009aa7c20e22822e196e3d538a2083fded9a8ab946efe` و `02baaf236b07a6f7d00911bae8c6b6fae09e41b9ffd77ba4b0d789a6aea95770` فقط شواهد توقف هستند. هش‌های جدول بالا جایگزین دقیق پس از تأیید مالک. [دو YAML اصلاح‌شده رمزگذاری‌شده](https://github.com/Brotherlouiee/shahab-phase2-recovery/blob/a7867305de812ce4efa093a6efd1ff966a75838d/reports/P06/P06-command-syntax-relocation-v1.tar.gz.gpg)، SHA-256 `0a9b6ac5c6601cbb5a46d1a89fbb93ba2202a4b64502849e1038b322d76781d7` و roundtrip/readback exact. آزمون شروع واقعی هنوز لازم است؛ هیچ bank call انجام نشده.

**فعال‌سازی هنوز مشروط است:** مالک باید نشر این مرجع، انتخاب دقیق پروفایل و شروع دستی را تصویب کند؛ هیچ تونل موازی روی میزبان اصلی یا مهمان، هیچ replay از P05، هیچ secret در سند، هیچ اجرای خارج از همین دو سناریو. پس از مصرف/انقضا فقط شاهد تاریخی. انتخاب ابزار و تعداد فراخوانی در حدود C02 با ایجنت؛ شعب با POST و شواهد کامل و تسویه. راه‌اندازی همان فرمان واحد بخش ۴ در PowerShell مهمان است؛ نه فرمان جدید یا تغییر معماری.

**مرجع تاریخی R5 برای پذیرش بومی Linux در P05: DEV17 اصفهان؛ انتشار C02 مصرف‌شده/منقضی.**

این انتخاب برای احراز اجرای واقعی همان DEV17 در Linux است؛ نه تغییر Core، معماری، پروفایل منبع، نسخه تولیدی یا فاز یک. پنج آزمون واقعی cgroup v2 موفق؛ ۱۰۳ وابستگی دقیق نصب و pip check موفق؛ venv واقعی با مفسر CPython 3.12.10 و Wheel نصب‌شده DEV17 احراز شد. ناشر دقیق تمدیدشده و رد digest نامصوب در آزمون آفلاین موفق. ۴۶ رگرسیون مرتبط Linux موفق و دو آزمون فقط Windows مستثنا شدند: اصلاح فقط fixture reclaim (کامیت خصوصی `e2c44fc770c7530767fb8aefed5781be51594eae`) با تفکیک فشار دیسک از مهلت HTTP، همان ۱۲۸MiB و ۱۹۲MiB فشار واقعی، ۲۰۷ رخداد memory.max، صفر OOM، تسویه و پاک‌سازی کامل؛ کنترل‌های منفی OOM و deadline/cancel نیز موفق. Core، Wheel و محدودیت‌های محصول بدون تغییر. در R4 درخواست طبیعی واقعی به Backend رسید ولی Host پیش از dispatch بانکی شرط expiry را رد کرد: مهلت نسبی صادرکننده از انقضای مطلق انتشار بیشتر بود. مالک اصلاح محدود را تصویب کرد؛ R5 فقط مهلت اختیار و رضایت C02 را با زمان باقی‌مانده انتشار POST محدود می‌کند، نه افزایش مجوز. پنج آزمون ناشر (شامل GET بدون تغییر، انقضای معتبر، نامعتبر/منقضی و رد digest نامصوب) و بازشدن worker واقعی Linux در cgroup با انقضای تولیدشده کمتر از زمان مصوب و پاک‌سازی کامل بدون dispatch موفق شدند. آزمون واقعی بانک بعداً موفق و مستقل داوری شد: ۴ مرکز و ۲۴/۲۴ فیلد، یک فراخوانی / سه HTTP200/TLS و تسویه کامل. فقط شاهد تاریخی DEV17/R5؛ نه پذیرش نسخه مشترک DEV19/R5.

|هویت نامزد Linux|مقدار|
|---|---|
|Core ثابت|سورس خصوصی `87b1937a5492c09bfe9b2a8734c96e795e3a6338`؛ Wheel `a76ea5ca8fdeff451937c393f246f54e20caf27fd24079be59910e5c3ef12b91`؛ Manifest `e6a9a0b8c590c70dcae189a0fe275aae78633064316b91fddb815139cd5e03f7`؛ Lock `849c141d58a184baf5b4786ad3b8efdc25566ef8be3d0062fa11f91e5fc597a3`.|
|Backend خصوصی|کامیت `09d1cbdc3eaa4e1d110e21cf583f354507063f1c`؛ app SHA-256 `8d241df8fa69edc8376db53a0269e253decaa44f693652ee29fc2f653a8882fe` بدون تغییر؛ ناشر SHA-256 `a56d54f3606387396301d4a5f22ba74080757a7bcb32166cbd33963eb439e040` همان pin مصوب به‌علاوه محدودکردن مهلت C02 به انقضای مطلق انتشار؛ فقط اسکریپت ناشر و آزمون مرتبط در شاخه خصوصی.|
|انتشار و C02| `SHAHAB-P05-DEV17-LINUX-ISFAHAN-OWNER-REVIEW-20261227-R2`، SHA-256 `2eb3f62abea4ffef60e70b4643bee2768ad8a949ff211b2bf9f8bb2fff6a6db3`؛ کد استان ۴ و شهر ۱۰۶؛ یک فراخوانی، سه درخواست عمومی خواندنی، سه MB، یک واحد هزینه، بدون Redirect؛ worker یک GiB و swap صفر با backend بومی linux_cgroup_v2. expiry دقیق `2026-12-27T13:13:35.905947+00:00`؛ پس از انقضا فعال‌سازی/ارسال ممنوع و مجوز جدید لازم است.|
|پروفایل منبع|SHA-256 `f77616be38afb6993fb1186264acb99a502847f2fdc7d9694bd989bbfea83f9b`، عین پروفایل تاریخی POST گردشگری.|
|پروفایل تونل و اجرای Linux|پیشنهاد YAML `6626902bd3b1d8dfdd69388eee836ed97ee739f84a315dcc29a4304e37579667` و اسکریپت راه‌اندازی فقط در همان فرمان فرزند `449e838b9ec5d9b6fd8b09a99181b735a02acf239774841aea03a757bc7e2192`؛ تنها mcp.commands[0].command تغییر کرده و ساختار YAML و نحو shell بررسی شدند؛ صرفاً پس از تأیید دقیق مالک.|
|محافظت مستقل|پروفایل منبع ثابت asset `951957833`، انتشار C02 بدون تغییر asset `952094356` با هش `e3fb3c030810f8ab5056b341153235716bba80423128940b190c4f94d888b330`؛ دو عضو یکتای اجرای R5 asset `952178092`، SHA-256 `a1584419471ac893e95069c1af901cc09f031480343f4dfe417d7b3936cc05cd`؛ همه بازدریافت و بررسی مستقل موفق. R4 و نسخه‌های قدیمی صرفاً شواهد تاریخی. هیچ فایل خصوصی یا رمز خام در سند وجود ندارد.|
|بازگشت|R4 در فایل فعال با هش `2d0c396e31cf82fd556c61775bb456486d31312bfebb10483768790edacbae05` تا توقف و انتخاب مالک محفوظ است؛ این نسخه شاهد رد اختیار است، نه مسیر پذیرش زنده. DEV19 Windows قبلی با هش `fea6a1b7e292c0968a6bf0eadc84eed4e9b912fbc58005f65c7f3c614c8d38f7` همچنان به عنوان مرجع بازگشت مصوب محفوظ؛ بازگشت فقط با تصمیم مالک.|

**نامزد تاریخی DEV19 اصلاح محدود P04 (Windows)؛ شاهد زنده موفق، مرجع بازگشت پس از انتخاب Linux.**

این مسیر فقط برای آزمون زنده دو نقص احرازشده در P05 است: `sitemap(refresh=true)` اکنون منابع دسته‌بندی دقیقاً مجاز را با GET تازه و بدون پیمایش خودکار می‌خواند؛ `news` در صورت نبود تطبیق selector صریح به لینک عمومی fallback نمی‌کند. ۳۷ رگرسیون بسته نصب‌شده و مقایسه Parser بر HTML واقعی (۵ خبر درست از ۵ خبر، صفر لینک غیرخبری) موفق‌اند؛ پذیرش زنده هدفمند DEV19 انجام شد: ۶ منبع تازه، ۵ خبر واقعی، ۷ درخواست و ۳ هش دقیق پاسخ؛ تسویه کامل در همان محدوده. P05 DEV17 با ۱۸ پاسخ کافی از ۲۰ سؤال، ۳۴ نشست و ۶۵ هش پاسخ منطبق در [مرجع خصوصی](https://github.com/Brotherlouiee/shahab-phase2-recovery/tree/checkpoint/p05-acceptance/reports/P05) محفوظ است. Linux در P05 باز است؛ P06 شروع نشده. هیچ تغییر فاز یک یا پذیرش تولیدی صورت نگرفته است.

|هویت نامزد DEV19|مقدار|
|---|---|
|Core|نسخه `0.2.7.dev19`، کامیت خصوصی `0cb9aca2388c7027335425767f82fdd41fcdf308`؛ Wheel `ee2e62cb659a68f7cc2e1e56b1d47b4c6718a8f9c62688913b80c74a0401df9d`؛ Manifest `372277dceaedaddd3b1a02ef27b72199c7542c1909225e9511056d6922c26aee`؛ Lock `a6ffee6554127e4b48e9a708d52962fe50d99065be218730084dfad259b7b587`.|
|Backend خصوصی|کامیت `f4fdc3fd9cae9b36d4569e64433dc21b38c4df32`؛ app SHA-256 `8d241df8fa69edc8376db53a0269e253decaa44f693652ee29fc2f653a8882fe` بدون تغییر؛ Publisher SHA-256 `7854b928b99f39cecef8929b7895e2a6f2a8e992e30f43768b42ed6a23ce4f21` فقط pin مصوب.|
|انتشار و C02| `SHAHAB-P04-DEV19-SITEMAP-NEWS-OWNER-REVIEW-20261227`؛ همان ۲۴ واحد هزینه، ۳۲ درخواست، ۱۰۰MB؛ همان مسیرهای GET خواندنی گردشگری بدون دامنه یا مجوز تازه.|
|پروفایل منبع|SHA-256 `c1d95be8e5006d6e94cf4bed1a7a928893053a1eea8b3bfa9bd4b804c4297b72`؛ عین پروفایل قبلی.|
|نشر و تونل خصوصی|انتشار `aa625ec739be5eb3e2d92c566dfcf234f44a8be4f8bc2329dcfd39d816a9c182`؛ YAML بازبینی‌شده `fea6a1b7e292c0968a6bf0eadc84eed4e9b912fbc58005f65c7f3c614c8d38f7`؛ بسته رمزگذاری‌شده asset `948607661` SHA-256 `8a3962ae39f8cadfb293e587419e213ab618b41c9e40fcb5b3ada4f6d3b4771c`، دانلود تأییدشده.|
|بازگشت|DEV17 و نامزد میانی DEV18 هر دو محفوظ‌اند. DEV17 فقط با تصمیم مالک؛ مسیر دقیق قبلی و هش `04d0b09c14a82376ae7cdc23da6cd259b39aea55cbb09e1750df08dac1524e7f` بدون حذف نگهداری شود.|

**نامزد تاریخی DEV17 نهایی اتصال امضا و ادامه‌پذیری، P04؛ مصوبه مالک ۲۲:۱۰:۵۹ تهران ۲۶ دسامبر ۲۰۲۶؛ مرجع بازگشت.**

سه مسیر امضای واقعی ED25519، ES256 و HMAC، و سه نشست واقعی ادامه‌پذیری بانک صادرات به‌ترتیب ۵۰، ۲۳۸ و صفر رکورد با ۱، ۵ و صفر درخواست (۲۸۸/۲۸۸ رکورد و ۲۰۱۶/۲۰۱۶ فیلد برابر مرجع مستقل) در مسیر مؤلفه موجود موفق شدند. اصلاح محدود قرارداد DurableHost و حفظ همان Wheel. Backend اکنون همان Provider و CheckpointStore را با C02 و SessionV2 موجود متصل می‌کند؛ ۹۵ رگرسیون موجود، دو آزمون هویت و شروع چهار Worker بدون درخواست شبکه و رد توکن دستکاری‌شده موفق. شواهد مؤلفه و مسیر قبلی GET/POST معادل پذیرش مسیر نهایی نیست؛ آزمون‌های نهایی P04 در Windows طبق مصوبه مالک خاتمه یافتند؛ پذیرش Linux در P05 هنوز باز است.

|هویت مشترک هر شش انتشار|مقدار|
|---|---|
|Core|`0.2.7.dev17`؛ کامیت خصوصی `87b1937a5492c09bfe9b2a8734c96e795e3a6338`؛ Wheel `a76ea5ca8fdeff451937c393f246f54e20caf27fd24079be59910e5c3ef12b91`؛ Manifest `e6a9a0b8c590c70dcae189a0fe275aae78633064316b91fddb815139cd5e03f7`؛ Lock `849c141d58a184baf5b4786ad3b8efdc25566ef8be3d0062fa11f91e5fc597a3`؛ DurableHost SHA-256 `274f2a23be4bdc94dc12335a3934b8f87fb5e8f7d4690ce218221719759454b1`.|
|Backend خصوصی|کامیت `7679cf85ace9754fead3a470919abc524bf7b69a`؛ app SHA-256 `8d241df8fa69edc8376db53a0269e253decaa44f693652ee29fc2f653a8882fe`؛ ناشر `3b1ec809c8926c94f4e30857ca0ad963f768b880ce1323cc19442e836bab46c3`. سورس عملیاتی main ادغام نشده. هویت app از checkout ویندوز با core.autocrlf=true و CRLF احراز شده؛ بازیابی باید همین هش را بازتولید کند.|
|مصوبه و حفاظت|هش مجموعه انتشار `08485f09fd840f072844344e1b58762bd2364dc5376bc8b608d9360c035741f5`؛ بسته خصوصی رمزنگاری‌شده و دانلود احرازشده، asset `948031590` SHA-256 `be0525075ea8d073b3e712f10a45f9c4fdeb9bfeba7e9f19bed8af83f245e077`. بدون محتوا یا کلید در سند.|

|انتخاب پروفایل خصوصی (یکی در هر زمان)|SHA-256 انتشار C02|SHA-256 پروفایل منبع|SHA-256 پروفایل تونل بازبینی‌شده|
|---|---|---|---|
|`signed-ed25519`|`64d3b364baff39f2d169338f60422235647a5f7445bf263c3830b82bc7a44404`|`7ecc9b63520b67892cacff351e5d61cbedde3988834b6ed61a267e20cd82b9f4`|`04b7c6603fc3e4346811191fbc6ee7d154cc647349daa3c137e2801af00d3586`|
|`signed-es256`|`319f81232af6525f54cbaeae546190e75dc1b9b7942afcde3edab248bfe22fcb`|`6262d4621b4d462a7eaa1605d9d909eade48a21212dfd4ad5e3b1c9b4be4d487`|`457b8f15d39d6be4ba7e4647b4ad8ec8a21c7343ecab67eb20e09bc4b989c526`|
|`signed-hmac`|`d1c903eae1417a4eede52cd6cd088d6a248586324cb9588b684940b3c409ee87`|`f01f5a85d6e6684bf3f214a630a7e090e054cac648b320858494e3c424bf8ec6`|`755792d20a8fecb18be4a3b7d14aca86339a8f85a028a4769403ba403252b666`|
|`durable-bsi`|`de3464e56ca4b2641f0c1e0fb6b3cbd2ff146e6e5ee0c1f20b24a85b742910ca`|`013d1e1c2574a40b7d4915f3f6189ecdc1539938de2b788d59382de970642415`|`09b26b40d833f11bfd974eda8021c1aa5764ba3b29d7a3c6ff6bbd39a115e92f`|
|`final-get`|`7dc9110f7b5f6cf30f748532f591fcb01d6e0c7452a185802ebc6ba4de706d6a`|`c1d95be8e5006d6e94cf4bed1a7a928893053a1eea8b3bfa9bd4b804c4297b72`|`04d0b09c14a82376ae7cdc23da6cd259b39aea55cbb09e1750df08dac1524e7f`|
|`final-post`|`bad84a73619527f7debee08880b6e6fa4a7c47598dbbefa1e9929281d508decd`|`f77616be38afb6993fb1186264acb99a502847f2fdc7d9694bd989bbfea83f9b`|`103a2c8d15ffbb974a9317f168b0f9818c0b200097915796e4bd793a1435c386`|
هر پوشه انتخاب تاریخی DEV17 در `private-component-backend-review-r2/<label>` شامل `profile.json`، `publication.approved.json` و `shahab-local.yaml.review` است. فقط همان سه هش با انتخاب مالک تطبیق داده شود؛ هیچ انتشار دیگری یا راه‌اندازی هم‌زمان مجاز نیست. نسخه قبلی پیش از هر جایگزینی حفظ شود؛ فرمان واحد بخش ۴ بدون تغییر است. برای ادامه‌پذیری، پایگاه مستقل توسعه P16 موجود و هویت مصوب لازم است؛ مالک مسیر تونل را راه‌اندازی می‌کند و ادامه سه نشست با همان اتصال و حساب، بدون بازپخش manifest و بدون راه‌اندازی مجدد تونل انجام می‌شود. هیچ مسیر فاز یک، اعتبارنامه خام یا کلید جدید ایجاد نمی‌شود.

**نامزد تاریخی DEV17 افزایشی — قرارداد خواندنی POST، P04، مصوبه مالک ساعت ۲۱:۱۱:۴۶ تهران ۲۶ دسامبر ۲۰۲۶؛ فقط مرجع بازگشت.**

همان Wheel DEV17 و مسیر Backend/SessionV2 حفظ شده‌اند. تشخیص کنترل‌شده نشان داد Host قبلی در قرارداد دارای resource_policy_v1 کنترل‌کننده بومی نداشت. اتصال مستقیم RuntimeController و resource_gate موجود به Host و worker، بدون Job موازی، و همگام‌سازی schema قرارداد خواندنی انجام شده است؛ ناشر C02 همان مسیر واقعی Backend است. تست‌ها: ۳ آزمون بومی/ناشر و ۱۰۶ رگرسیون Backend موفق؛ app واقعی و worker بومی با قرارداد مصوب تا کشف ابزارها و پاک‌سازی منابع آفلاین احراز شد، بدون dispatch. **این مسیر تاریخی با ۲۰/۲۰ رکورد و ۱۲۰/۱۲۰ فیلد، ۳ درخواست واقعی و تسویه موفق پذیرفته شد؛ مسیر جاری نیست.**

|جزء نامزد جاری|هویت احرازشده|
|---|---|
|Core یکتا|`0.2.7.dev17`؛ سورس `ab90a7c6c42bc47fd75a6f811ae902a561886165`؛ Wheel `a76ea5ca8fdeff451937c393f246f54e20caf27fd24079be59910e5c3ef12b91`؛ Manifest `e6a9a0b8c590c70dcae189a0fe275aae78633064316b91fddb815139cd5e03f7`؛ Lock `849c141d58a184baf5b4786ad3b8efdc25566ef8be3d0062fa11f91e5fc597a3`. همان artifact واقعی آزمون GET، بدون Wheel تازه یا مسیر موازی.|
|Backend / ناشر|کامیت بازیابی خصوصی `93465235b128f5dc58109d715ce1b70e914a96f0`؛ app SHA-256 `31cbe3b19ba66ad55c0218a9af07e6e8e8cdfc0ce0d4b10dddc6da0b268a6305`؛ ناشر `3b9942ab23ec563dac8f6c996c9e2f8720d34757c727af6e8ec80716f78db800`. نسخه فعال قبلی GET دست‌نخورده، سورس در main ادغام نشده.|
|انتشار مستقل C02|`SHAHAB-P04-DEV17-POST-C02-OWNER-REVIEW-20261226`؛ SHA-256 `35b745c803d583c41558b2441fd7b2e732adf00ab45d59cc1394650fc53a3fb3`، `private-post/shahab-tourism-dev17-post-c02-approved.json`. قرارداد خواندنی عمومی شعب تهران از شاهد P17؛ دامنه exact و روش سه‌مرحله‌ای، nonce تازه، pin ۱۴ مؤلفه و اعتبار قراردادی تا `2026-12-26T19:40:27.765159+00:00` محدود به اختیار واقعی حساب در اجرا. هیچ token، پاسخ، cookie یا manifest مصرف‌شده بازپخش نمی‌شود.|
|پروفایل منبع|`private-post/tourism-branches-read-profile.json`؛ SHA-256 `f77616be38afb6993fb1186264acb99a502847f2fdc7d9694bd989bbfea83f9b`، عین پروفایل ساختاری ثبت‌شده P17. قرارداد read-only در ناشر مصوب؛ ایمنی و بودجه از C02.|
|پروفایل استاندارد خصوصی|هش دقیق جدید `72b1c400e408ce963adf1425c69c55bb0555aa30a438a1001e2465fa62c41200`؛ نسخه بازگشت GET DEV17 `782038595bb9e677749f6ff13ff0a7ed32d52feb218d0a2654b72ce52fd5a324`. فقط command عوض شده؛ کنترل حمل، Tunnel ID، مرجع اعتباری و سلامت بدون تغییر. فایل پیشنهادی `private-post/shahab-local.dev17-post.yaml.review`.|
|وابستگی‌ها|همان محیط مستقل P04 و lock تکمیلی Backend احرازشده، بدون نصب یا base-site-packages تازه.|

**ارزیابی واقعی C02 برای بازیابی مصوب:** پرسش طبیعی درباره فهرست شعب شهر تهران بانک گردشگری و نشانی رسمی؛ قرارداد عمومی خواندنی پیشین سه درخواست واقعی GET/GET/POST، ۲۰ رکورد و ۵۱۴۲۹۰ بایت داشته است. مجوز جدید C02 سه dispatch، ۳MB داده و یک اقدام خواندنی مطابق ساختار قرارداد، با expiry واقعی حساب مالک؛ هیچ سقف آزمایشی ۶۰/۱۸۰ ثانیه و هیچ عملیات تغییردهنده، ورود حساب بانکی یا مجوز دور زدن وجود ندارد. این شاهد آزمون قرارداد موجود است، نه پذیرش عمومی تمام POSTها، خودمختاری کشف همه بانک‌ها، تولید یا P04 کامل.

**فعال‌سازی جاری:** مالک ابتدا فقط فرایند تونل شهاب قبلی (GET) را در پنجره خودش متوقف می‌کند؛ FigCraft دست‌نخورده. پس از ادغام صرفاً مستنداتی این مرجع، احراز عدم اشغال پورت 8770، تطبیق هش‌ها و حفظ نسخه GET قبلی، جایگزینی پروفایل استاندارد با نسخه POST مصوب طبق اجازه مالک و سپس اجرای تنها فرمان بخش ۴ توسط مالک. هیچ Restart، توقف یا راه‌اندازی مستقل توسط ایجنت مجاز نیست.

**نامزد پیشین DEV17 GET — P04، شاهد زنده موفق و مرجع بازگشت (نه مسیر جاری).**

این نامزد پیشین از DEV14/P17 و DEV15/R1–R3/Redirect ساخته شد. در زمان انتشار نخست پذیرش زنده صفر بود؛ پس از راه‌اندازی دستی، شاهد معتبر GET در ۲۶ دسامبر ثبت شد؛ P04 همچنان خاتمه نیافته است. مالک در ساعت ۲۰:۲۰:۴۶ تهران سیاست واقعی C02 بدون سقف ثابت آزمایشی را تصویب و در ساعت ۲۰:۳۴:۰۸ تهران انتشار دقیق و بودجه ارزیابی‌شده همان بازیابی را تأیید کرد. اصلاح SessionV2 سقف ثابت ۶۰/۱۸۰ ثانیه و شرط ویژه گردشگری را حذف می‌کند؛ Backend فقط انتشار C02 دارای هش مستقل مصوب را می‌پذیرد. سیاست، محدودیت واقعی هزینه/منابع/اختیار، اعتبار حساب، scope، تسویه و fail-closed حفظ شده‌اند. این تغییر تأیید یک نسخه نهایی تولیدی یا پیاده‌سازی کامل ارزیاب خودکار بودجه برای تمام درخواست‌ها نیست.

|جزء نامزد پیشین GET|هویت احرازشده در آن اجرا|
|---|---|
|Core یکتا|`0.2.7.dev17`، کامیت سورس `ab90a7c6c42bc47fd75a6f811ae902a561886165`، Wheel SHA-256 `a76ea5ca8fdeff451937c393f246f54e20caf27fd24079be59910e5c3ef12b91`؛ Manifest `e6a9a0b8c590c70dcae189a0fe275aae78633064316b91fddb815139cd5e03f7`؛ Lock `849c141d58a184baf5b4786ad3b8efdc25566ef8be3d0062fa11f91e5fc597a3`. دو ساخت همسان و نصب واقعی در محیط مستقل؛ تاریخچه DEV14/15 محفوظ.|
|Backend / ناشر|کامیت بازیابی خصوصی `2e6ae87749d6fb7b33d86c655e8c6bfdad6bf437`؛ digest درخت app `57c7438e556da8fc9b98e1a4dc681ba0f73e377d772a96dbf08814137413bb4c`؛ ناشر `3255342f4e0ac2b30c5524f8ecd9d7fc0329143460e4732ad07817dc0099c26b`. تغییر سورس در main ادغام نشده است.|
|انتشار مستقل C02|`SHAHAB-P04-DEV17-C02-OWNER-REVIEW-20261226`؛ SHA-256 `78e2b2d01954f0553f5756cb7d48597bc1e0c7b7515c9f7f032ce2fbbefab0e3`؛ فایل `private/shahab-tourism-dev17-c02-approved.json`. چهار scope کاتالوگ، یک selected scope و یک exact hop قبلاً مصوب؛ ۱۰۵ مسیر مجاز از ۷ مقصد یکتا، هیچ ترتیب ابزار یا آرگومان تحمیل نمی‌شود.|
|پروفایل منبع|`private/tourism-bank-profile.json`؛ محتوا عین پروفایل مصوب قبلی، SHA-256 `c1d95be8e5006d6e94cf4bed1a7a928893053a1eea8b3bfa9bd4b804c4297b72`. سقف پاسخ جاری از مجوز C02 می‌آید، نه از پروفایل.|
|پروفایل خصوصی استاندارد|`%APPDATA%\tunnel-client\shahab-local.yaml` باید SHA-256 `782038595bb9e677749f6ff13ff0a7ed32d52feb218d0a2654b72ce52fd5a324` داشته باشد؛ نسخه بازگشت DEV15 `f3654e53a5a80e136079987796b1a3c62899f5486ea4fc60cec760d4e04c1d1e` محفوظ. فقط command عوض شده؛ control plane، tunnel ID، credential reference، سلامت و تنظیم دیگر عین مانده‌اند. پروفایل پیشنهادی در private نامزد تا تطبیق و اجازه جایگزینی جدا می‌ماند.|
|محیط مستقل|Python 3.12.10 و مجموعه نصب‌شده دقیق Core؛ ۱۴ بسته backend قبلاً شناخته‌شده با نسخه و هش P03 به همان venv افزوده شدند؛ lock تکمیلی SHA-256 `769c97ae65676a0df18c67b6930214bcfe3a4312e8541a648b5fa259e033e252` و `pip check` موفق؛ هیچ وابستگی base-site-packages ضمنی یا مسیر جایگزین نیست.|
|شواهد تاکنون|۱۱۲ آزمون آفلاین DEV17 قبل از اصلاح C02؛ ۲ آزمون جدید C02 و ۱۰۰ رگرسیون Backend موفق، ۴ آزمون ناشر/Host موفق؛ ساخت واقعی app تا مرز listener بدون فعال‌سازی موفق. آزمون مرزی native P08 و PNG/JPEG در اجرای مجدد موفق؛ خطاهای گذرای قبلی حفظ و علت نهایی آنها نامعلوم است. در زمان پیش‌پرواز درخواست واقعی انجام نشده بود؛ اجرای بعدی ۶ فراخوانی/۶ درخواست/۳۴۷۹۰۳ بایت، GET_ACCOUNTING_PASS، شاهد مستقل ۴۲ خدمت و ۱۹ گزاره و هر دو جدول و FAQ را ثبت کرد؛ هر ۶ هش خروجی با ثبت Backend مطابق بود. مبلغ ازدواج در منبع مربوط به ۱۴۰۴ است، نه رقم قطعی امروز.|

**ارزیابی تاریخی مجوز C02 برای بازیابی GET پیشین:** مقایسه شرایط، مدارک و روش درخواست وام ضروری و ازدواج گردشگری، دسترسی عمومی و بدون نوشتن/اطلاعات شخصی. ۲۴ واحد هزینه واقعی با قیمت واحد فعلی مسیر، ۳۲ dispatch شامل redirect، ۱۰۰MB کل و ۲۰MB پاسخ مطابق کنترل موجود؛ مهلت مستقل آزمایشی وجود ندارد و انقضا در حد اعتبار واقعی حساب/اختیار مالک است (حداکثر ۳۶۰۰ ثانیه از سازوکار موجود حساب). این مقادیر تخصیص اختیار C02 پس از ارزیابی کلاس درخواست هستند، نه محدودیت ثابت جعبه‌ابزار یا سیاست تولیدی دائمی. ایجنت ابزار، آرگومان، ترتیب و کفایت را آزادانه تعیین می‌کند؛ اگر اختیار کافی نیست، دور زدن یا افزایش خودسرانه مجاز نیست.

**گام فعال‌سازی تاریخی GET (نه مسیر جاری):** پس از ادغام صرفاً مستنداتی این مرجع، احراز عدم اشغال پورت 8770 و عدم وجود فرایند تونل متعارض، تطبیق دقیق هویت فایل‌ها، حفظ پروفایل قبلی، جایگزینی فقط پروفایل استاندارد با نسخه بررسی‌شده طبق مجوز مالک، سپس اجرای تنها فرمان بخش ۴ توسط مالک. هیچ Restart، راه‌اندازی جداگانه Backend، تغییر اعتبارنامه یا اجرای فرمان توسط ایجنت مجاز نیست. گیت ۶ با درخواست طبیعی و شواهد کامل و زنده هنوز OPEN است.

**نامزد تاریخی پیشین اصلاح Redirect مسیر ثبت‌شده گردشگری (مصوبه مالک، ۲۵ دسامبر ۲۰۲۶؛ نه مسیر جاری).** در اجرای واقعی پس از Restart دستی، از ۳ فراخوانی، ۲ درخواست زنده HTTP200 انجام شد؛ رسید ۱۳۱۰۲۹ بایت، settled=true، completed=false ثبت کرد. مردودی جزئیات وام ازدواج به سقف دو فراخوانی مربوط نبود: سقف نامزد ۲۰۰ بود. تابع واقعی Host برای لینک مستقیم ضروری یک scope و برای لینک کوتاه ازدواج صفر scope برگرداند. بررسی مستقل صرفاً وضعیت HTTP لینک کوتاه نشان داد `/s/mfabyEz` پاسخ 302 با مقصد رسمی `/fa/general_content/332469-تسهيلات-قرض-الحسنه-ازدواج.html` می‌دهد، بدون دنبال‌کردن انتقال. علاوه بر scope مفقود، نامزد پیشین Redirect را صفر کرده و اعتبارسنجی R1 انتقال را نمی‌پذیرفت.

اصلاح سه مرز، با حفظ معماری موجود C02/SessionV2/Host: scope لینک کوتاه فقط برای service_details گردشگری و entity ثبت‌شده در والد زنده همان نشست؛ اجازه exact hop مصوب از لینک کوتاه به URL واقعی همان بانک و scope مقصد؛ اتصال آن به رزرو اولیه، تسویه redirect پیش از رزرو بعدی و تطبیق مستقل زنجیره/هویت/بایت‌ها در رسید. لینک کوتاه **seed** نشده، انتقال عمومی، خارج از دامنه و مقصد نامعتبر ممنوع است. فقط همان مسیر مصوب 302 قابل استفاده است. سقف Redirect موجود در BankProfile (۴) بازگردانده شد، ولی اختیار hop به فهرست دقیق مصوب محدود است؛ محدودیت‌ها و اختیارهای نسل/نشست آزمایشی ۱۸۰ ثانیه‌ای قبلی دست‌نخورده‌اند. این مقادیر سیاست تولیدی نیستند. استقلال تصمیم‌گیری ایجنت و بازیابی فنی پس از رد یک ابزار در برنامه یکپارچه‌سازی جداگانه باقی می‌ماند؛ امنیت و fail-closed حذف نشده‌اند.

|جزء نامزد تاریخی DEV15|هویت و وضعیت در زمان مصوبه تاریخی|
|---|---|
|Backend، اصلاح Session و شاهد آزمون|کامیت محلی `9d3113577a69ef17e7b84073c3cb11447fc358e6` روی `4dea4ab92dfc6902e909b7d0e910aee79b88e7a5`؛ درخت بایت‌های backend/app SHA-256 `16ddc170abc56b2d0e140d1ef98c929c71c92533650eaedf8ede985fd2f6eaa5`؛ mcp_session.py Windows `04574f8dc1c32e5901b22236dd3e50594088212eff89e484307c943e3854d2a3`.|
|ناشر Backend|کامیت محلی `18d95b847d18ed13fc5379535981cdd79da3fb67`؛ phase2_tunnel_host.py Windows `6ceb25714ad551df0f2ce7e7b811ab1bda48a28e7b8d63011954c415ca5b9cfd`.|
|Host Authority|کامیت محلی `d41531e398611e475e4c643b6fc6521fb58b3c2f` روی `a7cf32d2026765df5c746b3f1a6163ec879d42c7`؛ فقط test_host_authority.py Windows `f97dda4385fa5f62b2ea14f6205608813f69539d964307631dff8dd9d766b5aa` تغییر دارد. Wheel و manifest و lock و سایر pinها همان T20 تاریخی‌اند.|
|فایل انتشار خصوصی|مرجع مصوبه دقیق مالک `SHAHAB-CATALOG-REDIRECT-OWNER-REVIEW-20261225`؛ SHA-256 مستقل `a756eed459669f2528810e51194a249abe024403935f6120e347aaa19519bca2`؛ نام مقصد خصوصی `private/shahab-tourism-catalog-redirect-approved.json` زیر ریشه نامزد جدید. ۴ catalog scope و یک selected scope؛ یک tuple exact انتقال 302 مصوب، ناشر فایل دستکاری‌شده و هش غیرمصوب را رد کرد.|
|پروفایل استاندارد خصوصی|%APPDATA%\\tunnel-client\\shahab-local.yaml؛ SHA-256 جدید `f3654e53a5a80e136079987796b1a3c62899f5486ea4fc60cec760d4e04c1d1e`؛ فقط فرمان داخل پروفایل عوض شده، Tunnel ID و مرجع اعتبارنامه همان قبلی. نسخه قبلی `061d30dd337b378b178f69a583c1995eaebeac134452d85561506c28d4333c69` باید پیش از جایگزین‌کردن در پوشه review حفظ شود.|
|شواهد آزمون|۲ بازتولید نقص قبل؛ ۷ آزمون مستقیم متمایز، ۶۶ رگرسیون R1/R2/R3/SessionV2 موفق. آزمون مثبت دقیقاً ۳ call/۴ request، پذیرش و تسویه در یک نشست؛ مسیر نامجاز، مقصد اشتباه، پیشنهاد جعلی، شواهد جعلی و بودجه رد شدند. بررسی ناشر ۳/۳ ایستا؛ هیچ اجرای زنده نامزد جدید هنوز انجام نشده است.|
|وضعیت و نقش|OWNER_APPROVED_CATALOG_REDIRECT_CANDIDATE / OWNER_STARTUP_PENDING / LIVE_NOT_VERIFIED. مالک هر دو هش و انتشار مرجع را تأیید کرده؛ این ثبت فقط مستندات نامزد مستقل GET است، نه ادغام کد نرم‌افزاری یا پذیرش محصول.|

**حدود فعال‌سازی تاریخی DEV15 (فقط مرجع بازگشت، نه مجوز راه‌اندازی جاری):** پس از توقف دستی فرایند تونل قبلی توسط مالک، احراز عدم اشغال پورت 8770، تطبیق مجدد هش فایل‌ها و هویت نامزد، جایگزینی دقیق پروفایل و حفظ نسخه بازگشت مجاز است. سپس مالک فقط فرمان بخش ۴ را اجرا می‌کند. هیچ Restart، اجرای دستور دوم یا تغییر تنظیمات دیگری توسط ایجنت مجاز نیست. پذیرش واقعی پیرو گیت ۶، شامل خواندن فهرست و جزئیات وام ازدواج با انتقال واقعی و رسید هر درخواست، جداگانه ثبت خواهد شد.

**سوابق تاریخی نامزد آزمایش ثبات ۱۸۰ ثانیه‌ای (مصوبات مالک، ۲۴ دسامبر ۲۰۲۶؛ قبل از اصلاح Redirect).** در T20 سقف کل نشست ۶۰ ثانیه بود. نامزد 180 اولیه `61d7092` سقف کل را افزایش داد ولی در مرز `SessionV2._issue` به علت سقف ۶۰ ثانیه رد شد؛ بازتولید کنترل‌شده خط ۳۵۶ و بدون dispatch. اصلاح `e698d87` پذیرش کل ۱۸۰ را برقرار کرد اما آزمون مکث ۶۲ ثانیه‌ای، شکست تمدید نسل ۶۰ ثانیه‌ای و تسویه ناموفق را نشان داد. مالک سپس صریحاً هماهنگ‌کردن سقف هر نسل با ۱۸۰ ثانیه را فقط برای همین نامزد آزمایشی تصویب کرد. **کل نشست و TTL نسل هر دو ۱۸۰ ثانیه، نه سیاست محصول.** طبق ADR-RAG-10، بودجه محصول با توجه به پیچیدگی، ریسک و نیاز اطلاعاتی تعیین و مقادیر عددی پس از ارزیابی انتخاب می‌شوند؛ اصلاح اصولی استمرار نشست جداگانه است. پذیرش زنده نامزد نهایی هنوز احراز نشده است.

|جزء تغییرکرده|هویت نامزد جاری|
|---|---|
|Backend|Commit محلی `4dea4ab92dfc6902e909b7d0e910aee79b88e7a5`، والد `e698d879840936d6de5937cd9c1c4c21d98a07a0`، شاخه `fix/stability-test-180s`. فقط `mcp_session.py`، ناشر و آزمون مستقیم تغییر کرده‌اند؛ هویت Git ناشر (LF) SHA-256 `7ca9b8f1a97b0a8892c04037ab0bb11abc247784a1c7074d402d8dfe036eedde`، Snapshot Windows `f00fa04997228a959155746a478797b6e52be3a8aee3a674c624ff5279533b22`؛ درخت ۱۱۸ فایل Python backend/app `de1564e13bea495b5e60ae0a046af499cf13180e97d979bcad2f439060f8933a`، mcp_session.py Windows `e684fb20e4d1bedc1e7e679609086b3f95ffa30bfc0c2647541a798f904d7d4c`.|
|Snapshot اجرای Backend|زیر ریشه ثابت نامزد، `demo-stability-180-full/scripts/phase2_tunnel_host.py`؛ Snapshotهای T20 و 180 اولیه و اصلاح پذیرش (`demo/`، `demo-stability-180/`، `demo-stability-180-r2/`) محفوظ اما تاریخی‌اند. ۸۸۴ فایل tracked با Worktree کامیت‌شده تطبیق بایت‌به‌بایت داده شده‌اند.|
|فایل انتشار خصوصی|در همان adviser-private، `shahab-tourism-get-approval-stability-180-full-window.json`؛ هش مستقل `8bbd261992c8eeb75cb65c3d7f895ece62eeab4fd303eaa80da709ff3050a694`؛ مرجع `SHAHAB-STABILITY-180S-OWNER-APPROVAL-20261224` و مصوبه تکمیلی مالک برای TTL نسل ۱۸۰ ثانیه. نسبت به نسخه ۱۸۰ اولیه فقط generation_seconds=180 و backend_app_sha256 تغییر کرده‌اند؛ سقف کل همچنان ۱۸۰، چهار scope، هویت بانک، پروفایل و artifact بی‌تغییرند.|
|پروفایل خصوصی استاندارد|نام رسمی %APPDATA%\\tunnel-client\\shahab-local.yaml؛ SHA-256 نامزد جدید `061d30dd337b378b178f69a583c1995eaebeac134452d85561506c28d4333c69`. نسخه فعال قبلی ۱۸۰ اولیه `c465cdf70dd9da6969ede671af188b20cc9f21e99412092f8bf8daa0825c50e2` در `t20-owner-private/stability-180-full-review/shahab-local.previous.yaml` حفظ شده ولی برای راه‌اندازی معتبر نیست. نسخه T20 با هش `0d8ad07f26d1a4315edf928a36b6340cf6f599a7d582a626302e34c4c6602537` در `t20-owner-private/stability-180-review/shahab-local.previous.yaml` مرجع بازگشت قبلی و فقط با تصمیم مالک/تطبیق مرجع. فقط entrypoint، نام فایل انتشار و digest آن تغییر دارند؛ Tunnel ID و مرجع اعتبارنامه ثابت‌اند.|
|شواهد کنترل‌شده|۱۱ آزمون مستقیم و ۱۹ رگرسیون نشست: ۳۰/۳۰ موفق. Worker واقعی ایزوله: initialize، ۱۵ ابزار ثبت‌شده، Host generation=179s، بدون dispatch، بسته‌شدن و تسویه صحیح (completed=false به‌درستی به علت صفر فراخوانی). زنجیره fixture با مکث واقعی ۶۲ ثانیه: services/contact/service_details هر سه ok؛ ۳ call/۳ request، ۱۴۲۳۱۴ بایت، یک نسل ۱۷۹ ثانیه، زمان ۷۳٫۹۵۴ ثانیه، settled/completed=true. نوبت اول harness طولانی با TTL ثابت تاریخی ۶۰ رد شد؛ فقط policy آزمایشی از فایل مصوب خوانده شد و تکرار موفق بود. هیچ آزمون زنده بانک در نامزد نهایی اجرا نشده است.|
|کنترل‌های ثابت|چهار scope، ۲۰۰ درخواست/فراخوانی/هزینه، ۱۰۰ میلیون بایت کل، ۴ میلیون هر پاسخ، ۱۰ تمدید، اختیار/رضایت ۳۶۰۰ ثانیه، cache TTL و redirect صفر، pin و fail-closed، C02، Host Authority و تسویه بدون تغییر. فقط سقف کل و TTL نسل نامزد LOCAL Tourism GET برابر ۱۸۰؛ سایر policyها و `public_get_session.MAX_SECONDS` مستقل همچنان ۶۰. تغییر TTL به ۱۸۰ برای تولید/POST/بانک دیگر مجاز نیست.|

تمام اجزا و pinهای Runtime، Launcher، Python، Wheel، manifest، lock و پروفایل بانک دقیقاً همان مقادیر T20 در جدول‌های بعدی هستند. این ثبت مستنداتی به معنای Push یا Merge کد فاز دوم، پذیرش عملیاتی یا تضمین حل خطای زنده نیست.

**خط مبنای T20 و مرجع بازگشت (T21، ۲۴ دسامبر ۲۰۲۶؛ نه نامزد جاری):** هویت فنی در ۱۲ سناریوی کنترل‌شده پذیرفته شده است؛ وضعیت اولیه `APPROVED_FOR_CONTROLLED_GET_CANDIDATE` و LIVE_NOT_VERIFIED / ACTIVATION_PENDING_OWNER بود. این سوابق برای داوری و بازگشت حفظ می‌شوند.

|جزء|هویت نامزد آزموده‌شده T20|حدود|
|---|---|---|
|کلاینت تونل|OpenAI tunnel-client v0.0.20؛ git sha c2144b0904980bcbae2636cdca4f4167e9818e0b؛ مسیر همان C:\Tools\tunnel-client\tunnel-client.exe|باینری و نوع انتقال موجود بدون تغییر.|
|پروفایل تونل|نام رسمی %APPDATA%\tunnel-client\shahab-local.yaml؛ config_version=1؛ SHA-256 پیشنهادی `0d8ad07f26d1a4315edf928a36b6340cf6f599a7d582a626302e34c4c6602537`|نسخه پیشنهادی تا تأیید مالک فعال نمی‌شود؛ SHA-256 قبلی `44e6d43b98ff9c37c80fbe72e1ef46628f7751237bfe85c0d925096d1bf52303` برای بازگشت محفوظ است. شناسه تونل و مرجع فایل اعتبارنامه همان مقادیر خصوصی قبلی؛ مقدار کلید و محتوای YAML در Git ممنوع.|
|Backend T20|Commit `0b0a8e52596b19ac933b2da9b02b9f0af106c528`؛ والد T19 `25a0fdb5d662731f0066c196f5ba53d9ed3e528a`؛ شاخه fix/m03-t18-r2-backend|محتوای واقعی فایل ناشر در Git (LF): `d6ff87ef455b086f8cf52afde5d901b697c7ba0fdbceae0d7f863979bc1c4168`؛ نسخه آزموده Windows: `27659da77a61293bcaace8fb2092fc1eb2a332ec592b3463265060970cda22eb`؛ درخت ۱۱۸ فایل Python backend/app: `7309496bd1a31b46897ba05b16e9835589fddb2edc762744c880ef429f651d78`. هویت هر دو Commit محلی است؛ انتشار این سند به معنای Push/Merge آنها نیست.|
|Runtime و Launcher|MCP Commit `a7cf32d2026765df5c746b3f1a6163ec879d42c7`؛ هویت کامل نامزد در SHA-256 `a83af81414d62c349a07c7c851833d5b26656b2b83c4674eee98239e9a3c2118`|همان کد و بسته آزموده‌شده T19/T20؛ جدول pin زیر بخشی از هویت نامزد است.|
|Python و SDK|Python 3.12.10؛ MCP SDK 2.3.0؛ venv و base-test-dependencies نامزد، مطابق مسیرهای بخش ۳|استفاده از Python پایه یا Runtime قبلی به جای نامزد مجاز نیست.|
|Wheel و manifest و lock|Core 0.2.7.dev15؛ Wheel `1525aad99f4f036f87cdc9b166d61d8d1b2086d2ee843091347f5b3efbefff03`؛ manifest `9f51d1c22c62f1909842ae40515dfb3c05fc1f7b75c769e5e49f7d30e9ea79f2`؛ Lock `b7c8583d125453e9a9245fc2f2f3063363514f7ba66191755b41afb66c96fa27`|هویت به هش است، نه صرفاً شماره نسخه؛ verifier رسمی در محیط کنترل‌شده موفق شد. manifest به‌تنهایی مجوز عملیاتی نیست.|
|پروفایل بانک گردشگری|tourism-mcp-g05/config/bank_profile.json؛ SHA-256 `c1d95be8e5006d6e94cf4bed1a7a928893053a1eea8b3bfa9bd4b804c4297b72`|هش مستقل از پروفایل تونل؛ فقط دامنه عمومی GET گردشگری.|
|فایل انتشار خصوصی|فایل shahab-tourism-get-approval.json در adviser-private نامزد؛ SHA-256 مستقل `bc6a9d72f8a7bd8675a82a92c6f1f59fb28d6007553e83474f6f6b6790f3ad52`؛ مرجع `SHAHAB-M03-T20-OWNER-APPROVAL-01`|فایل خصوصی در Git قرار نمی‌گیرد و به manifest دستی نشست تبدیل نمی‌شود؛ صرفاً نشر چهار scope مصوب از ناشر مورد اعتماد Backend، با تطبیق هویت و binding داخلی SessionV2.|

هویت pin فایل‌های اجرایی MCP (SHA-256 بایت‌های آزموده‌شده؛ همگی در زیرپوشه mcp core/scripts):

|فایل|هش|
|---|---|
| `unified_local_runtime.py` | `00197bd709695a7d2b00b91c97dbe236f6ab4f912990b709706ac6be93d627c2` |
| `local_mission_server.py` | `4edc850cc9c41d96620716ddc301edbf49a1d041fabeeca5d37f63afe8d13457` |
| `public_get_session.py` | `85ca5cf766ab00ee80f2e76a98c7256429d3274ed6856b93b874a7a5af26b202` |
| `mission_catalog.py` | `f57b85846547732e3c8aeac129cdd44a8a4e0595c25f447e4350d670400de68f` |
| `independent_mcp_launcher.py` | `d1179ebf300bd23c1c4ee64687f4903075e42d72853b1ee4fb7c4650abaa7648` |
| `run_post_candidate.py` | `70b9cfe9d5967f589738100af581d68ff2472430243d1d0bf7087121de187dee` |
| `test_host_authority.py` | `fd6e7d2f35235bb6b96119dee2e06bdbb9ab5539773cdae348b69a8669b25925` |
| `post_candidate.py` | `d0772718e0a64ea724df027b265e0fcb982e420cb7a4fece8b20fb10baaacd9d` |

حدود این مصوبه T20: بانک tourism؛ فقط GET در www.tourismbank.ir، query=none، parent_evidence=same_session. سه catalog scope: service_details از services در /fa/sis_products_services/ و /fa/general_content/؛ read_document از documents در /fa/cdk/func/getFile/file_ctp_id/602/؛ یک selected scope: read_page از digital_systems در /fa/sis_products_services/. همان مرجع تصویب بالا در هر چهار scope؛ انتخاب ابزار، آرگومان، reference معتبر، مقصد و کفایت با ایجنت است. سقف‌های نامزد ثابت: ۲۰۰ فراخوانی، ۲۰۰ درخواست، ۱۰۰ میلیون بایت رمزگشایی، ۴ میلیون بایت هر پاسخ، ۶۰ ثانیه نشست، ۲۰۰ هزینه، ۱۰ تمدید، ۳۶۰۰ ثانیه اختیار، cache TTL و redirect صفر هنگام نشست. این محدودیت‌ها سیاست عمومی Discovery یا سایر بانک‌ها نیستند. POST و پذیرش تولیدی و زنده هنوز احراز نشده‌اند.

**تاریخچه اصلاح آزمایش ۱۸۰ ثانیه‌ای:** `61d7092e92dc496ec9463e128efe30864151d115` (PR272 مستنداتی؛ انتشار خصوصی cfbc037d…؛ پروفایل c465cdf7…؛ app pin 7309496b…) به دلیل مقایسه ۱۸۰ با سقف ۶۰ در Backend قبل از dispatch رد می‌شد. `e698d879840936d6de5937cd9c1c4c21d98a07a0` (انتشار dbba4196…؛ پروفایل پیشنهادی 467f18c3…؛ app pin d55b9d0b…) پذیرش اولیه را اصلاح کرد اما پس از مکث ۶۲ ثانیه‌ای، نسل ۵۹ ثانیه‌ای منقضی و تمدید ناموفق شد؛ receipt calls=1,requests=1,settled=false,completed=false. این دو نسخه برای داوری حفظ شده‌اند، **نه مسیر راه‌اندازی جاری**.

**سوابق تاریخی نسخه پیشین (حفظ برای داوری و بازگشت؛ نه مشخصات جدید راه‌اندازی):**

**نسخه‌ها و شواهد نامزد پیشین در ممیزی M02-T02 (تاریخی)** (نتیجه ممیزی ایستا M02-T02 و M01؛ نه ادعای نصب تازه یا اجازه راه‌اندازی در این مأموریت):

|جزء|نسخه / مرجع مشاهده‌شده|محدودیت|
|---|---|---|
|کلاینت تونل روی میزبان توسعه|OpenAI tunnel-client v0.0.20، مسیر مشاهده‌شده C:\Tools\tunnel-client\tunnel-client.exe|نسخه و فایل مؤثر در کنترل کامل اولیه، تغییر محیط یا مشاهده عدم تطابق بررسی می‌شوند؛ باینری دیگری انتخاب یا نصب نشود.|
|پروفایل محلی تونل|%APPDATA%\tunnel-client\shahab-local.yaml؛ config_version=1؛ SHA-256 مشاهده‌شده 44e6d43b98ff9c37c80fbe72e1ef46628f7751237bfe85c0d925096d1bf52303|ارجاع تثبیت‌شده به اعتبارنامه موجود از نوع file؛ نه مقدار کلید. شناسه همان تونل فعلی است؛ معیار هویت، تطبیق خصوصی تمام ID، نه صرفاً نام یا پسوند. اعتبار فعلی کلید و ارتباط زنده UNKNOWN.|
|Backend فاز ۲|shahab-demo، feat/adviser-scoped-public-read، PR269 Draft، HEAD 94b58b575aff563308e169fc1e2e6b3ee559c5ee؛ entrypoint: scripts/phase2_tunnel_host.py|در ممیزی، worktree چهار تغییر tracked محلی داشت: backend/app/api/v1/adviser.py، backend/app/application/tunnel_session.py، backend/app/main.py، scripts/phase2_tunnel_host.py. HEAD به‌تنهایی هویت فایل واقعی اجرا را اثبات نمی‌کند؛ بازبینی تغییرهای محلی و ثبت هویت دقیق نامزد، پیش‌شرط پذیرش نهایی است.|
|Runtime و Launcher|shahab-mcp، checkout مختلط PR27 در c2bfd2e13ea4335dc77bc5de45413070a911ca97؛ mcp core/scripts/unified_local_runtime.py و independent_mcp_launcher.py|PR31 با bcd8133903ec8ab3b1b26c970024cf40558d51b6 مرجع مقایسه فنی در سوابق پایین است؛ نباید آن را بی‌بررسی جایگزین checkout مشاهده‌شده کرد.|
|Python و SDK|Python 3.12.10، venv فعلی، MCP SDK 2.3.0، بسته جعبه‌ابزار مشترک (shahab-mcp-core) 0.2.7.dev15|در نامزد Windows، بعضی وابستگی‌های Backend از base site-packages خوانده می‌شوند؛ محیط تک‌قفل ایزوله و import کامل هنوز احراز نشده‌اند. نسخه‌های مشاهده‌شده را به‌عنوان پذیرش تولیدی معرفی نکن.|
|Wheel و manifest و lock|Wheel: SHA-256 ed8612f5e757b1143384c16283fc8ddb7bd0ff20c619c502bd9253d649be0f35؛ manifest: 392b57f30822ba4826e8cbe49ae05e5c6174a5dae6f1e83ed42b0076ca66f72d؛ lock: b7c8583d125453e9a9245fc2f2f3063363514f7ba66191755b41afb66c96fa27|manifest نامزد dev15 در وضعیت CANDIDATE_PENDING_OWNER؛ تأیید artifact و اجازه خواندن، دو گیت مستقل‌اند.|
|پروفایل بانک|tourism-mcp-g05/config/bank_profile.json متعلق به همان checkout Runtime|فقط مسیرهای HTTPS رسمی در www.tourismbank.ir و قرارداد GET موجود؛ read_contracts فعال در پروفایل ممیزی‌شده مشاهده نشد. POST گردشگری و سامان از این نامزد قابل استنباط نیستند.|

در PR269، اسناد تاریخی و کد نامزد هنوز در main ادغام نشده‌اند. قبل از اجرای تحت این مرجع، مالک باید تاریخچه/تغییرهای محلی نامزد، تطبیق اجزا، وضعیت پذیرش و همین بخش را تأیید کند. هیچ «آخرین نسخه» حدسی یا ارتقای خودکار در کار نیست.

### ۳. پیش‌نیازهای راه‌اندازی دستی (فقط مالک؛ کنترل کامل در شرایط مشخص)

**زمان کنترل کامل:** فقط (الف) راه‌اندازی اولیه، (ب) تغییر محیط مؤثر، مانند تغییر میزبان، executable، Runtime، وابستگی، پروفایل یا تنظیمات مورد تأیید، یا (ج) مشاهده شاهد عدم تطابق. در این سه حالت نسخه، هش، وابستگی، مسیر و تنظیم مؤثر مطابق فهرست زیر احراز و نتیجه با شواهد موجود ثبت می‌شود. در راه‌اندازی مجدد دستی روی همان محیطِ بدون تغییر و بدون نشانه عدم تطابق، از شواهد معتبر قبلی استفاده شود و فقط آمادگی جاری بررسی شود. ایجنت در هر مأموریت یا گفتگوی جدید ممیزی و محاسبه هش‌ها، بازخوانی همه وابستگی‌ها یا اجرای دوباره پیش‌پرواز کامل را تکرار نمی‌کند. کنترل‌های معمول اختیار، اعتبار نشست و اعتبارسنجی داخلی موجود محصول همچنان طبق قرارداد در هر درخواست اجرا می‌شوند؛ این قاعده آنها را حذف نمی‌کند.

۱. از PowerShell میزبان دارای دسترسی به منابع رسمی بانک استفاده شود. میزبان باید روشن بماند؛ مسیر دسترسی بانک از خارج یا میزبان دیگر به‌خودی‌خود معتبر نیست. ارتباط خروجی تونل و منابع بانکی دو مسیر متفاوت‌اند.

۲. فایل محلی واقعی %APPDATA%\tunnel-client\shahab-local.yaml باید موجود باشد و هش آن با نامزدِ پذیرفته‌شده تطبیق یابد. برای بررسی صرفاً متادیتا، مالک می‌تواند در مرحله اجرای مجاز از Test-Path و Get-FileHash -Algorithm SHA256 استفاده کند. محتوای کامل فایل، env یا کلید در گفتگو، Git، لاگ عمومی یا رسید منتشر نشود. مقدار کلید از مرجع خصوصی موجود خوانده می‌شود؛ نباید آن را در خط فرمان یا پیام دوباره وارد کرد.

در انتخاب نسخه واحد DEV24/R15 با انتشار معتبر یا بازگشت مصوب به مسیر تاریخی توسط مالک، هش پروفایل تونل بخش ۲ مستقل از هش پروفایل منبع و انتشار C02 است. انتشار این سند، جایگزینی پروفایل خصوصی یا اجرای تونل را خودکار نمی‌کند؛ تا تأیید مالک و تطبیق نسخه مؤثر هر سه مرجع، فعال‌سازی BLOCKED است. از نسخه قبلی و هش آن برای بازگشت نگهداری شود. بازگشت فقط با تصمیم مالک، تطبیق مرجع رسمی و بازگرداندن پروفایل و artifact سابق، سپس فرمان واحد بخش ۴ و گیت‌های بخش ۶ انجام می‌شود؛ بدون بازپخش درخواست مبهم.

۳. در کنترل کامل، مسیرهای مؤثر داخل پروفایل نامزد باید با هویت Runtime/Backend و میزبان مطابقت داده شوند. فرمان دقیق Python و آرگومان‌هایش در پروفایل موجود است و **نباید به شکل فرمان دوم مستقل در این راهنما یا shell دوباره‌نویسی شود.** برای تشخیص خطا، شکل مورد انتظار تنظیم مشاهده‌شده به‌صورت زیر ثبت می‌شود (این فهرست مشخصات است، نه فرمان اجرا):

**تنظیم مؤثر نامزد DEV33/R23 برای آزمون محلی G61–G68:** مالک جایگزینی واحد و دو نشر دقیق پس از قبولی CIهای مرتبط را تصویب کرده؛ PRهای 50 و 330 باز هستند. همان YAML، کلاینت، venv، دو checkout، listener 18770، کلید مدیریت/انتقال و فرمان بخش ۴؛ قبل از راه‌اندازی snapshot دقیق R65 و هویت نصب مطابق جدول ۲ و توقف مالک احراز شود. R62/R63 تاریخی‌اند، مجوز راه‌اندازی تازه نیستند. هیچ پروفایل بانک عملیاتی، مجوز دائمی، تغییر پلاگین، Restart خودکار یا آزمون تولید مجاز نیست.

**تنظیم مؤثر تاریخی DEV26/R17 (G57 LIVE_SCOPED_PASS؛ SOURCE_MERGED؛ SUPERSEDED):** Core واحد بدون تغییر، PR46 merge `c4c9ddca6fb553bea539915c9bacd5ac9fa2072a` (head exact `6a3c51b0f7b7cba5a51f4f45874c5eb45d5fa9f9`)، Wheel `c6dca38cd11b112a8548669161d08c087afa3ef4d0ddbe02810c8b3eb8898063`، manifest `d5a2769b129743e577b767ef7edd23057a87ee83364c5cc3f256648c03629eec`، lock `bf6c68a66209816187945dd3e04c5f13377bb51dbbd21838a3efa98d5c4c3ed1` و Runtime `ca2a945c8d57bad50abad9673097221d43335f522b91babfafdfa8be41b79b45` ثابت. Backend R17 PR318 merge `18042543983193f58bc015097c3dabfc8d42386c`، head آزموده `828e620d4f5c578db81df1641ab6a52576492a84` (صفر فایل متفاوت)، app digest `9b88e0e3541cd1fc2217ffafb958c86116f81ed29af31dfe898be439530ad697` (۱۱۸ فایل)، publisher ثابت. اصلاح عمومی ترجیح renewal قبل از مسیر صریح چندمنبعی؛ شرط جدید پذیرش یا سقف ثابت نیست، در صورت عدم امکان همان حداقل قبلی و کنترل Host/C02 اعمال می‌شود. دو نشر دقیق تازه در همان رجیستری، بدون تغییر scope/policy/budget/TTL مصوب: [saman](https://github.com/Brotherlouiee/shahab-phase2-recovery/blob/96a05fafc974bc1a029064dc866c819720ceacd3/development-pins/G57/saman-dev26-r17-c02.proposed.json) `55f0f617e327bb2c026b16c103f35561c1843e4cf80ec7ac3c7c547ef2080b15`؛ [tourism](https://github.com/Brotherlouiee/shahab-phase2-recovery/blob/adf21ced9109212e947d441b24157252cfdcf6f9/development-pins/G57/tourism-dev26-r17-c02.proposed.json) `e689f10e7f1cee2739af43c47b3d8e54cbccbde71b957e7754a60e871cfc02ba`. R25 و TED بازنشسته/منقضی؛ هیچ C02 تاریخی تکرار نشود. همان venv، همان YAML SHA256 `f18701b47acdbe4f079721030438ece9af1de0edc9745d972c7b7acd0e8adc20`، کلید مدیریت/انتقال، listener 18770 و فرمان واحد بخش۴؛ FigCraft مستقل. مالک پس از CI، فقط Backend در checkout موجود و snapshot R26 امضاشده SHA `e37abce044909364e6b4bc7e42a38ee9dec745fea457d7610e33eae875351cde` را تصویب و تونل را راه‌اندازی کرد؛ durable26 احراز، اعتبار نشرها تا ۱۷:۵۱:۴۵ تهران ۲۹ دسامبر ۲۰۲۶. راه‌اندازی تازه فقط طبق مرجع و اختیار معتبر توسط مالک. [شاهد نقص R16](https://github.com/Brotherlouiee/shahab-phase2-recovery/blob/349a69fd29c0aeb89681ce7a647b784fb4959ba5/reports/G54-G60/G57_DEV26_R25_PARTIAL_REAL_FAILURE_WITNESS.json)؛ رگرسیون آفلاین ۲۴/۲۴ و ۸ CI موفق. [شاهد زنده R26](https://github.com/Brotherlouiee/shahab-phase2-recovery/blob/f897c04208ead4966c3bd3f215f3327faa26474f/reports/G54-G60/G57_DEV26_R26_LIVE_WITNESS.json)، سامان ۱۴ و گردشگری ۲ HTTP200/TLS، ۴/۴ SHA و bytes canonical، ۱۹ گزاره داوری مستقل (۱۵ لفظی، ۴ عنوان معادل همان href)، دو receipt کامل. هر نشست در یک نسل تکمیل شد؛ تعویض طبیعی نسل در R17 رخ نداد، آن حالت در رگرسیون کنترل‌شده و شاهد تاریخی G52 احراز شده است. G57 بسته در دامنه مصوب، G58 باز؛ این پذیرش تولید نیست.

**تنظیم مؤثر تاریخی DEV26/R16 (G56 LIVE_SCOPED_PASS؛ سورس ادغام‌شده):** همان venv، checkout Core/Backend، YAML SHA256 `f18701b47acdbe4f079721030438ece9af1de0edc9745d972c7b7acd0e8adc20`، کلاینت، کلید مدیریت/انتقال و listener 18770. Core PR46 merge `c4c9ddca6fb553bea539915c9bacd5ac9fa2072a`، head آزموده `6a3c51b0f7b7cba5a51f4f45874c5eb45d5fa9f9`، صفر فایل متفاوت؛ Wheel `c6dca38cd11b112a8548669161d08c087afa3ef4d0ddbe02810c8b3eb8898063`، manifest `d5a2769b129743e577b767ef7edd23057a87ee83364c5cc3f256648c03629eec`، lock `bf6c68a66209816187945dd3e04c5f13377bb51dbbd21838a3efa98d5c4c3ed1`. فقط DEV26 نصب؛ Runtime `ca2a945c8d57bad50abad9673097221d43335f522b91babfafdfa8be41b79b45` و Backend R16 merge `82f209335ad2d5806b852a95164a45f6484b3203`، head آزموده `82d9a374bb5f7dc28dae85ecb5fd63900cdd8e9f`، app digest `82d394e7cd67aaefd17456af72729dca3171d8ebc4b37146ed1cce381d4c1571` بدون تغییر. [شاهد G56](https://github.com/Brotherlouiee/shahab-phase2-recovery/blob/f2f9e6ec86b583b4e824d256bdbbf2d283f31c05/reports/G54-G60/G56_DEV26_R24_R25_LIVE_CURSOR_WITNESS.json)؛ snapshot R24 `fd9e4f2360d64120174f9c4a0be87e2ca9a3c73db7f0e7b701c7d0261b8edf86` آزمون موفق TED، سپس durable R25 `807e0a99e0a18f1e72f30bbd5077689dc5c0ac7a67cda6e02695396191b4140e` فقط سامان `094861573cc77155ab806a84314e44c53968a21b126d475ebe73f723dabc65c8` و گردشگری `ec743f7976debd867ed7e5c9629a638b87ecd01a9308372deb34607046f4c42f` با همان سیاست و بودجه؛ انقضای نشرها ۱۶:۴۷:۱۱ تهران، عمر هویت محلی مستقل. TED `1e8a45cd0918440b9d7688cb604f281b43a63e5d24bc3e961561cf593afa1a73` retired و خارج از inventory، نه بانک جدید یا مقصد محصول؛ تکرار ممنوع. هیچ restart پس از آزمون و لغو، FigCraft مستقل. شروع تازه فقط پس از تطبیق مرجع main، نسخه نصب‌شده و نشر معتبر مصوب، فرمان واحد بخش ۴ توسط مالک. هیچ state حساس یا Cursor خام در گزارش افشا نشده است. G56 در دامنه مصوب بسته؛ G57 هنوز باز، این پذیرش تولید نیست.

**تنظیم مؤثر تاریخی DEV25/R16 (رفع حامل، پذیرش زنده GET/POST):** همان YAML با SHA256 `f18701b47acdbe4f079721030438ece9af1de0edc9745d972c7b7acd0e8adc20`، همان کلاینت، venv، مسیر checkout Core/Backend، listener 18770 و فرمان بخش ۴. مالک پس از CI و تصویب دقیق، DEV24 را در همان نصب با DEV25 جایگزین و خود تونل را راه‌اندازی کرد؛ فقط DEV25 نصب، FigCraft مستقل. Core merge `640e034789ad3b18a6e3ab08ff9fa98e598e9ab2`، head آزموده `d8bdfaca84ff03215ef4d3bbeba2072ced5fa4f8` (صفر فایل متفاوت)؛ Wheel `afb0ad7b7240cce526905369187385c6bc4cf986cd8ad9c711137a19a4eb8425`، manifest `21e84bdc910a52c88009f9ddc73597a199bdbe63dcc4de63635c3773f5fe0d83`، lock `3e2757e8f20b521d86d8c3767213f6aedd5814b833ca43f5a83b2d0d67c074c3`، Runtime `ca2a945c8d57bad50abad9673097221d43335f522b91babfafdfa8be41b79b45`؛ Backend merge `82f209335ad2d5806b852a95164a45f6484b3203`، head آزموده `82d9a374bb5f7dc28dae85ecb5fd63900cdd8e9f` (صفر فایل متفاوت)، digest app `82d394e7cd67aaefd17456af72729dca3171d8ebc4b37146ed1cce381d4c1571` (۱۱۸ فایل)، publisher بدون تغییر. [snapshot R23](https://github.com/Brotherlouiee/shahab-phase2-recovery/blob/bc8e13c9e6e62b4e83917bf6ca8c50091d655cb7/reports/G54-G60/MCP-DELIVERY-LIVE/G56_R23_SIGNED_SNAPSHOT.json) SHA `99c0bc30e627fc36ee9e80e627d5062b8dbc508ce121d02fdc08e81944725e4b`؛ سامان R20 و گردشگری GET تازه R23، POST R22 مصرف و retired. تاریخ اعتبار گردشگری ۱۵:۵۹:۲۶ و سامان ۱۶:۲۰:۵۱ تهران؛ هویت محلی و محدودیت‌های درخواست مستقل‌اند و ممکن است زودتر منقضی شوند. هیچ اختیار منقضی یا مصرف‌شده بازپخش نشود. این پذیرش رفع حامل است، نه خاتمه G56 یا ادعای تولید.

**قاعده تحویل نتیجه در نسخه واحد DEV25/R16 و جانشین DEV26/R16 و R17:** سقف حامل Secure MCP Tunnel در [مرجع رسمی OpenAI](https://developers.openai.com/api/docs/guides/secure-mcp-tunnels#limits) ۱۲۰ ثانیه از ورود به صف تا تحویل است؛ این سقف بر بودجه و مدت مأموریت بانک تحمیل نمی‌شود. شاهد G55 پاسخ Backend تکمیل و تسویه ولی تحویل حذف شد؛ G56 وقفه polling و عدم dispatch درخواست سوم. در مسیر Backend، `call_get`، `call_post` و `call_parallel` ثبت عملیات و دریافت handle را از اجرای بانک جدا می‌کنند. `read_operation` فقط نتیجه همان bank/session/operation را با اختیار معتبر می‌خواند؛ تأیید دریافت پس از مصرف نتیجه، یا بستن صریح نشست GET در پایان، و polling وضعیت مجاز است. در صورت گم شدن ACK ابتدا `list_routes.delivery_operations` و وضعیت همان operation_id بررسی شود؛ نتیجه مبهم هرگز بازپخش نشود، polling اجرای بانک نیست. هیچ تغییر پورت، کلید، پلاگین جدا، یا Restart خودکار. [شاهد واقعی خطا](https://github.com/Brotherlouiee/shahab-phase2-recovery/blob/72e4674dad18d7e28a08d63a37e18bb04154475f/reports/G54-G60/G56_PARTIAL_AND_MCP_TIMEOUT_WITNESS.json). آزمون زنده GET و POST با تحویل بعد از ثبت، بازیابی نتیجه پس از وقفه طبیعی carrier و تسویه مستقل موفق شد؛ Cursor واقعی G56 سپس با DEV26 و شاهد مستقل بالا احراز شد.

**تنظیم مؤثر تاریخی DEV24/R15:** همان YAML و فرمان فرزند G50/G51، همان venv که DEV23 از آن حذف و فقط DEV24 نصب شده و همان checkout Core/Backend به R15 منتقل شد؛ listener 18770. snapshot ۱۵ GET و snapshot ۱۶ POST ترتیبی در همان PID تونل 17672 بدون Restart احراز شدند. FigCraft PID1964 مستقل و دست‌نخورده، هیچ کلید، پورت، نصب یا پروفایل موازی تغییر نکرد. نشر POST مصرف شده و GET گردشگری بازنشسته؛ شروع تازه فقط با نشر معتبر و مرجع جاری.

**تنظیم مؤثر تاریخی DEV21/R12:** همان YAML و فرمان فرزند G50/G51، Python و checkout واحد Core/Backend و listener 18770. پس از توقف مالک، یک نصب DEV21 جایگزین DEV20، head و manifest/code pins exact، snapshot ۱۱ تنها رجیستری انتخاب‌شده پس از پیش‌پرواز ناشر؛ هیچ نصب موازی، هیچ تغییر FigCraft، کلید یا پورت. مالک تنها فرمان بخش ۴ را اجرا می‌کند.

**تنظیم مؤثر تاریخی DEV20/R12:** همان YAML و فرمان فرزند G50/G51، Python و Core DEV20 و checkout واحد Backend و listener 18770. فقط app/ناشر دقیق R12 جدول ۲ و snapshot امضاشده revision ۹؛ پس از احراز توقف مالک، بایت‌های دقیق و انتخاب اتمی snapshot، مالک فرمان واحد بخش ۴ را اجرا می‌کند. هیچ تغییر کلید، پورت، فرمان، پروفایل بانک یا نصب موازی؛ FigCraft مستقل. دو نشر تا انقضا یا لغو معتبرند، نه C02 یک‌بارمصرف؛ هیچ مجوز تاریخی بازپخش نمی‌شود.

**تنظیم مؤثر تاریخی R11 (نشر reusable لغوشده؛ نه مجوز راه‌اندازی دوباره):** همان YAML و فرمان فرزند G50/G51، همان مسیر Python و Core DEV20 و checkout واحد Backend و listener 18770. فقط app/ناشر دقیق R11 جدول ۲ و snapshot امضاشده revision ۶ با سیاست سامان جایگزین می‌شوند؛ هیچ تغییر کلید، پورت، فرمان، پروفایل بانک یا نصب موازی. تا احراز توقف مالک، تطبیق بایت‌ها و انتخاب snapshot مجاز، راه‌اندازی BLOCKED. بعد از شروع مالک، هیچ Restart یا انتشار مجدد برای سؤال بعد لازم نیست؛ در پایان آزمون لغو snapshot revision ۷ مصوب در همان فرایند اعمال شد؛ انتخاب مجدد revision ۶ یا digest لغوشده ممنوع است.

**جدول هویت تاریخی نامزد آزموده‌شده G51 (Windows مالک؛ دو C02 مصرف‌شده، نه مجوز راه‌اندازی تازه).**

|فیلد|مقدار مورد انتظار|
|---|---|
|Core/Runtime/Host و Python|همان مسیرهای دقیق G49 جدول تاریخی زیر؛ همان venv، اکنون فقط DEV20 با هویت جدول ۲.|
|Backend|همان checkout واحد و R10؛ PR298 فقط pin CI و رگرسیون، app/publisher بدون تغییر.|
|نشر و پروفایل|همان `g50-r10-private-review` و مدیریت مالک؛ فقط snapshot امضاشده revision ۵ پس از تطبیق؛ سه نشر G50 مصرف‌شده، بازپخش ممنوع.|
|انتقال|کلاینت، STDIO، port 18770، مسیر کلید و health قبلی ثابت. FigCraft مستقل.|
|فعال‌سازی تاریخی|مالک پس از ادغام PR299 و تطبیق DEV20 و revision ۵ یک‌بار شروع کرد. دو C02 مصرف‌شده؛ برای مأموریت تازه اختیار و مرجع به‌روز مصوب جداگانه لازم است.|

**جدول هویت تاریخی نامزد آزموده‌شده G50 R10 (Windows مالک؛ سه C02 مصرف‌شده، نه مجوز راه‌اندازی تازه).**

|فیلد|مقدار مورد انتظار|
|---|---|
|Core/Runtime/Host و Python|همان مسیرهای دقیق G49 جدول تاریخی زیر، بدون تغییر.|
|Backend|همان checkout واحد `backend-public-test`، head و app/publisher دقیق R10 جدول ۲.|
|نشر و پروفایل|پوشه خصوصی `g50-r10-private-review`؛ manifest امضاشده `roster.json` با revision ۱ پیش از راه‌اندازی، کلید عمومی pinشده؛ پروفایل‌ها از دو مرجع واقعی سابق، سه C02 تازه دقیق. صرفاً آرگومان‌های رجیستری جایگزین دو آرگومان نشر ثابت قبلی شده‌اند؛ یک فرایند.|
|انتقال|کلاینت/STDIO/port 18770، مسیر کلید و health قبلی ثابت. FigCraft مستقل.|
|فعال‌سازی تاریخی|مالک یک‌بار پس از ادغام PR296 در main و تطبیق R10 راه‌اندازی کرد؛ rosterهای امضاشده ۲،۳،۴ بدون Restart اعمال شدند. هر سه C02 مصرف‌شده‌اند. برای مأموریت تازه، اختیار و مرجع به‌روز مصوب جداگانه لازم است.|

**جدول هویت نامزد آزموده‌شده G49 R9 (Windows میزبان مالک؛ C02 مصرف‌شده، نه مجوز راه‌اندازی دوباره).**

|فیلد|مقدار مورد انتظار|
|---|---|
|Core/Runtime/Host|`E:\SHAHAB-P05-LINUX-20261227\repository-role-sync\g49-core-source\mcp core\scripts`؛ هویت لانچر PR41 و Core DEV19 جدول ۲.|
|Backend|`E:\SHAHAB-P05-LINUX-20261227\repository-role-sync\backend-public-test\scripts\phase2_tunnel_host.py`؛ سورس PR290 و overlay خصوصی R9 دقیق جدول ۲.|
|Python|`D:\SHAHAB_RECOVERY_STAGE1_20261226\P04-unified-toolbox-20261226\p04-sitemap-dev18-venv\Scripts\python.exe` با -I -B، site-packages همان venv، Wheel DEV19.|
|نشر و پروفایل|`E:\SHAHAB-P05-LINUX-20261227\g49-r9-private-review`؛ دو پوشه مستقل tourism/saman، در هر کدام profile.json و publication.proposed.json با بایت دقیق مصوب؛ نام proposed به علت ثابت‌ماندن مسیر/هش تأییدشده حفظ شده است. دو آرگومان تکرارشونده --adviser-bank در یک فرمان فرزند، نه دو process.|
|انتقال|کلاینت 0.0.20 SHA-256 `92812d43cbbf030f2bee30d9ad1bef26884dcf12d2ccaefc60c40fa8122501db`؛ STDIO، Backend محلی 18770، همان control-plane و کلید از مرجع خصوصی؛ عدم تداخل با FigCraft احراز شود.|
|پروفایل آزموده‌شده تاریخی|`g49-r9-private-review/shahab-local.g49-windows-port18770.yaml.review`، هش exact بخش ۲؛ صرفاً شاهد و بازگشت مصوب. هر دو C02 مصرف‌شده؛ برای راه‌اندازی تازه، اختیار و مرجع جدید و تطبیق دقیق الزامی است.|

**جدول تاریخی مسیر موقت بازیابی P06 (Windows Sandbox؛ نه مسیر جاری).**

|فیلد|مسیر مؤثر مورد انتظار|
|---|---|
|Core/Runtime/Host| `C:\P06-restore\core-source\mcp core\scripts`، commit و هش DEV19 همان بخش ۲.|
|Backend| `C:\P06-restore\backend-source\scripts\phase2_tunnel_host.py` فقط با دو pin بالا؛ app مشترک عین R5.|
|Python| `C:\P06-restore\windows-venv\Scripts\python.exe` با -I -B، 106 بسته دقیق، Wheel DEV19 نصب؛ بدون base-site fallback.|
|پروفایل و انتشار| `C:\P06-restore\live-preparation-private\p06-review-only`؛ بانک، انتشار C02 و YAML exact مربوط به GET یا POST. فایل مؤثر فقط در APPDATA مهمان پس از انتخاب مالک.|
|انتقال|کلاینت همان 0.0.20، SHA-256 `92812d43cbbf030f2bee30d9ad1bef26884dcf12d2ccaefc60c40fa8122501db`؛ همان Tunnel ID و کلید از YAML محافظت‌شده، STDIO و 8770؛ فقط مسیر فرمان فرزند، فایل سلامت، لاگ و ارجاع file: به فایل همان کلید بازیابی‌شده به مهمان منتقل شده است. `C:\Tools\tunnel-client\tunnel-client.exe` در مهمان با هش مطابق.|

**جدول تاریخی نامزد DEV19/R5 برای چهار حالت C02 مصرف‌شده.**

|فیلد|مقدار مورد انتظار|
|---|---|
|Core/Runtime/Host|همان checkout `D:\SHAHAB_RECOVERY_STAGE1_20261226\P04-unified-toolbox-20261226\mcp-p04-sitemap-dev18-worktree\mcp core\scripts`؛ نام تاریخی پوشه معادل نسخه نیست، فقط commit/هش جدول ۲ ملاک است.|
|Backend| `E:\SHAHAB-P05-LINUX-20261227\final-backend-worktree\scripts\phase2_tunnel_host.py`؛ همان ناشر R5 با چهار pin، app مشترک.|
|Windows| `D:\SHAHAB_RECOVERY_STAGE1_20261226\P04-unified-toolbox-20261226\p04-sitemap-dev18-venv\Scripts\python.exe` با -I -B، Wheel نصب‌شده DEV19، pip check موفق. Job Object بومی.|
|Linux|Ubuntu WSL2 و `E:\SHAHAB-P05-LINUX-20261227\final-dev19-venv`؛ CPython 3.12.10 و ۱۰۳ وابستگی پایه موجود، exact Wheel DEV19؛ واحد transient `shahab-p05-final-live` کاربر غیر root، Delegate و controller subgroup، ۲GiB و swap0 مانند مرجع قبلی؛ اسکریپت مشترک GET/POST فقط فرزند فرمان واحد.|
|نشر و پروفایل| `E:\SHAHAB-P05-LINUX-20261227\final-consolidation-review`؛ get-profile.json یا post-profile.json، `<platform>-<mode>.publication.approved.json` و `shahab-local.<platform>-<mode>.yaml.review` مطابق جدول exact بالا. در هر تغییر، هش فایل و عدم فرایند متعارض احراز شود.|
|انتقال|همان Tunnel ID و کلید، STDIO و پورت 8770؛ هیچ تونل یا listener موازی؛ نسخه قبلی برای بازگشت حفظ. فرمان بخش ۴ بدون تغییر.|

**جدول تاریخی نامزد DEV17 Linux اصفهان (P05؛ فقط مرجع شاهد/بازگشت، C02 منقضی).**

|فیلد|مقدار مورد انتظار نامزد Linux|
|---|---|
|میزبان و مسیر|Ubuntu WSL2 موجود، محیط موقت `E:\SHAHAB-P05-LINUX-20261227`؛ Backend از checkout خصوصی `backend-expiry-candidate/scripts/phase2_tunnel_host.py` و Runtime از checkout ثابت DEV17 `mcp-durable-composition-worktree/mcp core/scripts`. هیچ کد فاز یک یا پورت تازه.|
|Python|نسخه CPython مستقل 3.12.10 روی E، venv استاندارد `venv-r2` با -I -B، Wheel DEV17 در خود venv؛ ۱۰۳ وابستگی دقیق در پایه خصوصی همان محیط E؛ pip check موفق؛ قفل و شناسه‌ها در [مرجع خصوصی P05](https://github.com/Brotherlouiee/shahab-phase2-recovery/tree/checkpoint/p05-acceptance/reports/P05).|
|Host و کنترل منابع|فرزند همان تونل از طریق WSL، واحد موقت و قابل جمع‌آوری systemd با نام `shahab-p05-linux-live-r1`، کاربر غیر root، Delegate و controller subgroup؛ ظرفیت واقعی میزبان ۲ GiB برای Worker و overhead، swap صفر؛ اختیار Worker یک GiB طبق C02، بدون تغییر محدودیت محصول. پس از توقف دستی، نبود فرایند Backend/واحد موقت و رزرو باز احراز شود.|
|نشر و پروفایل|`private-isfahan-linux-expiry-review/profile.json`، `publication.approved.json`، `shahab-local.yaml.r5.review` و `run-linux-host-r5.sh`؛ هش‌های بخش ۲. اجرای اسکریپت فقط به‌عنوان فرزند فرمان واحد پروفایل؛ نه راه‌اندازی مستقل.|
|انتقال|همان Tunnel ID و کلید، همان رابط Backend و پورت 8770؛ فقط مسیر فرزند از Windows به WSL تغییر می‌کند. پس از توقف دستی و احراز نبود فرایند یا شنونده متعارض، فقط نسخه دقیق مصوب جایگزین شود. در صورت عدم احراز دسترسی/forwarding موجود، BLOCKED؛ هیچ تغییر خودکار شبکه یا مسیر موازی.|

**جدول تاریخی نامزد DEV19 اصلاح Sitemap و News (۲۷ دسامبر ۲۰۲۶؛ مرجع بازگشت پس از انتخاب Linux).**

|فیلد|مقدار مورد انتظار نامزد DEV19|
|---|---|
|ریشه|همان ریشه P04 در جدول تاریخی؛ Backend: `demo-p04-sitemap-news-dev19-worktree/scripts/phase2_tunnel_host.py`؛ Runtime: `mcp-p04-sitemap-dev18-worktree/mcp core/scripts` (نام پوشه تاریخی است؛ شاخه و کامیت مؤثر DEV19 جدول ۲ ملاک‌اند).|
|Python| `p04-sitemap-dev18-venv/Scripts/python.exe` با -I -B؛ runtime-site-packages همان محیط جداگانه است؛ **نسخه نصب‌شده DEV19 احرازشده، نام پوشه سابقه ایجاد محیط است.** ۱۰۵ وابستگی دقیق بدون تغییر، pip check موفق.|
|Core|هویت DEV19 جدول ۲، بدون تغییر مؤلفه‌های دیگر.|
|نشر و پروفایل| `private-dev19-sitemap-news-review/profile.json`، `publication.approved.json` و `shahab-local.yaml.review`؛ سه هش جدول ۲، فقط پس از توقف دستی و حفظ YAML قبلی.|
|Host و انتقال|STDIO، 127.0.0.1:8770، همان LOCAL و اختیار واقعی C02؛ بدون مسیر موازی و بدون تغییر پورت، تونل یا اعتبارنامه.|

**جدول تاریخی نامزد DEV17 اتصال امضا و ادامه‌پذیری (۲۶ دسامبر ۲۰۲۶؛ فقط مرجع بازگشت).**

|فیلد|مقدار مورد انتظار نامزد جاری|
|---|---|
|ریشه|همان ریشه P04 در جدول تاریخی؛ Backend: `demo-component-backend-worktree/scripts/phase2_tunnel_host.py`؛ Runtime: `mcp-durable-composition-worktree/mcp core/scripts`.|
|Python|`p04-p16-component-venv/Scripts/python.exe` با -I -B؛ runtime-site-packages همان محیط؛ نسخه P16 PostgreSQL مطابق lock و محدوده Backend؛ pip check موفق.|
|Core|همان Wheel DEV17، Manifest و Lock جدول ۲ و مؤلفه P16 جداگانه احرازشده.|
|پروفایل و انتشار|انتخاب دقیق مالک از جدول ۲؛ فایل yaml.review همان پوشه؛ فقط پس از توقف دستی و حفظ نسخه قبلی، جایگزینی استاندارد.|
|Host و انتقال|STDIO، 127.0.0.1:8770، همان LOCAL و اختیار واقعی C02؛ بدون مسیر موازی و بدون تغییر پورت، تونل یا اعتبارنامه.|

**جدول تاریخی نامزد DEV17 POST (۲۶ دسامبر ۲۰۲۶؛ فقط مرجع بازگشت).**

|فیلد|مقدار مورد انتظار نامزد جاری|
|---|---|
|ریشه نامزد|`D:\SHAHAB_RECOVERY_STAGE1_20261226\P04-unified-toolbox-20261226`؛ Backend از `demo-post-composition-worktree/scripts/phase2_tunnel_host.py` و Runtime از `mcp-unified-worktree/mcp core/scripts`.|
|Python/وابستگی|`p04-venv/Scripts/python.exe` با `-I -B`؛ `p04-venv/Lib/site-packages` زیر ریشه؛ همان محیط احرازشده DEV17.|
|Core|Wheel/manifest/lock DEV17 در `mcp-unified-worktree/mcp core`، هویت بخش ۲.|
|قرارداد و انتشار|`private-post/tourism-branches-read-profile.json` و `private-post/shahab-tourism-dev17-post-c02-approved.json`، هش‌های بالا.|
|پروفایل بررسی‌شده|`private-post/shahab-local.dev17-post.yaml.review`؛ فقط پس از توقف دستی شهاب، تطبیق و اجازه جایگزینی در محل استاندارد.|
|Host/انتقال|STDIO، `127.0.0.1:8770`، بدون discovery-only؛ همان گزینه‌های LOCAL `--without-state-backends` و `--local-owner-20q` (نام تاریخی گزینه، فقط با انتشار واقعی C02). worker POST زیر گیت بومی P08 موجود، نه Job موازی؛ بدون پذیرش تولید.|

**جدول تاریخی نامزد پیشین DEV17 GET (۲۶ دسامبر ۲۰۲۶؛ نه مسیر جاری).**

|فیلد|مقدار مورد انتظار نامزد تاریخی GET|
|---|---|
|ریشه نامزد|`D:\SHAHAB_RECOVERY_STAGE1_20261226\P04-unified-toolbox-20261226`؛ Backend از `demo-unified-worktree/scripts/phase2_tunnel_host.py` و Runtime از `mcp-unified-worktree/mcp core/scripts`.|
|Python/وابستگی|`p04-venv/Scripts/python.exe` با `-I -B`؛ `p04-venv/Lib/site-packages` زیر ریشه؛ بدون base-site-packages.|
|Core|Wheel/manifest/lock DEV17 در `mcp-unified-worktree/mcp core`؛ هش‌های بخش ۲.|
|پروفایل بانک/انتشار|`private/tourism-bank-profile.json` و `private/shahab-tourism-dev17-c02-approved.json`، هش‌های بالا.|
|پروفایل بررسی‌شده|`private/shahab-local.dev17.yaml.review`؛ فقط پس از تطبیق و مجوز جایگزینی در محل استاندارد.|
|Host/انتقال|STDIO، `127.0.0.1:8770`، بدون discovery-only؛ همان ترکیب LOCAL و گزینه‌های موجود `--without-state-backends` و `--local-owner-20q` (نام تاریخی گزینه، اکنون فقط با انتشار واقعی C02 پذیرفته می‌شود). این محیط اثبات پذیرش تولید یا POST نیست.|

**جدول تاریخی نامزد پیشین اصلاح Redirect (۲۵ دسامبر ۲۰۲۶، نه مسیر جاری).**

|فیلد|مقدار مورد انتظار نامزد تاریخی DEV15|
|---|---|
|ریشه نامزد|`E:\SHAHAB-MCP\phase2-catalog-redirect-review-20261225`؛ Backend از `commit-demo/scripts/phase2_tunnel_host.py` و Runtime از `mcp core/scripts` زیر همین ریشه.|
|Python و وابستگی‌های نصب‌شده|`E:\SHAHAB-MCP\isolated-r3-t18-20261224\r3-venv\Scripts\python.exe` با -I -B؛ runtime-site-packages و base-test-dependencies همان venv و مسیر قبلی مصوب، بدون تغییر.|
|Core|Wheel/manifest/lock همان هش‌های T20 تاریخی، زیر `mcp core` ریشه نامزد جدید. Host pin جدید در بخش ۲.|
|adviser-profile|پروفایل گردشگری بدون تغییر زیر `E:\SHAHAB-MCP\isolated-r3-t18-20261224\mcp\tourism-mcp-g05\config\bank_profile.json` با SHA-256 قبلی.|
|adviser-private / adviser-publication / adviser-publication-sha256|`private` زیر ریشه جدید؛ نام فایل انتشار و هش مصوب جدید در بخش ۲؛ فایل فعال فقط پس از تطبیق.|
|Host/انتقال|STDIO، 127.0.0.1:8770، بدون discovery-only؛ --without-state-backends و --local-owner-20q مطابق نامزد LOCAL قبلی. Tunnel ID، مرجع اعتباری و درگاه سلامت پویا بدون تغییر.|

**جدول تاریخی نامزد آزمایشی ۱۸۰ ثانیه‌ای پیش از اصلاح Redirect (نه مسیر جاری):**

|فیلد|مقدار مورد انتظار نامزد تاریخی ۱۸۰ ثانیه‌ای|
|---|---|
|ریشه نامزد آزموده‌شده|E:\SHAHAB-MCP\isolated-r3-t18-20261224؛ همه مسیرهای نسبی این جدول زیر همین ریشه هستند و پیش از اجرا دوباره تطبیق داده شوند.|
|نوع انتقال MCP|STDIO، کلاینت تونل فرایند فرزند Backend را با فرمان اصلی پروفایل اجرا می‌کند.|
|Python|r3-venv/Scripts/python.exe، با -I -B؛ نه Python پایه.|
|entrypoint|demo-stability-180-full/scripts/phase2_tunnel_host.py|
|runtime-scripts|mcp/mcp core/scripts|
|runtime-site-packages|r3-venv/Lib/site-packages|
|runtime-base-site-packages|base-test-dependencies؛ همان مجموعه آزموده‌شده، بدون جایگزینی حدسی.|
|Wheel / manifest / Lock|به‌ترتیب mcp/mcp core/dist/shahab_mcp_core-0.2.7.dev15-py3-none-any.whl، mcp/mcp core/reports/POST-READ-UNIFIED/wheel-0.2.7.dev15-manifest.json، mcp/mcp core/requirements-0.2.7.dev15.lock؛ هش‌ها در بخش ۲.|
|adviser-profile|mcp/tourism-mcp-g05/config/bank_profile.json|
|adviser-private|t20-owner-private در ریشه نامزد؛ مسیر فایل خصوصی انتشار در همین پوشه؛ بدون افشای محتوا یا اعتبارنامه.|
|adviser-publication و adviser-publication-sha256|دو آرگومان واقعی ناشر (`--adviser-publication` و `--adviser-publication-sha256`)؛ فایل مصوب ۱۸۰ ثانیه‌ای بخش ۲ و digest مستقل `8bbd261992c8eeb75cb65c3d7f895ece62eeab4fd303eaa80da709ff3050a694`. نبود هر دو، رفتار پیشین بدون scope؛ نبود یکی یا مغایرت هش/هویت/اختیار، رد انتشار. استفاده از فایل T20 به‌عنوان نامزد جاری مجاز نیست.|
|حالت Backend|--without-state-backends و --local-owner-20q مطابق نامزد LOCAL؛ بدون state backend، هویت آزمایشی محدود و نه هویت تولیدی.|
|Host و پورت Backend|127.0.0.1:8770 طبق پروفایل موجود، بدون فرایند دوم.|
|حالت discovery|--discovery-only در فرمان نامزد نباید وجود داشته باشد.|
|درگاه سلامت Tunnel|127.0.0.1:0، همان سازوکار فعلی؛ پورت واقعی اعلان‌شده، نه پورت تاریخی.|

**جدول تاریخی مسیرهای نسخه قبلی (فقط شواهد مبنا و بازگشت؛ نه راه‌اندازی جدید):**

|فیلد|مقدار مورد انتظار نامزد پیشین (تاریخی)|
|---|---|
|نوع انتقال MCP|STDIO، کلاینت تونل فرایند فرزند Backend را با فرمان اصلی پروفایل اجرا می‌کند.|
|Python|E:\shahab-mcp\live-pr26-public-content-fix\.venv\Scripts\python.exe، با -I -B؛ نه Python پایه به‌عنوان مفسر اصلی|
|entrypoint|مسیر worktree موجود زیر %USERPROFILE%\.codex\worktrees\shahab-session-auto\shahab-demo\scripts\phase2_tunnel_host.py|
|runtime-scripts|E:\SHAHAB-MCP\live-pr27-mixed-c2bfd2e\mcp core\scripts|
|runtime-site-packages|E:\shahab-mcp\live-pr26-public-content-fix\.venv\Lib\site-packages|
|runtime-base-site-packages|%LOCALAPPDATA%\Programs\Python\Python312\Lib\site-packages، فقط مطابق نامزد مشاهده‌شده؛ حذف یا تغییر آن بدون بازبینی ناسازگاری مجاز نیست.|
|adviser-profile|E:\SHAHAB-MCP\live-pr27-mixed-c2bfd2e\tourism-mcp-g05\config\bank_profile.json|
|adviser-private|پوشه موجود outputs/adviser-private در worktree Backend؛ بدون انتقال محتوا یا افشای مسیر شخصی در شواهد عمومی|
|حالت Backend|--without-state-backends و --local-owner-20q مطابق نامزد LOCAL؛ بدون state backend، هویت آزمایشی محدود و نه هویت تولیدی|
|Host و پورت Backend|127.0.0.1:8770 طبق پروفایل مشاهده‌شده؛ از اجرای هم‌زمان Backend دوم در همان پورت خودداری شود.|
|حالت discovery|--discovery-only در فرمان نامزد نباید وجود داشته باشد. نام unified_local_runtime.py فقط در مسیر Runtime وابسته است، نه entrypoint مستقیم جایگزین Backend.|
|درگاه سلامت Tunnel|127.0.0.1:0 در پروفایل مشاهده‌شده؛ درگاه واقعی تخصیص‌یافته هنگام اجرا از وضعیت کلاینت خوانده شود. 8080 یا 18084 را از تاریخچه تحمیل نکنید.|

۴. مسیر فایل‌ها و وابستگی‌ها، حالت LOCAL، نسخه و هش‌ها، عدم وجود پورت Backend اشغال‌شده توسط فرایند نامعلوم و نبود override ناخواسته را بررسی کنید. در نسخه کلاینت v0.0.20 اولویت تنظیمات CLI، محیط، سپس فایل است؛ بنابراین صرف وجود فایل درست، اجرای همان تنظیم را تضمین نمی‌کند. اگر پروفایل یا پورت یا نسخه نامنطبق است یا تونل فعالی با مسیر نامعلوم وجود دارد، شروع نکنید. فقط مالک پس از تشخیص دقیق تصمیم توقف/اصلاح می‌گیرد. هیچ دستور توقف جمعی Python یا tunnel-client مجاز نیست؛ FigCraft و سرویس‌های دیگر دست‌نخورده بمانند.

۵. در این نامزد، اجرای Backend باید از همان مسیر STDIO تعریف‌شده در پروفایل تونل انجام شود؛ مالک نباید برای «کمک به آمادگی» همان Backend را جداگانه روی پورت نامزد جاری بالا بیاورد. اسکریپت‌های phase2_host.py و phase2_probe.py در سوابق پایین اهداف متفاوت دارند؛ جایگزین راه‌اندازی این مسیر نیستند. فایل اسکریپت دیگری نیز صرفاً برای آزمون ساخته نمی‌شود.


**پیش‌نیاز محدود RAR در Windows (پذیرش تاریخی DEV27/R20، برای راه‌اندازی تازه آزمون RAR در نسخه واحد جاری):** موتور موجود `C:\Program Files\WinRAR\UnRAR.exe` نسخه `5.31.0`، امضای Authenticode معتبر win.rar GmbH و SHA256 `0056a0660d6befb56f0179ff843efcce923f6f8e4c9836db1142aad55a8f8ce4`. پیش از اجرای تنها فرمان راه‌اندازی، مالک در همان PowerShell صرفاً PATH همان process را با افزودن این مسیر موجود و احرازشده تکمیل کند؛ هیچ نصب، تغییر PATH دائمی، تغییر YAML، کلید، پورت یا FigCraft انجام نشود. این وابستگی تاریخی برای همین آزمون خواندنی کنترل‌شده است، نه توصیهٔ تولید. فرمان مقدماتی مشروط:

```powershell
$env:PATH = $env:PATH + ';C:\Program Files\WinRAR'
```

پیش از شروع یک نشست RAR در محیط تازه، علاوه بر تطبیق هش/امضا، همان پنجره PowerShell باید وجود و انتخاب دقیق executable از PATH را احراز کند:

```powershell
(Get-Command UnRAR.exe -CommandType Application -ErrorAction Stop).Source
```

مسیر مورد انتظار همان `C:\Program Files\WinRAR\UnRAR.exe` است؛ مشاهده مسیر دیگر یا عدم دسترسی به decoder، مانع آزمون RAR فشرده است، نه مجوز افزودن fallback یا تغییر کلید/سیاست. در محیط R19، PATH هر سه فرایند تونل و Backend تأیید و RAR واقعی موفق شد؛ در DEV27/R20 نیز پذیرش زنده تکرار و موفق شد؛ برای همین محیط Restart تکراری لازم نیست. در راه‌اندازی تازه نیز پس از احراز، فقط فرمان واحد بخش ۴ اجرا شود. سایر مأموریت‌ها بدون این پیش‌نیاز جدید ادامه می‌یابند؛ هرگونه تغییر اعتماد یا نسخه موتور نیازمند بررسی و تصویب مستقل است.

### ۴. تنها فرمان راه‌اندازی نسخه واحد جاری

> **فقط پس از تأیید مالک و احراز پیش‌نیازهای مربوط به وضعیت اجرا.** این فرمان در M02-T08 یا M02-T09 اجرا یا اعتبارسنجی زنده نشده؛ فرمان استاندارد پیشنهادی برای نامزد موجود است، نه تأیید کارکرد زنده.

```powershell
& 'C:\Tools\tunnel-client\tunnel-client.exe' run --profile-file (Join-Path $env:APPDATA 'tunnel-client\shahab-local.yaml')
```

فرمان در یک پنجره PowerShell توسط مالک اجرا می‌شود؛ پنجره و فرایند تونل باید تا پایان استفاده باز بمانند. آن را در هر درخواست یا هر گفتگوی جدید تکرار نکنید. از فرمان run با پروفایل دیگر، گزینه --health.listen-addr تاریخی، کلید literal، یا راه‌اندازی جداگانه Backend استفاده نکنید. اگر تونل از قبل در مسیر درست فعال است، مالک هم نباید فرایند دوم ایجاد کند. اگر رایانه خاموش یا خود فرایند تونل متوقف شود، اتصال حاضر از بین می‌رود؛ در صورت نیاز فقط مالک مسیر مصوب را دوباره راه‌اندازی می‌کند. قطع موقت ارتباط، شکست handshake یا انقضای فنی نشست در حالی که مسیر مصوب همچنان فعال است، معادل توقف فرایند تونل نیست و تابع قاعده بازیابی مجاز بخش ۶ است. آماده بودن یک اتصال در FigCraft یا در نشست قبلی، آمادگی اتصال بانک در نشست جاری را ثابت نمی‌کند.

### ۵. فرمان‌ها و مسیرهای بازنشسته

|مرجع تاریخی|هدف اولیه و علت بازنشستگی از مسیر جاری|
|---|---|
|`demo-stability-180-full` و Publication/hashes قبلی ۲۴ دسامبر|قبل از اصلاح redirect لینک کوتاه؛ فقط مرجع بازگشت با تصمیم مالک، نه فرمان راه‌اندازی جاری.|
|shahab-abri-discovery.yaml، shahab-abri-transport و shahab-abri-live-stdio / نسخه‌های v2 آن؛ Start-ABRI-Live.ps1 در checkout قدیمی live-pr27-abri-8995bad|آزمون کشف، انتقال، یا خواندن محدود قبلی؛ جایگزین Backend و SessionV2 جاری نیستند.|
|shahab-abri-launcher-6b23.yaml، shahab-abri-mixed-io4i6cjj.yaml|آزمون‌های پیشین اتصال/کشف؛ مورد دوم در ممیزی M01 با --discovery-only واقعاً اجرا شده بود، نه خواندن کامل.|
|shahab-abri-mixed-01cb7ffe.yaml و فرمان‌های آماده‌سازی manifest ثابت 20Q|آزمون تاریخی نشست/اقدام محدود؛ اعتبار زمانی و مصرف یک‌بار در آن‌ها به معنی چرخه خودکار محصول نیست.|
|تنظیم قدیمی alias به نام shahab-local در config.toml با PR24 --discovery-only؛ wrapper قدیمی phase2-host.cmd|نام مشابه، هدف متفاوت؛ فایل واقعی/proc و نسخه باید مقایسه شوند.|
|فرمان‌های داخل گزارش تاریخی PR269 و Runbookهای پیشین مربوط به راه‌اندازی ۲۰ تا ۲۳ دسامبر|شاهد تاریخی عیب‌یابی هستند. کپی عین فرمان از گفتگو، history، گزارش یا راهنما برای اجرای جدید مجاز نیست.|
|phase2_host.py start و phase2_probe.py|به‌ترتیب سلامت Backend مستقل و کشف غیربانکی در دامنه تاریخی مشخص؛ نه جایگزین این فرمان واحد. برای مأموریت مجاز مستقل، حدود همان ابزار رعایت شود.|

Runbookهای تاریخی با نام‌های SHAHAB_TUNNEL_LAUNCHER_RUNBOOK_FA.md و SHAHAB_TUNNEL_LAUNCHER_POWERSHELL_RUNBOOK.md و گزارش docs/pr269-agent-connection-investigation-fa.md در PR269، اسناد تاریخی محفوظ‌اند؛ فرمان‌های راه‌اندازی مندرج در آن‌ها غیرجاری‌اند. این سند هیچ نسخه موازی دیگری از فرمان استاندارد ایجاد نمی‌کند. هیچ فایل تاریخی در این بازنگری حذف یا تغییر داده نمی‌شود؛ «بازنشسته» یعنی از فهرست انتخاب مسیر جاری خارج است، نه اینکه شواهد یا قابلیت آزمون تاریخی پاک شوند. این مکانیزم حاکمیتی بر مالک/ایجنت است، نه تضمین فنی جلوگیری از هر اجرای دستی اشتباه.

### ۶. احراز آمادگی پس از راه‌اندازی دستی و بازیابی مجاز

پس از راه‌اندازی، ایجنت باید از ابزار اتصال ازپیش‌تعریف‌شده در همان نشست استفاده کند. وجود تگ، افزونه یا اتصال در یک گفتگوی دیگر کافی نیست. اگر ابزار در فهرست قابل‌فراخوانی ایجنت نیست، ابتدا امکان بازیابی مجاز اتصال موجود طبق قواعد زیر سنجیده شود؛ اگر دسترسی پس از آن احراز نشد، وضعیت BLOCKED است. مسیر جایگزین محلی/آفلاین یا ایجاد تونل/اتصال جایگزین توسط ایجنت ممنوع است. کنترل‌های میزبان در جدول زیر از وضعیت موجود یا ابزار مدیریت/سلامت مجاز خوانده می‌شوند؛ در صورت عدم دسترسی ایجنت، مالک می‌تواند شاهد لازم را ارائه کند. لازم نیست مالک ابزارهای بانکی را برای ایجنت فراخوانی کند.

|گیت|شاهد مورد انتظار|تعبیر و رفتار در صورت عدم احراز|
|---|---|---|
|۱. تنظیم و process مؤثر|در شرایط کنترل کامل بخش ۳: پروفایل دقیق و نسخه پذیرفته‌شده، process/client فعال، فرمان فرزند به Backend فاز ۲، listener مورد انتظار، بدون فرایند متعارض. در استفاده عادی: اتکا به شواهد معتبر قبلی و نشانه‌های آمادگی موجود.|هش فایل یا PID به‌تنهایی کافی نیست. عدم تطابق واقعی، کنترل کامل را فعال می‌کند؛ ایجنت تنظیمات یا فرایند تونل را تغییر نمی‌دهد.|
|۲. سلامت انتقال|مسیرهای /healthz و /readyz کلاینت، روی پورت واقعی اعلان‌شده، پاسخ ۲۰۰؛ گزارش اتصال/control plane موجود|سلامت انتقال، موفقیت MCP نیست. اگر TCP/443 یا polling مشکل دارد، همان لایه گزارش شود.|
|۳. سلامت Backend|با prefix پیش‌فرض /api/v1، مسیر /api/v1/health/live و /api/v1/health/ready از backend/app/api/v1/health.py روی پورت Backend. ready با توکن readiness موجود طبق قرارداد محافظت می‌شود؛ اگر دسترسی مجاز به توکن یا endpoint نیست UNKNOWN|پاسخ ۴۰۴ مسیر اشتباه تشخیص خرابی برنامه نیست. readiness عمومی به معنی آماده بودن اختیار خواندن Adviser نیست. هیچ token تازه یا bypass ایجاد نشود.|
|۴. پروتکل MCP در اتصال واقعی ایجنت|شاهد initialize موفق، generation/initialize_epoch مربوط به همان process، tools/list موفق و شمای ابزارهای رابط؛ در صورت دسترس /health/mcp کلاینت|initialize_epoch=0 یا ابزار ناموجود یعنی handshake احراز نشده؛ بر اساس healthz موفق اعلام نکنید. تعداد ابزار رابط و شمار شمای استاندارد بانک دو مفهوم جدا هستند.|
|۵. وضعیت Backend از دید ایجنت|فراخوانی موجود list_routes در همان اتصال و پاسخ mode=BACKEND_V2؛ فهرست‌های get_sessions، active_get_sessions و post_actions در حالت بیکار ممکن است خالی باشند؛ active_get فقط نمای سازگار قدیمی برای یک نشست است.|DISCOVERY_ONLY یا اتصال اشتباه = عدم تطابق؛ timeout یا نبود موقت ابزار: بازیابی مجاز اتصال موجود، در صورت امکان، وگرنه BLOCKED. خالی بودن inventory بدون درخواست Backend، به تنهایی نقص نیست.|
|۶. اثبات مسیر کامل با درخواست واقعی (فقط با مجوز آزمون)|پرسش طبیعی در محدوده انتشار مصوب انتخاب‌شده وارد مسیر Backend مورد نظر می‌شود؛ مسیر پذیرش/اختیار معتبر نامزد، SessionV2 تازه، کنترل Host، انتخاب مستقل ابزار و آرگومان توسط ایجنت، منبع واقعی، پاسخ قابل داوری، رسید تسویه نشست و نبود رزرو باز احراز شود.|این گیت شامل درخواست واقعی بانک است و با گیت سلامت جایگزین نمی‌شود. نتیجه ناموفق/ناقص را جدا ثبت کنید. اگر مصرف‌کننده ورودی طبیعی، اختیار یا قرارداد معتبر غایب است، BLOCKED؛ از Launcher مستقیم، manifest دستی، fixture، replay یا مسیر دیگر جبران نشود.|

**نتیجه واقعی گیت ۶ DEV24/R15/G53:** سامان مسیر ناموفق DEV23 از منبع اول تا هر ۱۲ منبع فهرست خدمات را HTTP200/TLS دریافت کرد، ۷ خدمت و تماس استخراج شد؛ ۳۳ درخواست (۱۸+۱۵ در دو نسل طبیعی)، ۱۳ فراخوانی (۸+۵)، دو receipt completed/settled با یک C02 و correlation. در گذار طبیعی نسل هنگام جزئیات اعتبار اسنادی، نتیجه not_found محلی بود؛ ایجنت دسته و فهرست را در نسل تازه کشف و جزئیات و تماس را تکمیل کرد، بدون replay خودکار. گردشگری GET پنج درخواست (یک 302 مجاز) و چهار فراخوانی و POST اصفهان سه درخواست و یک فراخوانی؛ چهار مرکز، سه شعبه و یک باجه. جمع ۴۱ شبکه (۴۰ HTTP200/TLS و یک 302 مجاز)، ۱۸/۱۸ هش و طول پاسخ برابر trace و Git خصوصی، ۱۳۱/۱۳۱ گزاره/فیلد و دو جدول با درخواست‌های مستقل واقعی، چهار receipt کامل و تسویه، ۶٬۹۸۴٬۲۰۴ بایت. مأموریت سامان به‌طور طبیعی بیش از ۳۰۰ ثانیه طول کشید؛ timeout طبیعی منبع این بار رخ نداد و نوع دقیق خطای خارجی قدیمی ثبت نشده بود. نقص نرم‌افزاری در رگرسیون DEV23 بازتولید شد و روی DEV24 اصلاح تأیید؛ آزمون کنترل‌شده جایگزین پذیرش زنده نیست. فقط DEV24/R15 فعال و revision ۱۶، بدون Restart. [شاهد نهایی](https://github.com/Brotherlouiee/shahab-phase2-recovery/blob/005ab4ce47a6dea94a7bd1eca965bdb100ff8dc4/reports/G47-G53/G53_DEV24_R15_LIVE_WITNESS.json)؛ هیچ داده ذخیره‌شده برای شاهد تازه، مکث مصنوعی، بازپخش مبهم یا نسخه موازی. باقی قیود ساختاری و امنیتی P08 و بودجه واقعی C02 حفظ شده‌اند. G54 آغاز نشده و ادعای تولید نیست.

**نتیجه تاریخی واقعی گیت ۶ DEV23/R14/G53:** سامان ۷ فراخوانی، ۱۶ درخواست تازه، گردشگری GET چهار فراخوانی/چهار درخواست؛ سپس گردشگری POST اصفهان یک فراخوانی/سه درخواست و چهار مرکز: ۳ شعبه و ۱ باجه. هر سه نشست completed/settled/evidence_complete، ۳٬۷۰۸٬۹۹۷ بایت، ۱۳/۱۳ هش و طول پاسخ‌های دریافت‌شده برابر trace و Git خصوصی؛ ۱۰۴/۱۰۴ گزاره/فیلد انتخابی با درخواست مستقل در منابع رسمی. تلاش اولیه سامان ۱ درخواست/صفر بایت، settled ولی incomplete، علت دقیق رد عمومی احراز نشد و در ۲۳ درخواست پذیرش شمرده نشد. در نشست طبیعی تازه search و list_pages نتیجه‌ای نداشتند؛ ایجنت ابزار مناسب دیگری انتخاب کرد. یک فراخوانی طبیعی سامان حدود ۸۸ ثانیه و ۷ فراخوانی نشست، هیچ عبور طبیعی از ۱۸۰/۳۰۰ ثانیه در این آزمون ثبت نشد. هیچ انتظار مصنوعی، پاسخ ذخیره‌شده برای داده واقعی، replay مبهم یا نسخه موازی. باقی قیود ساختاری و امنیتی P08 و بودجه واقعی C02 حفظ شده‌اند. [شاهد نهایی](https://github.com/Brotherlouiee/shahab-phase2-recovery/blob/c532e4549156e5b4a40512da1d89615a2171f992/reports/G47-G53/G53_DEV23_R14_LIVE_WITNESS.json)؛ G54 شروع نشده و ادعای تولید نیست.

در گیت ۶ تاریخی DEV21/R13/G52، درخواست طبیعی چندمنبعی واقعی سامان با سیاست ۲۴۰ ثانیه و همان بودجه مصوب اجرا شود. هنگام کفایت‌نداشتن طبیعی مهلت فنی برای فراخوانی انتخابی بعدی یا پایان واقعی نسل، در صورت اختیار معتبر، تسویه و تعویض در همان request و حسابداری تجمعی بدون تکرار خودکار؛ دریافت تازه بعد از transition، دو رسید نسل و تکمیل و داوری مستقل احراز یا نقص صریح ثبت شود. هیچ انتظار مصنوعی، دستکاری ساعت، محدودیت آزمایشی، پاسخ ذخیره‌شده یا replay. گردشگری مستقل در همان نصب واحد احراز شود. در آن مرحله G53 آغاز نشده بود. نتیجه آزمون واقعی ۲۹ دسامبر: [شاهد R13](https://github.com/Brotherlouiee/shahab-phase2-recovery/blob/8936d69c15f6af64227564eeccec9c83ccf876fd/reports/G47-G53/G52_DEV21_R13_LIVE_WITNESS.json)؛ سامان ۱۹+۲ درخواست در دو نسل با یک correlation و همان ارزیابی و نشر C02، بدون بازپخش؛ ۱۰/۱۰ هش و دو رسید completed/settled. گردشگری ۴ درخواست و ۳/۳ هش با یک رسید سالم؛ timeout حمل ابزار کالای بادوام نه به عنوان موفقیت شمرده شد و نه بازپخش گردید. مجموع ۲۵ شبکه تازه (۲۴ HTTP200 و یک 302 مجاز)، ۱۳/۱۳ هش و طول پاسخ، ۶۰/۶۰ گزاره داوری مستقل؛ آزمون مستقیم داوری جدا از شمارش ایجنت. پایان فنی G52 در Windows احراز شد، نه G53 یا تولید.

در گیت ۶ تاریخی DEV21/G52، پس از شروع یک‌باره مالک، درخواست طبیعی چندمنبعی واقعی سامان با سیاست ۲۴۰ ثانیه‌ای قابل تجدید اجرا شود؛ هیچ مکث مصنوعی، دستکاری ساعت، تکرار مبهم، محدودیت آزمایشی یا پاسخ ذخیره‌شده برای ایجاد شاهد. تداوم همان درخواست هنگام پایان واقعی فنی با اختیار معتبر، نسل تازه و accounting تجمعی، دو رسید نسل و تکمیل بدون رزرو باز، اعداد exact trace و داوری مستقل احراز یا نقص صریح ثبت شود. در صورت اتمام طبیعی نسل، ایجنت شناسه‌های همان نسل را در صورت نیاز با کشف تازه جایگزین کند؛ Core و Backend/Launcher واحد. گردشگری با نشر تازه در همان نسخه واحد به‌طور مستقل احراز شود. G53 آغاز نمی‌شود.

در گیت ۶ تاریخی DEV20/G52، پس از شروع یک‌باره مالک، ایجنت پرسش طبیعی چندمنبعی مستقل در هر بانک را با ابزار و آرگومان و تعداد انتخابی براساس داده واقعی، بدون محدودیت آزمایشی یا پاسخ ذخیره‌شده دنبال کند؛ کنترل استمرار همان درخواست، تسویه معتبر، ثبت هش و داوری مستقل رسمی. در صورت پایان طبیعی نسل و باقی بودن اختیار، فقط انتخاب بعدی ایجنت با همان حسابداری ادامه یابد؛ هیچ انقضای مصنوعی/بازپخش یا الزام تعداد فراخوانی برای پذیرش واقعی ایجاد نشود. رفتار تعویض نسل در رگرسیون کنترل‌شده احراز شده و فقط در صورت مشاهده زنده، شاهد زنده همان رفتار ادعا شود. G53 آغاز نمی‌شود.

در گیت ۶ تاریخی R11 (پذیرفته‌شده؛ نه مجوز اجرای مجدد)، پس از شروع یک‌باره مالک، چند سؤال طبیعی مستقل سامان با انتخاب آزاد ابزار و آرگومان و داده تازه رسمی اجرا شوند؛ پس از هر نشست بسته و تسویه‌شده، سامان و digest انتشار همچنان در list_routes باقی بماند، C02/budget/session و receipt جدید در همان فرایند ثبت شود. در پایان snapshot امضاشده revision ۷ فقط سامان را لغو کند و درخواست تازه رد شود؛ هیچ درخواست مبهمی بازپخش نشود، هیچ C02 تاریخی یا مجوز دستی برای هر سؤال ساخته نشود. تطبیق مستقل معنایی و هش‌های واقعی الزامی است؛ انقضا علاوه بر رگرسیون کنترل‌شده، در آزمون زنده جداگانه revision ۸ نیز احراز شد؛ هیچ اجرای مجدد با نشر منقضی مجاز نیست.

در گیت ۶ تاریخی G51 (پذیرفته‌شده، نه مجوز اجرای دوباره)، پس از شروع یک‌باره مالک، ایجنت بانک و ابزار و آرگومان را مستقل از schemaهای واقعی انتخاب کند. پرسش طبیعی درباره خدمات سرمایه در گردش یک کسب‌وکار کوچک، شرایط/مدارک و نشانی و تماس ادارات رسمی سامان و پرسش طبیعی تسهیلات کالای بادوام گردشگری در دو نشست مستقل؛ بدون تحمیل ترتیب یا تعداد ابزار و فقط داده تازه رسمی، ثبت trace/رسید/تطبیق مستقل معنایی. دو نقص G50 (برچسب نشانی/جست‌وجوی فارسی دسته) مستقلاً در خروجی‌های واقعی ارزیابی شوند. C02 G50 مصرف‌شده و بازپخش نمی‌شود.

در گیت ۶ تاریخی G50 R10 (پذیرفته‌شده، نه مجوز اجرای دوباره)، پس از شروع یک‌باره مالک، ابتدا `list_routes` فقط گردشگری را نشان دهد؛ مالک یا عامل در حدود همین تأیید دقیق snapshot ۲ را اتمی منتشر کند، ایجنت با پروفایل اولیه واقعی سامان یک پرسش طبیعی تماس را پاسخ داده و نشست را تسویه کند. snapshot ۳ فقط نسخه سامان را به نسخه اصلاح‌شده تغییر دهد، پرسش طبیعی سرمایه در گردش با ابزارهای مستقل و داده تازه پاسخ داده و نشست تسویه شود. snapshot ۴ سامان را حذف کند؛ انتخاب تازه سامان رد، گردشگری بدون تغییر binding با سؤال طبیعی تسهیلات ضروری و منابع تازه و تسویه مستقل آزموده شود. در تمام تغییرات هویت process و listener همان آغاز، YAML و Core ثابت؛ نتیجه معنایی با درخواست‌های خواندنی مستقل رسمی بررسی شود. هیچ آزمون زنده پیش از مالک و تطبیق مرجع انجام نمی‌شود.

برای آزمون تاریخی G49 فقط با اختیار جدید مستقل از C02 مصرف‌شده G49 R9 و پس از تطبیق گیت‌های ۱ تا ۵، list_routes باید دو بانک مجاز را معرفی کند. در یک مأموریت طبیعی مقایسه خدمات تأمین سرمایه در گردش، ایجنت نشست معتبر هر بانک را مستقل انتخاب و هم‌زمان باز نگه دارد؛ ابزار و تعداد فراخوانی بر اساس نیاز سؤال، فراخوانی‌های مستقل با هویت بانک و session_id در عملیات call_parallel واحد، درخواست واقعی تازه به سایت هر بانک، نه بازپخش داده ذخیره‌شده، شواهد هم‌پوشانی طبیعی و نتیجه/خطای جدا، close_get با هر دو شناسه و رسیدهای تسویه مستقل احراز شوند؛ بدون تغییر پروفایل یا Restart بین بانک‌ها. اگر هم‌زمانی واقعی احراز نشد AC04 باز می‌ماند. آزمون زنده GET/POST P05/P06 سابق تاریخی است، نه مجوز اجرای دوباره. در نامزد تاریخی DEV19/R5 هر حالت واقعی GET/POST فقط پس از انتخاب دقیق پروفایل و گیت‌های ۱ تا ۵ اجرا می‌شد. در GET، سؤال طبیعی بخش‌ها و اخبار به‌روز گردشگری؛ در POST، سؤال طبیعی مراکز اصفهان ۴/۱۰۶؛ ایجنت ابزار/آرگومان/تعداد فراخوانی مناسب را مستقل انتخاب می‌کند. منبع واقعی، معنای فارسی، receipt و پاک‌سازی native بررسی می‌شود؛ شواهد تاریخی جایگزین پذیرش آن نمی‌شوند.

ترتیب احراز اولیه از انتقال به پروتکل و سپس مسیر کامل است. گیت ۱ تا ۵ آمادگی اولیه را می‌سنجند؛ فقط گیت ۶ با شاهد واقعی عملکرد زنجیره را در همان درخواست و محدوده ثابت می‌کند. در شاهد تاریخی DEV17 Linux R5 که اکنون مصرف‌شده/منقضی است، پس از انتخاب دقیق مالک و احراز توقف/راه‌اندازی، یک سؤال طبیعی فهرست شعب عمومی بانک گردشگری در شهر اصفهان طبق انتشار خواندنی POST جدول ۲ وارد Backend می‌شود؛ رد R4 پیش از شبکه شاهد تاریخی است، نه مجوز بازپخش خودکار؛ انتخاب مستقل ابزار، مسیر سه درخواست واقعی، C02، اجرای worker در cgroup v2 واقعی، پاسخ و شاهد مستقل، تسویه کامل و پاک‌سازی منابع احراز می‌شوند. آزمون هدفمند DEV19 تاریخی شاهد مستقل خود را دارد؛ فقط رفتارهای متأثر از ترکیب جدید طبق مأموریت تثبیت نهایی دوباره احراز می‌شوند. مسیرهای امضا و ادامه‌پذیری DEV17 شاهد تاریخی خود را حفظ می‌کنند و با این انتشار تک‌مسیره آزموده نمی‌شوند. در ادامه‌پذیری، منبع قبلی منشأ تاریخی است و شمار درخواست تازه نیست. در نامزد پیشین DEV17 GET، شاهد کامل Redirect، ادامه نشست و تطبیق مستقل قبلاً ثبت شده است و تکرار بی‌دلیل آن مجاز نیست. عدم احراز هر گیت نتیجه OPEN/BLOCKED باقی می‌ماند. در استفاده روزمره، ایجنت فقط با اتصال آماده وارد درخواست می‌شود و نشانه‌های سبک آمادگی لازم (دسترسی به ابزار و پاسخ/حالت معتبر قرارداد در صورت نیاز) را می‌سنجد؛ اجرای همه گیت‌ها یا یک درخواست بانکی آزمایشی پیش از هر مأموریت لازم نیست. در خطا، بررسی و بازیابی به همان لایه مرتبط محدود می‌شود؛ تنها در شرایط بخش ۳ ممیزی کامل دوباره انجام می‌شود. هیچ ابزار یا ترتیب فراخوانی بانکی به ایجنت دیکته نشود. آزمون ۲۰ سؤال، پس از پذیرش و مجوز جدا، باید ۲۰ درخواست طبیعی و پاسخ واقعی باشد و برای هر سؤال انتخاب ابزار، آرگومان، نتیجه، منبع/تازگی، رسید، و داوری معنایی مستقل ثبت شود. پذیرش نامزد GET پیشین از سناریوی گردشگری فراتر نمی‌رود؛ پذیرش Windows شش مسیر DEV17 در P04 خاتمه یافته؛ DEV19 مسیر نامزد جداگانه است و Linux P05 باز است؛ موفقیت هر سناریو فقط همان محدوده را اثبات می‌کند. توسعه، پیکربندی و آزمون پروفایل سایر بانک‌ها یا قابلیت POST در مأموریت‌های مستقل و دارای مجوز قابل انجام است، مشروط به اختیار و قرارداد معتبر همان بانک و معیار پذیرش مخصوص آن؛ موفقیت گردشگری شرط دائمی یا ممنوعیت کلی شروع توسعه بانک دیگر نیست. برای هر بانک و قابلیت، شواهد همان دامنه جداگانه ثبت می‌شوند.

#### تفکیک Restart از بازیابی خودکار مجاز

- **فرایند تونل:** راه‌اندازی، توقف و Restart فرایند tunnel-client و تغییر target/config/پورت/اعتبارنامه/فرایندهای میزبان فقط با مالک است. ایجنت نباید برای بازیابی ارتباط فرمان run را دوباره اجرا کند یا فرایند دوم ایجاد کند.
- **ارتباط و پروتکل:** استفاده از قابلیت موجود reconnect، بازیابی اتصال همان مسیر، initialize و کشف مجدد ابزارها در همان اتصال، مطابق قرارداد و مجوز حاضر، مجاز است. این بازیابی به معنی Restart فرایند تونل نیست. هیچ قابلیت اثبات‌نشده‌ای مفروض گرفته نمی‌شود و هیچ سرویس یا مکانیزم جدیدی پیشنهاد نمی‌شود.
- **نشست خواندن:** تجدید یا آماده‌سازی خودکار نشست تازه توسط Backend/آماده‌ساز موجود طبق سیاست جاری و در حدود مجوز، TTL، بودجه تجمعی و سقف تمدید مجاز است. طبق قرارداد SessionV2، تمدید فقط در شرایط مجاز پیش از ارسال بعدی و پس از تسویه نسل پیشین و اعتبارسنجی دوباره اختیار انجام می‌شود؛ نه با تغییر مانیفست، ساخت مجوز دستی یا افزایش سقف. در نامزد R11، برای یک سؤال مستقل جدید در همان انتشار reusable معتبر، Backend C02 مستقل و بودجه تازه را خودکار ارزیابی می‌کند؛ پایان نشست قبلی به معنی لغو انتشار بانک نیست. هرگز budget مصرف‌شده یا اختیار مبهم بازنشانی/بازپخش نشود. اگر اختیار لغو شده، منقضی یا نامعتبر است، یا وضعیت نشست قبلی/ارسال درخواست معلوم نیست، بازیابی اجازه بازپخش درخواست مبهم یا تکرار خودکار عملیات با نتیجه نامعلوم را نمی‌دهد؛ توقف و گزارش مطابق کنترل موجود الزامی است.
- **حد تلاش:** فقط از تعداد تلاش و timeout موجود و مجاز استفاده شود؛ بازیابی بی‌پایان یا دور زدن کنترل‌ها ممنوع است. اگر امکانات موجود بازیابی نمی‌کنند، یا فرایند تونل متوقف شده، یا تغییر تنظیم/اختیار لازم است، BLOCKED مربوط به همان لایه ثبت و تصمیم مالک اخذ شود. این قواعد مجوز اجرای آزمون، تغییر محیط یا توسعه قابلیت تازه نیستند.

شواهد موجود پیشین: در ۲۲ دسامبر رسیدهای حسابداری ۲۰ نشست GET گردشگری و مجموع ۲۴ فراخوانی/درخواست، و یک شاهد tourism_services زنده HTTP 200 با TLS تأییدشده ثبت شده‌اند. مسیرهای موجود شاهد: outputs/20q-live-agent-trace-index.jsonl و outputs/live-agent-get-verification.json در worktree Backend. این شواهد فنی، پذیرش ۲۰ پاسخ متنی، پایداری پس از Restart یا سلامت اجرای فعلی را ثابت نمی‌کنند.

### ۷. قواعد نگهداری و همگام‌سازی

- مقصد نهایی همین فایل docs/adviser-public-read.md در main مخزن shahab-demo است. در زمان تهیه پیش‌نویس این مسیر در main وجود نداشت؛ نسخه کامل مبنا در PR269 موجود بود. انتشار این سند با یک تغییر صرفاً مستنداتی مستقل انجام می‌شود؛ ادغام PR269 یا انتشار نرم‌افزار به‌صورت ضمنی مجاز نیست.
- نمایه docs/runbook/README.md تنها به همین بخش ارجاع دهد. دو فایل AGENTS.md در shahab-demo و shahab-mcp و دستورالعمل‌های عمومی Codex، ChatGPT و Dot ارجاع و الزام مشترک به این مرجع داشته باشند، نه متن موازی فرمان. مطابق اصلاحیه M02-T11 هرگونه تغییر در پلاگین‌ها، اسکیل‌ها، نسخه‌ها، منابع و دستورالعمل‌های تخصصی shahab-planner و bank-mcp-builder خارج از دامنه و ممنوع است. شناسه مشترک الزام راه‌اندازی در دستورالعمل‌های عمومی SHAHAB-STARTUP-M02-T09-R1 است؛ تغییر سیاست نیازمند بازبینی و نسخه‌بندی همزمان همان الزام است. نسخه قابل استفاده مرجع فقط main پس از انتشار است؛ SHA فایل منتشرشده و وضعیت انطباق سه ایجنت در شواهد همان مأموریت انتشار ثبت می‌شود. در استفاده عادی تطابق شناسه و مرجع به‌صورت سبک احراز می‌شود و کنترل کامل میزبان در شرایط بخش ۳ انجام می‌گیرد. عدم تطابق نسخه سیاست یا ناتوانی خواندن مرجع یعنی توقف همان اقدام و گزارش، نه استفاده از حافظه گفتگو.
- ارتقا یا تغییر نسخه در همان PR بازبینی مسیر/پروفایل و با تأیید مالک ثبت شود: وضعیت، تاریخ، هویت/هش نسخه، محدوده، جانشین و تاریخ بازنشستگی. پروفایل محلی خصوصی است؛ پارامترهای غیرمحرمانه و هش آن ثبت می‌شوند، کلید، محتوای اعتبارنامه، توکن، cookie، مسیر محرمانه یا داده شخصی به Git منتقل نمی‌شود.
- تغییرات محلی تأییدنشده، عدم دسترسی به منبع یا نتیجه ناموفق نباید با اصلاح کد در حین آزمون، تغییر دامنه، manifest جدید یا دست‌کاری جعبه‌ابزار مشترک، پروفایل بانک و کنترل‌های موجود پنهان شوند. ابتدا گیت شکست و شاهد دقیق ثبت شود. اگر بازیابی مجاز بخش ۶ ممکن است، در همان محدوده ادامه دهید؛ اگر رفع مشکل مستلزم تغییر تنظیم، راه‌اندازی مجدد تونل، اختیار تازه یا اقدام خارج از دامنه باشد، مسیر متوقف و تصمیم مالک اخذ شود.

### ۸. منابع و مرز این بازنگری

- [سند مبنا در PR269، کامیت 94b58b5](https://github.com/Brotherlouiee/shahab-demo/blob/94b58b575aff563308e169fc1e2e6b3ee559c5ee/docs/adviser-public-read.md)
- [گزارش تاریخی PR269](https://github.com/Brotherlouiee/shahab-demo/blob/94b58b575aff563308e169fc1e2e6b3ee559c5ee/docs/pr269-agent-connection-investigation-fa.md) — حفظ شود؛ فرمان‌های تاریخی آن جایگزین مرجع جاری نیستند.
- [نقطه ورود Backend](https://github.com/Brotherlouiee/shahab-demo/blob/94b58b575aff563308e169fc1e2e6b3ee559c5ee/scripts/phase2_tunnel_host.py)، [مسیر سلامت Backend](https://github.com/Brotherlouiee/shahab-demo/blob/94b58b575aff563308e169fc1e2e6b3ee559c5ee/backend/app/api/v1/health.py)، [قرارداد inventory Backend](https://github.com/Brotherlouiee/shahab-demo/blob/94b58b575aff563308e169fc1e2e6b3ee559c5ee/backend/app/application/tunnel_session.py#L137-L160)
- [تنظیمات tunnel-client v0.0.20](https://github.com/openai/tunnel-client/blob/v0.0.20/docs/configuration.md)، [پروتکل همان نسخه](https://github.com/openai/tunnel-client/blob/v0.0.20/docs/protocol.md)
- ممیزی خواندنی M01، M02-T01/T01-B/T02/T03 و طرح نهایی M02-T07 و سه اصلاح مالک در M02-T09، تاریخ ۲۳ و ۲۴ دسامبر ۲۰۲۶.

**سابقه تصمیم:** M02-T09 با سه اصلاح مالک از نظر محتوایی تأیید شد. M02-T10 صرفاً بسته پیشنهادی انتشار مستندات و همگام‌سازی دستورالعمل‌هاست؛ هیچ آزمون، راه‌اندازی، توسعه نرم‌افزاری، تغییر معماری یا تنظیم اجرایی و ادغام PR در این مرحله انجام نشده است. اجرای فرمان و سایر تغییرات مصوب، مستلزم تأیید جداگانه مالک هستند.

---

## متن فنی و سوابق نسخه مبنا (حفظ کامل)

> بخش‌های بعدی عین محتوای نسخه مبنای PR269 هستند. وضعیت‌ها و فرمان‌های آنها به زمان و دامنه همان شاهد مربوط‌اند، حتی اگر در متن اصلی از لفظ «جاری» یا «فعلی» استفاده شده باشد. برای راه‌اندازی جدید و قواعد بازیابی و دامنه پذیرش صرفاً بخش مرجع واحد بالا ملاک است، پس از تصویب مالک. محدودیت‌های تاریخی مربوط به یک آزمایش یا بانک مشخص به ممنوعیت دائمی توسعه بانک‌های دیگر تعمیم نمی‌یابند. حفظ سوابق به معنی تکرار آزمون یا تمدید اعتبار مسیر نیست.

## قرارداد محلی نشست نسخهٔ ۲ و وضعیت جاری

**PARTIAL — آزمون زنده BLOCKED**. وضعیت نسخهٔ ۲ بر سوابق زیر مقدم است. گردشگری اولین بانک اثبات است. پذیرش و مهاجرت به بانک دوم هنوز انجام نشده است.

|مرز|قرارداد قدیمی PR31 در bcd81339|قرارداد نسخهٔ ۲ در Backend فاز ۲|
|---|---|---|
|unified_local_runtime.py سطرهای ۱۴۱ تا ۱۸۹ و ۳۵۲ تا ۳۷۶|list_routes ردیف آماده را فهرست می‌کند. open_get شناسهٔ یک‌بارمصرف می‌گیرد. call_get و call_post به نشست و اقدام بررسی‌شده وابسته‌اند. close_get رسید حسابداری می‌سنجد.|Backend از ماژول نصب‌شده برای مشخصات ابزارها، شناسه‌های کد، Launcher و worker استفاده می‌کند. Runtime مبتنی بر manifest ساخته نمی‌شود. رابط دستی برای رگرسیون جدا می‌ماند.|
|public_get_session.py سطرهای ۴۳ تا ۱۵۸|reviewed_session پروندهٔ دستی و هش آن را می‌خواهد. worker مشخصات ابزار و سقف فراخوانی را از فایل محلی می‌خواند.|SessionV2 در پوشهٔ موقت جدید فقط پس از اعتبارسنجی هویت و C02، سیاست و ورودی داخلی worker را تولید می‌کند. get-session.json در این مسیر فقط tools و max_calls دارد. فایل تأیید دستی، بازپخش یا نشست پیشین ورودی نیست.|
|Host.serve و Host.handle|در هر reserve میزبان قفل، pin، مقصد، بودجه و مهلت را می‌سنجد. record و settle مصرف را ثبت می‌کنند.|زیرکلاس محلی همان Host پیش از واگذاری reserve به پیاده‌سازی اصلی، از حلقهٔ رویداد Backend اعتبار جاری را دوباره می‌خواند. رد یا timeout درخواست‌های جدید را می‌بندد. تسویهٔ قبلی از همان میزبان عبور می‌کند.|
|R01 و R02|ورودی بازیابی و سیاست در تست تزریق می‌شدند.|SessionV2.from_backend هویت را با AccountAccess و PolicyReader می‌بندد. retrieve_mcp پرسش و شمای ابزارها را به تصمیم‌گیر می‌دهد. فراخوانی و ادامه با تصمیم‌گیر است. پس از خروج از نشست و بررسی اختیار، پاسخ قابل بازگشت است.|

### ورودی و چرخهٔ عمر

- مصرف‌کنندهٔ مورد اعتماد Backend، access و token همان درخواست، current برای خواندن مجدد سیاست، accepted برای مسیرهای پذیرفته و قیمت، PublishedBank از کاتالوگ، ماژول ثابت runtime، مسیر خصوصی با ACL و تابع audit را فراهم می‌کند. هیچ‌یک پارامتر ابزار مدل نیست. شناسهٔ بانک، مقصد، نام بدون پیشوند و آرگومان دقیق جزو Route هستند. کنترل ابزار علاوه بر این به شمای Core متکی است.
- mcp_binding در ReadPolicyV1 باید با PublishedBank.binding() برابر باشد. هش پروفایل، artifact و کد، سقف‌ها، قرارداد شعب، seed و رابطهٔ والد به آن متصل‌اند. سیاست قبلی بدون این پیوند کافی نیست. اعتبار از خوانندهٔ جاری سیاست می‌آید. محاسبهٔ هش به‌تنهایی مجوز نیست.
- هر SessionV2 فقط در یک وظیفه ساخته می‌شود، اما چرخهٔ worker آن می‌تواند در همان بازیابی و فقط به تعداد renewals سیاست فعلی بچرخد. پس از انقضای TTL فنی و پیش از فراخوانی انتخاب‌شدهٔ بعدی، worker قبلی تسویه و worker تازه با شناسهٔ محلی جدید ساخته می‌شود. سیاست، هویت و binding دوباره بررسی می‌شوند؛ تغییر یا لغو سیاست و پایان رضایت/اختیار تمدید را رد می‌کند. سقف درخواست، بایت، هزینه، فراخوانی و زمان کل بازیابی در تمام نسل‌ها تجمعی است. فراخوانی مبهم یا منقضی‌شده حین اجرای شبکه تکرار نمی‌شود. برای GET از WORKER_ENTRY و برای قرارداد خواندنی شعب از runner.WORKER استفاده می‌شود. سقف زمان هر worker با سیاست و میزبان محدود می‌ماند.
- در عملیات چندمرحله‌ای شعب، فقط GETهای مقدماتی و POST پایانی قرارداد خواندنی منتشرشده، بدون صفحه‌بندی اضافی و با فیلترهای دقیق مجازند. هر مرحله C02 را می‌سنجد و کنترل بدنه و ترتیب در Host باقی می‌ماند. اجرای واقعی این شاخه آزموده نشده است. ابزار GET با شاهد same_session می‌تواند به مقصد جزئیات منتشرشده دسترسی داشته باشد. تولید مسیرهای جدید از شناسه‌های تازهٔ سایت هنوز نیازمند اتصال کاتالوگ R01 است.
- نشست، دادهٔ شبکه را از ورودی گفت‌وگو نمی‌گیرد. یک تصمیم‌گیر مورد اعتماد باید فقط پرسش، شمای ابزار و نتیجهٔ موقت را به مدل عرضه کند. ابزار و آرگومان از ترتیب ثابت ساخته نمی‌شود. پاسخ ناقص یا not_found به معنی قبولی محتوا نیست. GET و POST برای یک درخواست روی workerهای تخصصی جدا هستند. بودجهٔ مشترک بین چند نشست مستقل باید در مرجع جاری محصول اعمال شود.
- انقضای فنی پیش از فراخوانی بعدی به چرخش محدود worker می‌انجامد؛ انقضای حین دریافت، لغو، خطای ابزار، رد تمدید یا تغییر سیاست باعث رد می‌شود. پاسخ نهایی تا تسویهٔ نسل‌ها، کنترل pinها، نبود رزرو باز، ثبت ReceiptV2 و کنترل مجدد اختیار آزاد نمی‌شود. هر نسل رسید فنی مستقل دارد و بودجهٔ بازیابی میان آن‌ها حفظ می‌شود. پاک‌سازی فایل‌های موقت پس از تسویه انجام می‌شود. completed در رسید، وضعیت فنی worker است. رسید و هش audit برای مقصد حسابرسی Backend است. متن کامل ورودی، سؤال یا توکن در آن قرار ندارد.
- استقرار هم‌میزبان به Python 3.12 ایزوله، محیط مجازی و نصب قفل‌شدهٔ Core و MCP 2.3.0، شاخهٔ PR31 و دسترسی Backend به کاتالوگ منتشرشده و سیاست واقعی نیاز دارد. runner.verify همان کنترل artifact نصب‌شده را اجرا می‌کند. این PR سرویس، توکن یا مجوز عملیاتی تازه‌ای به محیط اضافه نمی‌کند.

### شاهد و محدودیت

آزمون محلی مستقل با Host و Provider از فایل Git با شناسهٔ 86c52f4f3cffd2b0588225d86eb87a540a01302b، mailbox واقعی و SourceClient شبیه‌سازی‌شده، یک رزرو و دو بایت ثبت کرد. پس از لغو، تسویه مجاز و رزرو دوم رد شد. مانده صفر بود. در آزمون جداگانه، Launcher با فرایند ایزوله و MCP آزمایشی 1.29.0 چرخهٔ initialize، فهرست ابزار، فراخوانی، تسویه و پاک‌سازی را طی کرد. شبکهٔ بانک بسته بود. تابع تصمیم، بررسی نصب، بارگذاری پروفایل و منبع آزمایشی بودند. این شاهد معادل اجرای worker قفل‌شده یا استقلال ایجنت نیست.

مالک اعلام کرده Backend روی میزبان فعلاً محیط اجرا ندارد. اتصال گفت‌وگوی موجود مستقیماً Launcher را می‌بیند. اتصال ورودی طبیعی، مصرف‌کنندهٔ واقعی R01، PolicyReader عملیاتی، انتشار پروفایل و ابزارهای نسخهٔ ۲ به مدل، اجرای لایهٔ محصول و داوری ۲۰ سؤال در این نشست اثبات نشده‌اند. نسخهٔ ۲ به‌صورت تابع داخلی تحویل شده است.

## سابقهٔ پیش از نسخهٔ ۲ برای چرخهٔ چندبانکی در ۲۱ دسامبر ۲۰۲۶

**PARTIAL**. این بخش وضعیت جاری را ثبت می‌کند. بخش‌های بعدی سابقهٔ بررسی‌های پیشین‌اند. تصمیم توقف موقت یا پیشنهاد محدودکردن محصول به یک بانک در آن‌ها سیاست جاری نیست.

```mermaid
flowchart TD
    A["ایجنت و پرسش طبیعی"] -.-> B["C05a و R01 · پذیرش و نیاز"]
    B -.-> C["C02 · هویت و سیاست"]
    C --> D["R02 · Retrieval"]
    D -.-> E["Launcher و Host Authority"]
    E --> F["MCP و پروفایل بانک"]
```

خط‌چین یعنی اتصال محصولی اثبات نشده است. پیکان C02 به R02 در آزمون قرارداد برقرار است. پیکان پایانی مطابق کد PR31 است و در این دور درخواست بانکی نداشت. اتصال فعلی گفت‌وگو مستقیماً به Launcher می‌رسد و از این زنجیره عبور نمی‌کند.

|مرز|شاهد و کمبود|
|---|---|
|ورودی Backend|backend/app/main.py و backend/app/api/v1/router.py در base و head یکسان‌اند. مسیر Adviser یا مصرف‌کنندهٔ پرسش طبیعی به این کد متصل نیست.|
|C05a و R01|Blueprint سطرهای ۹۰۶ و ۹۱۰ تا ۹۱۸ و Implementation Plan سطرهای ۶۲۷۹ تا ۶۳۰۰ مالکیت تصمیم‌ها را تعریف می‌کنند. accepted و live_need ورودی‌اند. تصمیم واقعی هدف، انتشار و نیاز به بازیابی از پرسش تولید نمی‌شود.|
|C02|ReadScope هویت، زمینه، پلن، رضایت، انقضا، لغو و تغییر نسخه را از ورودی Backend می‌سنجد. نبود PolicyReader به رد منتهی می‌شود. شناسه و نسل در حافظهٔ فرایند، نشست میزبان نیستند. تصمیم‌های عمومی سطرهای ۲۰۸۷ و ۴۱۸۷ برنامه بازند. مجوز آزمون جای آن‌ها را نمی‌گیرد و بازبودنشان دلیل مستقل منع هر آزمون تک‌دامنه نیست.|
|R02|inspect_launcher با قرارداد call_tool فقط list_routes را فرا می‌خواند. نام ابزار GET را در بانک متناظر و آرگومان دقیق POST را مقایسه می‌کند. شمارش، اعتبارسنجی آرگومان GET یا اختیار اجرا نیست. پس از بررسی، زمینه بسته می‌شود. read همچنان فقط با منبع آزمون سنجیده شد.|
|Host و Launcher|در PR31 توابع build_preview و seal مجوز تازه صادر نمی‌کنند. open_get یک ردیف تأییدشده را مصرف می‌کند. call_get و call_post امکان استعلام C02 پیش از هر reserve داخلی را عرضه نمی‌کنند. close_get تعداد رزرو و تسویه، بایت‌ها، بسته‌شدن و هش audit را می‌سنجد. رسید GET_V1_ACCOUNTING_ONLY اثبات معنایی نیست.|
|ایجنت|ورودی مدل و مسیر انتخاب مستقل در این PR اجرا نشده‌اند. سؤال‌های طبیعی، trace انتخاب و رسید زنده برای این نسخه وجود ندارد.|

### مبنا و حذف محدود

هر هشت شناسهٔ MCP در جدول پایین با PR31 در bcd8133903ec8ab3b1b26c970024cf40558d51b6 تطبیق یافت. PR33 مستقل و ادغام‌نشده است. قرارداد فایل و امضای HostBinding و answer_host فقط در source_access.py و آزمون مرتبط در میان ۹ فایل تغییرکردهٔ PR269 دیده شد. Host ثابت هیچ مصرف‌کننده‌ای برای آن ندارد. کد و آزمون مختص آن از برش فاز ۲ حذف شدند. شواهد و نسخهٔ قبلی در f4c62e28559fbcab5211dd116147f3921c8ac0cb باقی‌اند.

### شواهد گردشگری و شرط انتقال

در کشف مستقیم، active_get خالی، ۲۰ نشست، ۱۳ ابزار GET در هر نشست و یک اقدام tourism_branches با city=1110 و province=8 مشاهده شد. بازپخش پاسخ در CallToolResult با هویت و سیاست آزمایشی مطابق همین شمارش بود. این آزمایش جاری‌بودن مجوز هنگام اجرای آینده، نصب یکسان یا ارتباط زندهٔ Backend را ثابت نمی‌کند. SDK محلی 1.29.0 و قفل dev15 نسخهٔ 2.3.0 است.

برای هر بانک، ابتدا شناسه و هش پروفایل کاندید و منبع عمومی، فهرست ابزارها و دامنهٔ خواندن را جداگانه بررسی کنید. تغییر اتصال نباید روی پروفایل مبنا انجام شود. اجرای همان چرخه مستلزم صادرکننده و لغوکنندهٔ معتبر نشست در Backend، کنترل C02 در هر ارسال و رسید نهایی مرتبط با درخواست است. بدون این شروط هیچ نشست یک‌بارمصرفی باز نشود. پس از آن، ورودی عامل صرفاً پرسش طبیعی است. برای هر سؤال، ابزارهای عرضه‌شده، انتخاب‌ها و آرگومان‌های واقعی، تصمیم C02، مرجع بانک، وضعیت فنی، رسید تسویه، پاسخ و داوری مستقل باید به همان بانک و اجرای مشخص متصل شوند.

گردشگری ۰ از ۲۰ اجرا شده، پذیرش فنی BLOCKED، عامل و معنا NOT_EVALUATED. پروفایل جدیدی ساخته نشد. بانک دوم تا قبولی کامل بانک اول شروع نمی‌شود. دو شناسهٔ مصنوعی در آزمون واحد صرفاً جداسازی موجودی بانک‌ها را می‌سنجند.

### CI این برش

در 6d13a006، کار 156597030005 با ۲۴ آزمون و کنترل نوع ۱۱۵ فایل گذشت. کار 156597041534 در npm audit برای Vite 8.3.3 شکست خورد. روی پایهٔ 40f6871 و سر شاخه، package.json با شناسهٔ 174f3af6bfd05d62d1159e308ffce5680f0ef170، package-lock.json با شناسهٔ c616e76728232ba08541f93ebc74144b2417987e و security.yml با شناسهٔ 9481417fbd845b88fcd91e4c73b2ca5d64d946a4 یکسان‌اند. اجرای هم‌زمان روی پایه یافت نشد. آسیب‌پذیری در ورودی مشترک وجود دارد. گیت امنیت همچنان برقرار است.

## سابقهٔ بازبینی

## مبنا و مرز اجرا

مبنای شاخهٔ feat/adviser-scoped-public-read همان main در 40f6871c68bf146fa6d41093121dd8a3a92e20bd است. مرجع پیوست با این نسخه یکسان است. فایل‌های Blueprint نسخه ۱.۶ و برنامه به ترتیب شناسهٔ Git 9681c2bf6c3149317c3788516748084cfb6eac7c و daa448b2dbb204b4ab081a38bc13548f1a8c8de6 دارند. بندهای B03، B04، B05 و خطوط ۹۱۰ تا ۹۱۸ و ۱۴۱۲ تا ۱۴۱۴ مرز پیشنهاد و اختیار را مشخص می‌کنند. پیشنهاد محیط دستگاه در خط ۱۵۳۴ وارد این مسیر نشد.

فضای اولیه checkout محصول نداشت. اتصال مستقیم Git خطای گواهی داد. شاخه از طریق GitHub روی SHA مشخص ساخته شد و توسعه با نسخه‌های انتخابی همان commit در محیط جدا انجام شد. وضعیت IDE مالک مشاهده نشده است. اصل توسعهٔ مرحله‌ای، مرور منابع و حفظ طراحی و داده رعایت شد. هیچ migration یا انتشار عملیاتی انجام نشد.

## وضعیت پیش از تغییر اولیه

شماره‌ها به خطوط SHAHAB_PHASE_2_IMPLEMENTATION_PLAN.md اشاره دارند. طبقه‌بندی فقط مربوط به این مسیر است. جست‌وجو در فایل‌های انتخابی و ریشهٔ ترکیب برنامه انجام شد و اثبات نبودن فایل در کل مخزن نیست.

|بسته|وضعیت|شاهد و آزمون|
|---|---|---|
|C01، ۹۵|وابسته/باز|ساختار backend/app/core و docs/architecture/module-map.md موجود است. قفل مالکیت و قرارداد این خدمت احراز نشد. بررسی import در محدودهٔ محلی گذشت.|
|C02، ۸۶۲|نیمه‌کاره|در backend/app/api/v1/account_access.py مسیر authenticated_account از actor و require_active_account استفاده می‌کند. accounts/sqlalchemy_access.py پیاده‌سازی پایدار دارد. test_logout فقط AccountAccess آزمایشی را پوشش داد.|
|C05a، ۴۱۰۴|فقط برنامه‌ریزی‌شده|کاتالوگ محصول در api/v1/router.py احراز نشد. ورودی قیمت و مسیر آزمون مصنوعی است.|
|R01، ۶۱۵۴|فقط برنامه‌ریزی‌شده|پذیرش زنده در backend/app/main.py احراز نشد. test_forgery فقط مرز پس از پذیرش را می‌سنجد.|
|R02، ۶۲۷۹|فقط برنامه‌ریزی‌شده|Source Access محصول در ترکیب برنامه احراز نشد. آزمون دریافت فقط در برش جدید اجرا شد.|
|R09، ۷۳۷۲|فقط برنامه‌ریزی‌شده|اتصال زمینهٔ گفتگو به این مسیر یافت نشد. آزمون محصول اجرا نشد.|
|A01، ۷۵۶۷|وابسته/باز|پیشنهاد دستیار مجوز نیست. اتصال به Adviser یا آزمون محصول احراز نشد.|
|A02، ۷۷۰۱|وابسته/باز|پروندهٔ ماندگار در این سناریو لازم نیست. آزمون محصول اجرا نشد.|
|A06، ۸۲۲۲|فقط برنامه‌ریزی‌شده|پایش رابط بانکی از این برش خارج است. آزمون محصول اجرا نشد.|

## قرارداد و شواهد

در برنامه، TASK:CORE:C02:003 به توافق عضویت و نقش در ۰۰۲ و مرز C01 وابسته است. ورود به ۰۰۴ به قفل قرارداد و مالکیت C01 و شناسایی مصرف‌کنندگان Assistant و C03 نیاز دارد. نقش منطقی مصرف‌کنندگان روشن است ولی قرارداد عملیاتی و قفل آن احراز نشده است. ورود به ۰۰۵ مستلزم بازبینی سیاست ۰۰۳ و قرارداد ۰۰۴ است. تصمیم DECISION:C02:03 پیش از اجرای زندهٔ بین‌دامنه‌ای، تنظیم نگهداری یا فعال‌سازی آستانهٔ تازگی لازم است. این PR هیچ‌یک را فعال نمی‌کند.

- در backend/app/accounts/public_read.py قرارداد ReadPolicyV1 فقط از خوانندهٔ مورد اعتماد Backend، با شناسهٔ حساب از AccountAccess، دریافت می‌شود. هیچ مسیر عمومی ساخت سیاست وجود ندارد. دامنهٔ داده فقط خواندن عمومی Adviser است. انتقال زمینه مجاز نشده است. احراز رضایت، عضویت فعال، امکان قانونی و فنی و انتساب اختیار به خدمت در خوانندهٔ سیاست محصول هنوز باز است.
- در backend/app/application/source_access.py هر Retrieval یک نیاز پذیرفته‌شده را در یک وظیفه می‌پذیرد. پیشنهاد باید با مسیر و آرگومان کامل در هر دو فهرست مجاز تطابق داشته باشد. دادهٔ خام AcquisitionV1 فقط برای پردازش داخلی است. انتشار دانش یا تحویل به مدل انجام نمی‌شود. زمان یکنواخت محلی برای سنجش مهلت است و تازگی رسمی بانک را اثبات نمی‌کند.
- هنگام انقضای فنی، پیش از درخواست بعدی، شناسهٔ محلی عوض می‌شود. بودجه و سابقهٔ درخواست تکراری باقی می‌ماند. انقضای میان دریافت باعث توقف می‌شود. لغو با لغو وظیفهٔ جاری انجام می‌شود. رزرو هزینه محافظه‌کارانه است و تسویهٔ مالی یا شمار قطعی ترافیک نیست. منبع باید حد رمزگشایی را خودش رعایت کند. آزمون oversize رد خروجی بیش‌ازحد را پس از تحویل قطعه می‌سنجد.
- این نسخه مسیر شبکه، endpoint، پایگاه جدید یا مجوز پیش‌فرض ندارد. محدودیت تکرار در همان بازیابی برقرار است. تضمین میان چند پردازش، اعتبارسنجی محتوای خارجی، جلوگیری از نشت در تمام مصرف‌کنندگان و تسویهٔ توزیع‌شده آزموده نشده است.

|ردیابی جزئی|آزمون‌ها در backend/tests/test_public_read.py|
|---|---|
|REQ:CORE:082، AC:CORE:C02:033 و REQ:CORE:092، AC:CORE:C02:043|test_no_authority، test_forgery، test_rotation|
|REQ:CORE:093، AC:CORE:C02:044 و REQ:CORE:076، AC:CORE:C02:027|test_change، test_logout، test_revoke_before_dispatch، test_limits، test_scope_cannot_reset_budget|
|REQ و AC متناظر RAG:R01:001 و RAG:R02:001 تا 003|test_forgery، test_rotation، test_interrupt، test_cancel، test_duplicate، test_oversize|

نتیجهٔ تاریخی پیش از بازبینی در Python 3.12.16 در نسخهٔ انتخابی مخزن

```text
python -m unittest -v backend.tests.test_public_read
Ran 12 tests in 0.026s
OK
python scripts/validate_import_boundaries.py
import boundary validation passed
```

این اجرا با OTP آزمایشی و منبع مصنوعی انجام شد. مجموعهٔ کامل، PostgreSQL، Ruff، mypy و آزمون عامل واقعی در این محیط اجرا نشدند.

## مرجع ثابت MCP

مبنای مقایسه سر شاخهٔ PR31 مخزن Brotherlouiee/shahab-mcp در bcd8133903ec8ab3b1b26c970024cf40558d51b6 است. مقایسهٔ دو خواندن در همین commit برای محتوا و شناسهٔ Git هر هشت فایل یکسان بود. تغییر ارسالی در مخزن MCP صفر است. این فهرست نمونه‌های مشخص اجزاست و هویت نصب ویندوز یا تمام فایل‌های بسته را اثبات نمی‌کند.

|مسیر|شناسهٔ Git|
|---|---|
|mcp core/src/shahab_mcp_core/server.py|527351389e1aa179b75c6259caf806f36f2593cc|
|tourism-mcp-g05/src/bank_project/adapter.py|dd069a41180b3de3b82c2c92ad10f54601ddc3dc|
|tourism-mcp-g05/config/bank_profile.json|2fa7ac0fcb9b4806c11974a3b0541c48fb7aec01|
|mcp core/scripts/test_host_authority.py|86c52f4f3cffd2b0588225d86eb87a540a01302b|
|mcp core/scripts/independent_mcp_launcher.py|52d8d73c17b5776921b212e09b1ad9c7954ee21b|
|mcp core/scripts/unified_local_runtime.py|3bba4a03b1c599accd242e5d9989361815fcd760|
|mcp core/scripts/mission_batch.py|0605ff56cab147469137b6eec906418d55b69b43|
|mcp core/scripts/mission_catalog.py|1db9fc1f4d54eb21f3d191fd06a8dbeda7c42f82|

در PR31 آماده‌ساز mission_batch با build_preview و seal، کاتالوگ mission_catalog و مانیفست محلی حفظ شده‌اند. در unified_local_runtime.py تابع inventory فقط ردیف‌های منقضی‌نشده و مصرف‌نشده را عرضه می‌کند. تابع call_get درخواست را به worker واگذار می‌کند. مرزی که پیش از هر اتصال داخلی تصمیم تازهٔ C02 را دریافت کند در این رابط احراز نشد. ایجاد UUID محلی مجوز آن worker را ایجاد نمی‌کند. هیچ ابزار بانکی اجرا نشد.

## گیت‌های باز

مالک باید سیاست محدود خواندن عمومی را با مرجع نقش، پلن، رضایت، حدود و شرایط ایجاد مجدد مشخص کند یا اجرای زنده بسته بماند. برای C02:03 نیز انتخاب بین توقف پس از تغییر مجوز و ادامه صرفاً با اعتبارسنجی تازه، همراه با سیاست نگهداری مصوب لازم است. فعلاً تغییر اختیار موجب توقف می‌شود. مقادیر fixture تصمیم محصول نیستند.

پس از تثبیت قراردادها باید مصرف‌کنندگان واقعی C05a و R01، خوانندهٔ سیاست و مسیر مجاز تک‌درخواست به R02 متصل شوند. پیش از احراز کنترل در مرز هر درخواست و مجوز میزبان، آزمون زنده مجاز نیست. برای هر ۲۰ پرسش این دور، ارسال به عامل و آزمون زنده انجام نشد. وضعیت agent_acceptance و semantic_acceptance برابر NOT_EVALUATED است. وضعیت technical_acceptance برای اتصال واقعی BLOCKED و برای برش آفلاین PARTIAL است. نتایج اجرای قبلی تونل به این تغییر منتسب نشده‌اند.

## بازبینی مأموریت ۱.۲ در ۲۱ دسامبر ۲۰۲۶

شاخهٔ پایدار phase2/integration طبق دستور مالک از مبنای بالا ساخته شد. PR 269 از همان شاخهٔ کاری به این مقصد تغییر کرد. هیچ‌یک از PRهای مستنداتی ۱۷۶، ۲۰۹ و ۲۱۰ خط یکپارچه‌سازی نبود. درخت محلی اولیهٔ slice فاقد commit و remote بود. آن را تغییر ندادیم. برای بررسی از فایل‌های انتخابی GitHub در 78a19bc7d521a08f5509e186467bfd433390b794 و نمایهٔ محلی جدا استفاده شد. مبنای شش سند حاکم در دو SHA یکسان بود. تصمیم صریح مالک در این دور بسته ماندن مسیر زنده است.

### قرارداد پیش از فعال‌سازی

وظایف C01:001 تا 003 مربوط به مبنا، مالکیت ماژول‌ها و مرز Core و Adviser هستند. در backend/app/api/v1/account_access.py هویت نشست به SqlAlchemyAccountAccess._valid_session و require_active_account می‌رسد. این مسیر هویت و نسل حساب را در PostgreSQL بررسی می‌کند. در backend/app/infrastructure/db/models.py مرجع عضویت سازمان، رضایت خواندن یا ماتریس دسترسی Adviser پیدا نشد. در backend/app/api/v1/router.py مسیر Adviser شناسایی نشد. هیچ مسیر عمومی به این تغییر اضافه نشده است. در صورت نبود سیاست، پس از کنترل هویت و قبل از تولید نشست محلی، خواندن رد می‌شود.

در قرارداد داخلی، پیشنهاد با دامنه و حالت تأییدشده، خدمت، قابلیت، بانک، مقصد و آرگومان دقیق مقایسه می‌شود. مجموعه‌های انتشار و نیاز زنده فقط ورودی مورد انتظار از Backend هستند. هیچ پیاده‌سازی کاتالوگ، تشخیص معنایی یا صدور سیاست محصول از آن‌ها استنباط نمی‌شود. نتیجهٔ خام فقط پس از پایان عادی جریان و کنترل مجدد اختیار پس از ثبت دریافت بازمی‌گردد. رخداد received ثبت دریافت است و ممکن است با رد تحویل دنبال شود. قراردادهای ADR-RAG-02، ADR-RAG-04 و ADR-RAG-34 برای اتصال واقعی باز می‌مانند.

|معیار|مسیر و مصرف‌کننده|شاهد و محدودیت|
|---|---|---|
|C02:003/004/005، REQ:CORE:091–094، AC:CORE:C02:042–045|accounts/public_read.py در application/source_access.py|test_no_read_from_login_or_catalog_alone و test_change، مرز منفی و تغییر زمینه. تولید دادهٔ سیاست واقعی باز است.|
|C05a:004، AC:CORE:C05A:021–024 و AC:RAG:R09:002|کنترل domain و experience_mode در ReadScope|رد حالت یا حوزهٔ دیگر. مصرف‌کنندهٔ مکالمه و کنترل تغییر صریح در UI احراز نشده‌اند.|
|AC:RAG:R01:005 و 008|live_need و بودجهٔ Retrieval|رد نیاز فاقد مجوز و حفظ سقف بین نسل‌ها. انتخاب هدف از پرسش آزموده نشده است.|
|AC:RAG:R02:002 و 008|Retrieval.read|آزمون جعل مسیر، محتوای دستورمانند، قطع، لغو وظیفه، جداسازی وظایف، عدم تحویل پاسخ ناقص و بازبینی پیش از تحویل. شواهد منبع مصنوعی‌اند.|
|C02:004، AC:CORE:C02:033|backend/tests/test_account_access_postgresql.py، test_login_does_not_grant_adviser_access|قرارداد HTTP موجود، هویت PostgreSQL و رد خواندن بدون سیاست، سپس ابطال هویت. اجرای این آزمون به محیط موقت CI وابسته است. ورود با OTP آزمایشی است. مسیر HTTP خواندن زنده آزموده نمی‌شود.|

### شواهد بازبینی مستقل

در فایل backend/app/application/source_access.py روی نسخهٔ ورودی، چهار آزمون اضافه پیش از اصلاح دو شکست و دو خطا داشتند. بازبین مستقل بازبینی مجدد سه اصلاح اول را انجام داد. مورد آخر پس از آن با آزمون جدا اضافه شد.

|خط در نسخهٔ بررسی‌شده|شدت و اثر|اصلاح و شاهد|
|---|---|---|
|۱۰۸–۱۱۹|زیاد، امکان پذیرش پیشوند با پنهان شدن استثنا در خروج آداپتور|کنترل پایان عادی و لغو، test_suppressed_errors_never_release_prefix|
|۱۱۶–۱۱۹ و ۱۳۱–۱۴۰|متوسط، لغو حین حسابرسی دریافت|کنترل دوباره پیش از تحویل، test_revoke_at_receipt|
|۷۸–۸۳ و ۱۳۳–۱۳۷|متوسط، افشای متن خطا یا از دست رفتن لغو|کد ثابت audit و حفظ لغو، test_audit_error_on_close و test_cancel_survives_audit_error|
|۱۱۰–۱۱۶ نسخهٔ اصلاحی|کم، لغو هنگام رزرو|کنترل پیش از ورود به منبع، test_cancel_during_reservation|

اجرای محلی ۲۲ آزمون با Python 3.12.16 و دستور python -B -m unittest backend.tests.test_public_read موفق بود. کنترل import در زیرمجموعهٔ محلی و git diff --check انجام شد. ابزارهای PostgreSQL، SQLAlchemy، Ruff و mypy محلی موجود نبودند. نتایج CI به SHA هر اجرا در خود PR پیوند می‌خورند.

### تفکیک خطاهای پایه

در نسخهٔ ورودی، اجرای مستقیم روی SHA پایه در فهرست GitHub نبود. بنابراین یکسانی محتوای ورودی ثابت شد و بازتولید تاریخی مستقل روی main احراز نشد. شمارهٔ attempt نیز در فرادادهٔ برگشتی نبود. ارجاع به BASELINE_FAILURE بر اساس طبقه‌بندی مالک و برابری ورودی‌هاست. هیچ تغییری به این سه فایل اعمال نشد.

|اجرای ورودی|نخستین علت|شناسهٔ فایل یکسان روی پایه و شاخه|
|---|---|---|
|Quality gates، 50678413768، job 156378278184|Ruff در scripts/ci/classify_changes.py خط ۱۶|256c2a5d56797282e079e8f9e966757a963419f5|
|Security، 50678413766، job 156378271233|npm audit روی Vite 8.3.3 در package-lock.json، بحرانی|c616e76728232ba08541f93ebc74144b2417987e|
|Container، 50678413779، job 156378273660|Dockerfile خط ۲۶، تعارض krb5-libs 1.22.5-r0 با pin نسخهٔ 1.22.3-r0|9cd59eaf95fa2006d714791fd297df35a3ee6add|

فعال‌سازی نیاز به تعیین DECISION:C05A:001 برای مشاورهٔ هر پلن، C02:03 برای تازگی و نگهداری و سیاست مصوب رضایت، منابع و سقف‌های محدود دارد. وضعیت فعلی رد در نبود اختیار، بدون انتقال زمینه یا نگهداری جدید است. گزینهٔ بعدی پس از تصویب سیاست، اجازهٔ محدود و قابل لغو فقط در همان دامنه است. حتی با این تصمیم نیز اتصال کنترل هر درخواست MCP و آزمایش واقعی لازم است. هیچ‌یک از ۲۰ پرسش این دور به عامل ارسال نشد.

## اجرای محلی و آزمون سلامت در شاخهٔ فاز ۲

نسخهٔ ورودی 19504316 است. این دو ابزار برای اپلیکیشن فعلی و runtime موجودند. اجرای آن‌ها هیچ مجوز بانکی ایجاد نمی‌کند.

- در محیط مجزای Python 3.12 با نصب هش‌دار requirements/image-runtime.lock، از ریشهٔ checkout فرمان `python -I -B scripts/phase2_host.py start` همان backend.app.main:app را در پیش‌زمینه روی 127.0.0.1:8769 اجرا می‌کند. مسیر معمول از SHAHAB_DATABASE_URL موجود استفاده می‌کند و پیش از اعلام سلامت یک SELECT 1 از موتور برنامه انجام می‌دهد. پایگاه باید از قبل برای شهاب آماده باشد. برنامه هنگام شروع می‌تواند کاتالوگ مرجع پرسشنامه را تکمیل کند. اسکریپت migration یا ساخت پایگاه انجام نمی‌دهد. حالت diagnostic با افزودن `--diagnostic` تنظیمات شهاب را در همان فرایند کنار می‌گذارد و به پایگاه متصل نمی‌شود. OTP آزمایشی غیرفعال است.
- با همان مفسر، `python -I -B scripts/phase2_host.py health` و `python -I -B scripts/phase2_host.py stop` سلامت و توقف را مدیریت می‌کنند. health فقط زنده‌بودن و حالت فرایند را می‌سنجد. مسیر آماده‌بودن محافظت‌شده تغییر نکرد. stop به فرایند دیگری سیگنال نمی‌دهد. وضعیت موقت در محیط مجازی قرار می‌گیرد. قطع سخت فرایند می‌تواند نیازمند بررسی باقیماندهٔ وضعیت باشد.
- در محیط جداگانهٔ قفل‌شدهٔ dev15 با SDK 2.3.0، آدرس مطلق پوشهٔ مورد اعتماد mcp core از SHAHAB_MCP_CORE_DIR میزبان گرفته می‌شود. `python -I -B scripts/phase2_probe.py` هش کد PR31 و بسته را قبل از discovery-only کنترل می‌کند. فرایند هیچ ورودی بانکی، مانیفست مأموریت یا توکنی دریافت نمی‌کند. کنترل artifact به نام پوشهٔ mcp core نیز حساس است. نام فیلدهای SDK برابر is_error و structured_content است. پاسخ wire با نام‌های متفاوت همچنان پشتیبانی می‌شود. ترکیب دو قرارداد یا نبود پرچم خطا باعث رد است.
- در محیط Linux آزمایش، Backend روی loopback پاسخ ۲۰۰ داد. runtime پنج ابزار و ۱۵ شمای استاندارد را در حالت غیربانکی عرضه کرد. این دو آزمون مستقل‌اند. اجرای یکپارچهٔ SessionV2 در یک مفسر نیازمند سازگاری دو قفل است. نسخهٔ anyio، click، opentelemetry-api، pydantic، pydantic-core، starlette، typing-inspection و uvicorn بین دو قفل متفاوت است. قفل image-runtime برای تصویر Linux شامل uvloop است. این آزمون، نصب موفق Windows را ثابت نمی‌کند.
- در سرور API فعلی، ثبت مسیر Adviser، منبع پایدار PolicyReader و مصرف‌کنندهٔ واقعی R01 برای نشست موجود مشاهده نشد. هیچ ماتریس اختیار یا کاربر ساختگی برای جبران این کمبود استفاده نشده است. شرط پذیرش همچنان رسید اجرای واقعی بانک با تداوم بررسی C02 و داوری مستقل است.
