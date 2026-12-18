# تقرير هندسي نهائي: ATHAR، مرحلة المحاكاة والسوفتوير

**التاريخ:** 2026-12-18، اتحدّث 2026-12-19 بعد الـ merge وقرارات المالك
**النطاق:** خارطة الطريق المعتمدة ("Updated Operational Requirements"، الأقسام 1 لـ 23، والتوضيحات بعدها).
**مهم:** كل النتايج هنا **محاكاة** على كمبيوتر واحد (Windows)، ومعاها CI على Windows وUbuntu. ولا نتيجة فيهم اتقاست على عتاد حقيقي.

---

## 1. الخلاصة في سطور

- **LOCAL autonomy شغالة من أولها لآخرها، في الوضعين KNOWN وUNKNOWN:**
  - جعفر بيستكشف بخريطته هو.
  - لما يلاقي حتة ضيقة مايعدّيش منها، بيقرر هو يطلّع سفروت. القرار من الخريطة، مش بتايمر.
  - بيثبّت نقطة التقاء ليها إصدار، والاتنين بيستكشفوا في نفس الوقت.
  - بعدها الاتنين بيتقابلوا، وسفروت بيرجع الـ bay، والداتا بتتعمل لها sync، وسفروت بيقفل.
- **Perception على الروبوت:** كاميرا محاكاة، وclassifier بتاع ATHAR (scikit-learn). الروبوت مابيوصلوش أي ground truth.
- **Semantic messaging:**
  - tracks محفوظة بتوصل حتى لو الوصلة وقعت.
  - الروبوت بيقول "شخص محتمل" بس. "ضحية مؤكدة" ماتتقالش غير بقرار من المشغّل.
- **Adaptive comms:**
  - token bucket بأولويات من P0 لـ P4.
  - edge engine على الروبوت بيقرر جودة الفيديو لوحده.
  - الأوامر عمرها ما بتستنى ورا الفيديو.
- **History دائم، وExport CSV/JSON، وتقارير AR/EN (PDF عربي RTL)، و3D view مع تصدير GLB.**
- **الاختبارات:** آخر تشغيل كامل على قمة الـ stack، وفيه كل اختبارات المتصفح: **337 passed**.
- **الـ merge:** الـ PRs من #6 لـ #21 اتعملهم merge على `main` بموافقة المالك، و`main` دلوقتي عند `3b28116` (#21 كان توثيق + تصليح اختبار).
- **الـ CI:** كل PR عدّى على Windows وUbuntu قبل الـ merge بتاعه. CI على `main` بعد merge الكود (`73888ce`): **ناجح** على Windows وUbuntu (GitHub Actions run 50388552108).
- **الـ merge وافق على الكود بس، مش على القرارات.** القرارات المستنية موافقة في [PENDING_DECISIONS.md](PENDING_DECISIONS.md).

---

## 2. الـ Tasks اللي اتعملت

| Task | المحتوى | الحالة | PR و merge commit |
|---|---|---|---|
| ATH-501 | بيئات metric، ونافيجيشن بيحسب حجم الروبوت، وMap Library | Simulation verified | [#12](https://github.com/YousefMO17/ATHAR/pull/12), `54cf9c3` |
| ATH-503 | خرايط Swiss Dwellings (20 دور حقيقي القياس) | Software verified (الداتا برّه Git) | [#13](https://github.com/YousefMO17/ATHAR/pull/13), `a16cd8b` |
| ATH-502 | Exploration وLOCAL autonomy ونقطة الالتقاء | Simulation verified | [#14](https://github.com/YousefMO17/ATHAR/pull/14), `4de8247` |
| ATH-601 | كاميرا محاكاة وclassifier وواجهة `ai_interfaces/` | Simulation verified؛ وSCTNet **Deferred** للـ hardware integration (D-62) | [#15](https://github.com/YousefMO17/ATHAR/pull/15), `868c6e6` |
| ATH-602 | Semantic observations ومراجعة المشغّل | Simulation verified | [#16](https://github.com/YousefMO17/ATHAR/pull/16), `8631717` |
| ATH-603 | Adaptive comms وP0–P4 وedge engine وفريمات حقيقية | Simulation verified | [#17](https://github.com/YousefMO17/ATHAR/pull/17), `17a0cf2` |
| ATH-402 | ملخص التشغيل وExploration History والـ Export | Software verified | [#18](https://github.com/YousefMO17/ATHAR/pull/18), `52ae176` |
| ATH-403 | تقارير AR/EN بصيغ JSON/CSV/HTML/PDF | Software verified | [#19](https://github.com/YousefMO17/ATHAR/pull/19), `cdfbb6f` |
| ATH-404 | 3D Mode A وواجهة Mode B وتصدير GLB | Software verified | [#20](https://github.com/YousefMO17/ATHAR/pull/20), `73888ce` |

الـ PRs اللي قبلهم (#6 لـ #11: ATH-105 و201 و103 و401 و301 و303) اتعملهم merge برضه في نفس اليوم. كل PR اتعمله merge commit عادي (من غير squash ولا rebase)، والفروع ماتمسحتش، وماحصلش أي force-push.

---

## 3. نتايج الاختبارات (كلها اتشغلت فعلًا)

| التشغيل | النتيجة |
|---|---|
| السويت الكامل على `feat/ATH-404-3d-view` بعد كل الـ merges، وفيه 17 اختبار متصفح (Chrome) | **337 passed**، وwarning واحد (deprecation في httpx/starlette) |
| vitest للداشبورد | 26 passed |
| `tsc` و`npm run build` | نضاف |
| اختبار المتصفح بتاع LOCAL autonomy، اتكرر 5 مرات بعد الإصلاح | 5 من 5 (قبل الإصلاح وقع مرة من 5) |
| تكرار اختبارات الاستكشاف (apartment وnarrow) 4 مرات | 4 من 4 |
| السويت الكامل تاني بعد إصلاح اختبارين flaky (قبل الـ merge مباشرة) | **337 passed** |
| CI على #18 لـ #20 بعد الإصلاح | ناجح على Windows وUbuntu |
| CI على `main` بعد الـ merge (commit `73888ce`) | **ناجح** على Windows وUbuntu (GitHub Actions run 50388552108) |

**اختبارات المتصفح بتغطي:**
- autonomy في UNKNOWN لحد COMPLETED؛
- تغيير الوصلة من HIGH لـ LOW من الداشبورد؛
- صفحة History والـ Export؛
- الـ 3D والـ GLB؛
- إن الـ History فاضل بعد restart (اختبار API بيقفل Core ويفتحه تاني).

---

## 4. صور فعلية من التطبيق

> كلها من نسخة ATHAR شغالة عندي على port 8791 (محاكاة).

**Exploration، والاتنين بيستكشفوا في UNKNOWN (سفروت عدّى من ممر عرضه 0.45 م):**
![cooperating](../screenshots/ath-502/unknown-narrow-passage-cooperating.jpg)

**قرارات جعفر والتقييم (جعفر لوحده 53.9%، سفروت لوحده 95.9%، الاتنين مع بعض 100%، وصفر خلايا غلط):**
![decisions](../screenshots/ath-502/decisions-and-evaluation.jpg)

**الملاحظات الدلالية قبل مراجعة المشغّل:**
![semantic](../screenshots/ath-402/semantic-observations-before-review.jpg)

**Adaptive Comms على HIGH، وفيها فريم JPEG حقيقي اتبعت من جعفر:**
![high](../screenshots/ath-603/adaptive-high-live-frame.jpg)

**AUTO: قرارات الـ edge engine وطوابير P0–P4:**
![auto](../screenshots/ath-603/adaptive-auto-decisions-and-queues.jpg)

**ملخص التشغيل في الـ Overview:**
![overview](../screenshots/ath-402/overview-operation-summary.jpg)

**3D Mode A لدور من Swiss Dwellings (الأبواب مفتوحة، والارتفاع estimated):**
![3d](../screenshots/ath-404/swiss-floor-12974-mode-a.jpg)

**3D للي الروبوتين اكتشفوه في الممر الضيق (الارتفاع assumed ومكتوب كده):**
![3d-discovered](../screenshots/ath-404/narrow-passage-discovered-3d.jpg)

**تقرير PDF عربي حقيقي:** [report-sample-ar.pdf](../screenshots/ath-403/report-sample-ar.pdf)، والإنجليزي: [report-sample-en.pdf](../screenshots/ath-403/report-sample-en.pdf)

---

## 5. اللي اتأكد في المحاكاة، واللي لسه محتاج عتاد

| الموضوع | اتأكد في المحاكاة | محتاج hardware علشان يتأكد |
|---|---|---|
| الاستكشاف والخرايط | نعم، بمواقع معروفة بالظبط | SLAM حقيقي وتموضع وlocalisation drift |
| الحساس (LiDAR) | ray casting بقيم مفترضة | LiDAR حقيقي بمواصفاته وبالـ noise بتاعه |
| مقاسات الروبوتين | افتراضات (0.30 / 0.12 م) | المقاسات الفعلية للشاسيه |
| قرار نشر سفروت ونقطة الالتقاء | نعم | الـ dock الميكانيكي الحقيقي |
| Perception | features اصطناعية، accuracy 0.888 على داتا اصطناعية | كاميرا حقيقية، وموديل الـ AI team (SCTNet) |
| Semantic وdurability | نعم، فوق MQTT حقيقي (Mosquitto) | لينك راديو حقيقي |
| Adaptive comms | سعة وصلة محاكاة | قياس radio حقيقي (Wi-Fi/LoRa...) |
| الإيقاف | STOP سوفتوير بس | **مفيش emergency stop فيزيائي**، والـ STOP ده مش بديل ليه |

---

## 6. الحدود المعروفة (بصراحة)

1. **مفيش SLAM:** المواقع معروفة بالظبط، والصفحات كلها مكتوب عليها كده.
2. **الـ perception على features اصطناعية مش صور.** الـ classifier بيتعلم من توزيعات أنا اخترعتها. مفيش أي ادعاء بدقة حقيقية.
3. **SCTNet حالته Deferred** لمرحلة الـ hardware integration (قرار المالك، D-62):
   - الموديل النهائي بتاع الـ AI team هيشتغل على الـ Raspberry Pi، مش على لابتوب الـ ground station، ومش هيتسطب على اللابتوب.
   - الـ classifier المحاكى فاضل بديل للـ perception في الـ software integration والمحاكاة.
   - ATHAR Command Center مش معتمد على SCTNet خالص (اختبار بيتأكد إن PyTorch وmmsegmentation مش في الـ requirements).
   - في ATH-604 اتعملت **واجهة perception مستقلة عن الموديل** (`athar-model-detections-1` وlabel maps)، وكل ملاحظة دلالية فيها `source` = simulated أو hardware. موديل الـ Pi هيدخل من نفس الواجهة من غير ما الداشبورد أو الرسايل أو التقارير يتغيروا.
   - **الـ hardware inference لسه مش verified**: مفيش أي output حقيقي من موديل اتشغّل عليها لحد دلوقتي.
4. **CubiCasa5K حالته Blocked:** التحميل (5.47 GB) وقف عند 65 MB. البديل الأساسي هو Swiss Dwellings.
5. **الكاميرا شايفة 90° لقدام بس.** علشان كده الروبوت بيلف يبص تاني على أي شخص أو خطر محتمل ماشافهوش غير مرة. ده بيقلل اللي بيفوتنا، بس مش بيضمن إن مفيش حاجة هتفوت.
6. **مقارنة raw مع semantic:**
   - من غير صور النسبة صغيرة (حوالي 1.1–1.3x)، لأن الـ "raw" نفسه features مضغوطة.
   - مع الصور، الميديا اللي اتبعتت فعلًا كانت أضعاف البايتات الدلالية في نفس التشغيل (1590 KiB فريمات قصاد 12.8 KiB semantic عند جعفر).
7. **سعات الوصلة (6/48/250 kB/s) افتراضات** للمحاكاة، مش قياس.
8. **الـ PDF محتاج Playwright وChrome** (dev dependency). من غيرهم الـ PDF بيرجع 503 ومعاه السبب، والصيغ التانية شغالة عادي.
9. **الـ 3D:** viewer بسيط بتاعي، لأن three.js مش dependency متوافق عليها. الحيطان المايلة شكلها "مدرّج" بسبب الـ grid اللي مقاسه 5 سم.
10. **غلطة اتعملت واتصلحت:** ملف الموديل المتدرب (2.6 MB) اتعمله commit بالغلط على فرع ATH-502، واتشال في الـ commit اللي بعده. بعد الـ merge بقى جزء من تاريخ `main` (مش في آخر نسخة من الملفات)، وده مش secret. **التاريخ ماتعادش كتابته، وماحصلش force-push**، زي ما طلبت.
11. **SCTNet مش متكامل (Deferred).** مفيش أي نتيجة هنا من موديل الـ AI team.
12. **مفيش أي حاجة Hardware verified.** كل النتايج محاكاة أو سوفتوير على كمبيوتر واحد. وCubiCasa5K لسه Blocked.

---

## 7. مشاكل لقيتها الاختبارات واتصلحت

| المشكلة | السبب | الإصلاح |
|---|---|---|
| سفروت ماكانش بيصحى لما جعفر يقرر لوحده | نبضة الـ wake (0.2 ث) كانت بتضيع جوه batch | الإشارة بتفضل latched لحد ما تتبعت مرة |
| جعفر لمس حيطة باب | كان بيقص الركن: بيتخطى نقط مسار لحد 0.15 م، والـ guard بيفحص نقطة واحدة | فحص كل خلية لقدام، وtolerance بقى 0.08 م |
| سفروت وقف 29,000 مرة قدام الممر | النقطة اللي بتصلّح موقعه على المسار كانت بتتشال | إعادة توسيط، وحد 20 ث ومعاه سبب |
| الرسايل الدلالية استنت 4.3 ث ورا فريم كبير | الميديا كانت بتدخّل الـ bucket في دين | P3 وP4 مايتبعتوش غير لو الرسالة كلها موجودة في الـ bucket |
| اختبار وقوف المهمة عند وقوع الوصلة فشل على Ubuntu (#18) | كان بيقارن بموقع قديم سجّله Core قبل ما الروبوت يقف | المرجع بقى telemetry جديد بعد رجوع الوصلة |
| اختبار Communication Lab في المتصفح فشل على Windows (#20) | ضغطة على الخريطة ماتسجلتش وهي بتتحرك مع الداتا الحية | يضغط تاني لو مفيش صف اتضاف (3 محاولات) |
| تقرير الـ run ماكانش بيبيّن تأكيد المشغّل اللي حصل بعد النهاية | الـ record اتقفل قبل المراجعة | المراجعة بتتحفظ في الـ record |

---

## 8. دليل اختبار القبول (Acceptance testing)

**التحضير:**
1. شغّل `Stop-ATHAR.bat` وبعدين `Start-ATHAR.bat`.
2. افتح الداشبورد.
3. لو عايز من الـ terminal: `.venv\Scripts\python -m pytest`، والمتوقع: كله passed.

**A. LOCAL autonomy في بيئة مجهولة:**
1. Simulation Lab → اختار سيناريو **Operational Rescue (Sfaroot docked)**.
2. Map Library → اختار **Narrow Passage Test**، ومعاه **LOCAL - UNKNOWN ENVIRONMENT** → Insert.
3. اعمل Run، وبعدين روح صفحة **Exploration** → Start LOCAL autonomy.
4. **المتوقع:**
   - جعفر يستكشف أوضته، ويقرر `DEPLOY_SCOUT` ومعاه السبب.
   - سفروت يعدّي الممر ويرسم الأوضة التانية.
   - الاتنين يتقابلوا عند نقطة الالتقاء، وسفروت يرجع.
   - الحالة تبقى **COMPLETED**.
   - في جدول التقييم: صفر "Free marked on a wall".
5. جرّب Abort وسفروت برّه: المفروض يرجع ويقفل والحالة تبقى ABORTED.

**B. Semantic ومراجعة المشغّل:**
1. اعمل نفس اللي فات على **Apartment A-01**.
2. هيظهر "possible person" حالته observed. اضغط **Confirm victim**.
3. **المتوقع:**
   - الكلمة تتغير لـ "confirmed victim (operator)".
   - يبان event اسمه `SEMANTIC_REVIEWED`.
   - العدد يتحدّث في الـ History.

**C. Adaptive comms:**
1. صفحة **Adaptive Comms** → اختار HIGH: هتشوف فريمات 640×480.
2. اختار LOW.
3. **المتوقع:**
   - الـ mode ينزل لوحده لحد LOW، ومع كل نزلة السبب.
   - الـ P0 max wait قريب من صفر.
   - الـ P1 تحت الثانية تقريبًا.
4. AUTO: السعة بتتغير مع الوقت، والروبوت بيتكيّف معاها.

**D. الـ History والتقارير:**
1. صفحة **History**: الـ run موجود فيها. جرّب Export CSV وJSON.
2. افتح **PDF عربي**: المفروض الاتجاه RTL، والحروف متصلة، والإحداثيات مترتبة صح.
3. اقفل ATHAR وافتحه تاني: الـ History لسه موجود.

**E. الـ 3D:**
1. صفحة **3D View** → Floor plan: الحيطان والأبواب مفتوحة، وجدول الارتفاعات بيقول basis كل حاجة.
2. Export GLB، وافتحه في أي glTF viewer.
3. بعد autonomy في UNKNOWN، جرّب "Discovered by the robots".

---

## 9. قرارات المالك (2026-12-18) وإزاي اتنفذت

| القرار | الحالة | اللي اتعمل في الكود والوثائق |
|---|---|---|
| D-27، D-30، D-36 | Accepted للمعمارية الحالية (سوفتوير ومحاكاة) | من غير تغيير |
| D-31 | Accepted | اتأكدت إنه متسق: جعفر يقدر يبعت لسفروت STOP وأوامر المهمة وأوامر دورة الحياة `SCOUT_DEPLOY`/`SCOUT_RETURN`/`SCOUT_SHUTDOWN` بس، والـ ACL بتاع الـ broker بيمنع غير كده. عمره ما يسوق سفروت يدوي |
| D-39 | **مش مقبول**، واتشال لصالح D-61 | قبل كده، في الـ sortie اليدوي، جعفر كان واقف طول الخروج. دلوقتي في **كل** sortie: جعفر حر وسفروت بيستكشف، وواقف وقت الـ deploy ومن لحظة الـ recall لحد آخر الـ docking. والـ recall مايبدأش غير وجعفر واقف (أو بيستنى `SCOUT_RECALL_WAITING`). عليه اختبار |
| D-40 | Accepted كسياسة محاكاة متحفظة | ARCHITECTURE 4.2 مكتوب فيه إن جدول السلوك هو هدف العتاد، وهيتراجع وقت الـ integration |
| D-42 | Accepted للمحاكاة بشرط | الشرط اتنفذ فعلًا: الـ shutdown مايتبعتش غير وسفروت جوه الـ bay والـ lock شغال. غير كده بيتسجل `SCOUT_SHUTDOWN_REFUSED` والحالة بتبقى MECH_FAULT. الـ events محفوظة. الـ dock contacts الحقيقية مش verified. عليه اختبار |
| D-46 | Accepted كحل مؤقت | فضلت الحاجات دي زي ما هي: الـ integrity (size + SHA-256)، والـ atomic writes، والداتا الدائمة، والفشل الصريح. نقل الملفات الكبيرة هيتراجع على العتاد |
| D-49، D-50، D-55 | Accepted **كافتراضات محاكاة مؤقتة بس** | مكتوب في كل مكان إنها مش مواصفات عتاد |
| D-62 | Accepted (توضيح المالك) | SCTNet Deferred للـ Pi، وواجهة الـ perception المستقلة اتعملت في ATH-604 |

**لسه مستني رأيك:** 22 implementation choice، وكل واحد معاه نصه الحرفي وتأثيره العملي في [IMPLEMENTATION_CHOICES_REVIEW.md](IMPLEMENTATION_CHOICES_REVIEW.md). ماعلّمتش ولا واحد منهم Accepted. والأسئلة المفتوحة من O-01 لـ O-15 لسه مفتوحة.

**ملف الموديل في التاريخ:** فاضل زي ما هو. مفيش rewrite ولا force-push.

## 10. Checkpoint: نهاية مرحلة المحاكاة (2026-12-19)

| البند | الحالة |
|---|---|
| `main` | `750279b`، فيه كل الـ PRs من #6 لـ #23 |
| CI على `main` بعد merge #22 و#23 | **ناجح** على Windows وUbuntu (GitHub Actions run 50404918066) |
| CI على `main` بعد merge التوثيق (#21) | **ناجح** (`3b28116`، run 50397708009) |
| ATH-406: قرارات المالك في الكود | اتعمله merge (#22، `13ee2f2`) |
| ATH-604: واجهة الـ perception المستقلة، contract sim-1.9 | اتعمله merge (#23، `750279b`) |
| ATH-407: تصليح أعطال لقيتها قبل القفل، ودليل القبول | PR مفتوح، مستني موافقتك |
| النسخة المحلية | على `main`، والداشبورد اتبنى، و`Start-ATHAR.bat` اتجرّب وبيشغّل آخر نسخة (`stale: false`) |
| Hardware verified | ولا حاجة |
| Blocked | CubiCasa5K |
| Deferred | SCTNet على الـ Raspberry Pi، والـ hardware inference |
| Pending (مستني مراجعتك) | 22 implementation choice ([IMPLEMENTATION_CHOICES_REVIEW.md](IMPLEMENTATION_CHOICES_REVIEW.md)) |

### الأعطال اللي لقيتها قبل القفل (ATH-407)

قبل الـ merge اتأكدت إن الـ autonomy التعاوني لسه شغال: الروبوتين بيتحركوا لوحدهم وفي نفس الوقت نحو نقطة الالتقاء. وأثناء التأكد لقيت 3 أعطال قديمة، مش جاية من #22 أو #23:

1. **جعفر بيخبط في حرف باب في حوالي نص تشغيلات الشقة** (2 من 4 على `main`).
   - السبب: الـ guard كان بيقيس المسافة بخط مستقيم، والمحاكي بيقيس بالـ chamfer. وكمان كان بيفحص نقط كل 5 سم، والروبوت بيتحرك 2.5 سم في الـ tick.
   - اختبار على 40,000 وضع لقى 11 خطوة الـ guard سمح بيها والمحاكي رفضها.
2. **سفروت بيقف 400 مرة** وهو على بعد 14 سم من نص فتحة الـ 0.45 م، وبعدها يقول إن الهدف مش ممكن.
3. **لما مهمة سفروت تفشل في الـ autonomy، محدش بيرجّعه**، والتشغيل مابيخلصش أبدًا.

**الإصلاح:**
- الـ guard بقى بيستخدم نفس مقياس المحاكي على خريطة الروبوت نفسه، وبيفحص كل خلية في الطريق.
- بعد أي وقفة، الروبوت بيروح لأقرب مكان فيه مساحة أكبر قبل ما يخطط تاني.
- لو مهمة سفروت فشلت، جعفر بيرجّعه، والتشغيل بيخلص **INCOMPLETE**، مش COMPLETED.

**النتيجة:** 6 من 6 تشغيلات COMPLETED من غير أي اصطدام، والسويت الكامل 350 passed.

دليل اختبار القبول بأسماء الصفحات والزراير الحقيقية: [ACCEPTANCE_TEST_GUIDE_AR.md](../ACCEPTANCE_TEST_GUIDE_AR.md).
