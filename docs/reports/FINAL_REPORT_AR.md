# تقرير هندسي نهائي: ATHAR، مرحلة المحاكاة والسوفتوير

**التاريخ:** 2026-12-18 (اتحدّث بعد الـ merge على `main`)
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
- **الـ merge:** الـ PRs من #6 لـ #20 اتعملهم merge على `main` بموافقة المالك، و`main` دلوقتي عند `73888ce`.
- **الـ CI:** كل PR عدّى على Windows وUbuntu قبل الـ merge بتاعه. CI على `main` بعد الـ merge: **ناجح** على Windows وUbuntu (GitHub Actions run 50388552108).
- **الـ merge وافق على الكود بس، مش على القرارات.** القرارات المستنية موافقة في [PENDING_DECISIONS.md](PENDING_DECISIONS.md).

---

## 2. الـ Tasks اللي اتعملت

| Task | المحتوى | الحالة | PR و merge commit |
|---|---|---|---|
| ATH-501 | بيئات metric، ونافيجيشن بيحسب حجم الروبوت، وMap Library | Simulation verified | [#12](https://github.com/YousefMO17/ATHAR/pull/12), `54cf9c3` |
| ATH-503 | خرايط Swiss Dwellings (20 دور حقيقي القياس) | Software verified (الداتا برّه Git) | [#13](https://github.com/YousefMO17/ATHAR/pull/13), `a16cd8b` |
| ATH-502 | Exploration وLOCAL autonomy ونقطة الالتقاء | Simulation verified | [#14](https://github.com/YousefMO17/ATHAR/pull/14), `4de8247` |
| ATH-601 | كاميرا محاكاة وclassifier وواجهة `ai_interfaces/` | Simulation verified؛ وSCTNet **Blocked** | [#15](https://github.com/YousefMO17/ATHAR/pull/15), `868c6e6` |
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
3. **SCTNet حالته Blocked**، لسببين:
   - الـ simulator مابيطلعش صور RGB يقدر يشتغل عليها.
   - الـ environment المعزول (PyTorch + mmsegmentation) مش متسطب.
   الـ adapter بيقول كده وعمره ما بيجاوب بداله.
4. **CubiCasa5K حالته Blocked:** التحميل (5.47 GB) وقف عند 65 MB. البديل الأساسي هو Swiss Dwellings.
5. **الكاميرا شايفة 90° لقدام بس.** علشان كده الروبوت بيلف يبص تاني على أي شخص أو خطر محتمل ماشافهوش غير مرة. ده بيقلل اللي بيفوتنا، بس مش بيضمن إن مفيش حاجة هتفوت.
6. **مقارنة raw مع semantic:**
   - من غير صور النسبة صغيرة (حوالي 1.1–1.3x)، لأن الـ "raw" نفسه features مضغوطة.
   - مع الصور، الميديا اللي اتبعتت فعلًا كانت أضعاف البايتات الدلالية في نفس التشغيل (1590 KiB فريمات قصاد 12.8 KiB semantic عند جعفر).
7. **سعات الوصلة (6/48/250 kB/s) افتراضات** للمحاكاة، مش قياس.
8. **الـ PDF محتاج Playwright وChrome** (dev dependency). من غيرهم الـ PDF بيرجع 503 ومعاه السبب، والصيغ التانية شغالة عادي.
9. **الـ 3D:** viewer بسيط بتاعي، لأن three.js مش dependency متوافق عليها. الحيطان المايلة شكلها "مدرّج" بسبب الـ grid اللي مقاسه 5 سم.
10. **غلطة اتعملت واتصلحت:** ملف الموديل المتدرب (2.6 MB) اتعمله commit بالغلط على فرع ATH-502، واتشال في الـ commit اللي بعده. بعد الـ merge بقى جزء من تاريخ `main` (مش في آخر نسخة من الملفات)، وده مش secret. **التاريخ ماتعادش كتابته، وماحصلش force-push**، زي ما طلبت.
11. **SCTNet لسه Blocked ومش متكامل.** مفيش أي نتيجة هنا من موديل الـ AI team.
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

## 9. محتاج قرارك

1. **القرارات:** الـ merge ماوافقش على أي قرار. القائمة كاملة بالنص الحرفي في [PENDING_DECISIONS.md](PENDING_DECISIONS.md):
   - **8 Proposed** محتاجين رأيك: D-27، D-30، D-31، D-36، D-39، D-40، D-42، D-46.
   - **3 Assumptions** هتتغير بقيم مقاسة لما العتاد ييجي: D-49، D-50، D-55.
   - **22 implementation choice** قابلين للرجوع فيهم، ومستنيين تأكيدك: D-24، D-25، D-28، D-32 لـ D-35، D-37، D-38، D-41، D-43، D-47، D-48، D-51 لـ D-54، D-56 لـ D-60.
2. **الأسئلة المفتوحة O-01 لـ O-15** (العتاد، مكان الـ mapping، مخرجات الـ AI team، قواعد المسابقة) لسه مفتوحة في `docs/DECISIONS.md`.
3. **هل توافق تضيف three.js؟** (اختياري، viewer أحسن) **وهل نجهّز environment معزول لـ SCTNet؟** (تحميل كبير، ومحتاج صور).
4. **ملف الموديل في التاريخ:** فاضل زي ما هو. مش هيتعمل rewrite ولا force-push.
