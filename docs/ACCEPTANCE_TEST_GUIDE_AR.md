# دليل اختبار القبول: ATHAR، نهاية مرحلة المحاكاة

**الحالة:** كل اللي هنا **محاكاة** على كمبيوتر واحد. ولا خطوة فيه بتختبر عتاد حقيقي.
**الأسماء:** أسماء الصفحات والزراير مكتوبة بالإنجليزي زي ما هي ظاهرة في الداشبورد بالظبط.

---

## 0. التحضير (مرة واحدة)

1. اقفل أي نسخة قديمة شغالة: دبل كليك على **`Stop-ATHAR.bat`** في `C:\Projects\Athar`.
2. افتح **ATHAR Command Center** من الأيقونة اللي على الـ Desktop، أو شغّل **`Start-ATHAR.bat`**.
   - المتوقع: الداشبورد يفتح على `http://127.0.0.1:8765`.
   - **مايظهرش** الشريط الأصفر اللي بيقول "This ATHAR instance was started before the latest update". لو ظهر، كرر الخطوة 1 و2.
3. الشريط اللي فوق فيه حالة المحاكاة (Ready / Running)، والوقت، والسرعة، وزرار **STOP ALL** الأحمر.
4. **اختياري:** شغّل الاختبارات الأوتوماتيك من PowerShell في `C:\Projects\Athar`:

```powershell
.venv\Scripts\python -m pytest
```

   المتوقع: كله `passed`. آخر تشغيل عندي (2026-12-19): 350 passed.

---

## 1. المهمة التعاونية في بيئة مجهولة (الاختبار الأساسي)

**الهدف:** جعفر يستكشف لوحده، ويقرر هو يطلّع سفروت. الاتنين يستكشفوا مع بعض، وبعدين يتقابلوا ويرجع سفروت ويقفل.

1. صفحة **Simulation Lab**، لوحة **Scenarios**: اختار **Operational Rescue: Sfaroot docked in Jaafar**، واضغط **Start new experiment**.
2. صفحة **Map Library**:
   - في القائمة اللي جنب **Search maps** اختار **LOCAL - UNKNOWN ENVIRONMENT**.
   - عند **Narrow Passage Test (synthetic)** اضغط **Insert map**. لازم المحاكاة تكون واقفة، وإلا الزرار هيبقى disabled ومكتوب "Pause the simulation to insert a map".
3. من شريط التحكم (موجود في **Overview** و **Exploration**): اضغط **Run**، واختار سرعة **2x** أو **5x**.
4. صفحة **Exploration**، لوحة **LOCAL autonomy**:
   - سيب **Jaafar may deploy Sfaroot** متعلّم.
   - اضغط **Start LOCAL autonomy**.

**المتوقع:**
- في لوحة **Jaafar's decisions** يظهر `DEPLOY_SCOUT` ومعاه السبب: "frontier … is reachable by Sfaroot's footprint and not by Jaafar's". وبعده `RENDEZVOUS_SET v1`.
- سفروت يخرج من الـ bay، ويعدّي الممر الضيق (0.45 م)، ويرسم الأوضة التانية لوحده.
- بعدها يظهر `AT_RENDEZVOUS` ثم `RECOVER_SCOUT` ثم **`COMPLETED`**.
- لوحة **Evaluation against the simulator's ground truth**:
  - الـ combined coverage قريب من 100%؛
  - **Free marked on a wall = 0**.
- علّم **Reveal ground truth (engineer)** علشان تقارن الخريطة المكتشفة بالحقيقة. ده للمهندس بس، وعمره ما بيتبعت للروبوت.
- مفيش أي event اسمه `MOTION_BLOCKED` (collision) في **Overview** تحت **Recent events**.

**نفس الاختبار على Apartment A-01 (synthetic):** المرة دي الاتنين **بيتحركوا في نفس الوقت**. جعفر يكمل استكشافه وسفروت شغال، وبعدين جعفر يقف عند نقطة الالتقاء ويستنى سفروت. المتوقع **COMPLETED** في حوالي 225 ثانية محاكاة.

**Abort:** في نص التشغيل وسفروت برّه، اضغط **Abort**. المتوقع: سفروت يرجع للـ bay ويقفل، والحالة تبقى **ABORTED**. مفيش أي حاجة بتكمل لوحدها.

---

## 2. الـ perception والملاحظات الدلالية ومراجعة المشغّل

1. كمّل على تشغيل Apartment A-01 من اختبار 1.
2. صفحة **Exploration**، لوحة **Semantic observations**.

**المتوقع:**
- عمود **Source** فيه شارة **SIMULATED** لكل ملاحظة. موديل الـ Raspberry Pi مش متركب، فمفيش أي HARDWARE.
- كل شخص بيظهر **possible person**، ومش هيبقى ضحية من غير مراجعة. الحالة `candidate` لحد ما يتشاف 3 مرات، وبعدها `observed`.
- اضغط **Confirm victim** على possible person:
  - الاسم يتغير لـ **confirmed victim (operator)**؛
  - يظهر event اسمه `SEMANTIC_REVIEWED`.
- جرّب **Reject** وبعدين **Clear**.
- السطر "Bytes, measured" بيوضح حجم الرسايل الدلالية قصاد الـ raw stream. ومكتوب جنبه إنه application-level semantic messaging، مش DeepJSCC.

---

## 3. التحكم في الوصلة (Adaptive Comms)

1. لازم تكون حاطط خريطة (اختبار 1)، والمحاكاة شغالة.
2. صفحة **Adaptive Comms**، لوحة **Simulated link capacity**: اضغط **HIGH**.
   - المتوقع: في لوحة **Jaafar: edge decisions** الـ mode يبقى **HIGH**، وتظهر صورة محاكاة 640×480 مكتوب تحتها "Simulated image (rendered from the 2D world)".
3. اضغط **LOW**.
   - المتوقع: الروبوت ينزل **لوحده** HIGH → MEDIUM → LOW، وكل نزلة مكتوب سببها في قايمة القرارات.
   - في جدول الـ classes: **P0** max wait قريب من 0.00 s، و**P1** تحت الثانية تقريبًا.
4. اضغط **AUTO**: السعة بتتغير مع الوقت، والروبوت بيتكيّف معاها.
5. اضغط **OFF** في الآخر علشان يرجع للسلوك العادي.

**ملحوظة:** السعات (6 / 48 / 250 kB/s) افتراضات محاكاة، مش قياس راديو.

---

## 4. عمليات الـ scout اليدوية (Scout Operations)

1. **Simulation Lab**: **Operational Rescue: Sfaroot docked in Jaafar**، ثم **Start new experiment**، ثم **Run**.
2. صفحة **Scout Operations**، لوحة **Sortie controls**: اضغط **Wake Sfaroot**.
   - المتوقع: المراحل Wake pulse ثم Booting ثم MQTT connect ثم Ready.
3. اضغط **Deploy**. لازم جعفر يكون واقف، وإلا الزرار هيقول "Jaafar must be stationary (interlock I-2)".
4. سفروت برّه (COOPERATING): **جعفر يقدر يتحرك** (D-61). جرّب حرّكه من **Mission Control**.
5. وجعفر بيتحرك، اضغط **Recall to Jaafar**.
   - المتوقع: الزرار يرفض ومعاه السبب "Jaafar must be stationary…".
   - وقّف جعفر، واضغط تاني: سفروت يرجع للـ bay مكان ما جعفر واقف.
6. المتوقع في الآخر: الحالة تمشي SECURED ثم SYNCING ثم POWERING_DOWN ثم DOCKED_OFF، ولوحة **Lifecycle events** تبيّن كل خطوة.

**سيناريوهات الأعطال** (من **Simulation Lab**):
- **Operational Rescue: scout fails to boot**: المتوقع SORTIE_ABORTED، وسفروت يفضل مقفول في الـ bay.
- **Operational Rescue: docking not confirmed**: المتوقع MECH_FAULT، **من غير shutdown**. مفيش shutdown غير وسفروت جوه الـ bay والـ lock شغال (D-42).

---

## 5. الوصلة لما تقع (Network Fault Testing)

1. شغّل مهمة لسفروت. مثلًا من **Communication Lab**، تحت **Jaafar assigns Sfaroot** في وضع **Map-based**: اضغط على الخريطة 3 مرات، وبعدين **Assign … waypoints through Jaafar**.
2. صفحة **Network Fault Testing**، لوحة **Sfaroot (R02) client**: اضغط **Cut link** وأكّد.
   - المتوقع: المهمة تبقى PAUSED، وسفروت يقف (D-30/D-40).
3. اضغط **Restore link**.
   - المتوقع: المهمة **تفضل PAUSED** ومش بتكمل لوحدها، والأوامر القديمة مش بتتعاد.
   - كمّل يدوي بزرار **Resume mission** في **Mission Control**.
4. الـ events اللي اتعملت وهو مقطوع بتوصل **مرة واحدة** بعد ما الوصلة ترجع، ومتعلّم عليها replayed.

---

## 6. الـ History والتقارير

1. صفحة **History**، لوحة **Exploration History**: كل تشغيل autonomy موجود.
   - جرّب **Export CSV** و **Export JSON** لكل جدول.
2. عمود **Report**: افتح **PDF عربي**.
   - المتوقع: اتجاه RTL، وحروف عربي متصلة، والإحداثيات مترتبة صح.
   - لو التشغيل ماكملش: أول سطر "تقرير جزئي" ومعاه السبب.
   - جدول الملاحظات الدلالية فيه عمود **المصدر = محاكاة**.
3. اقفل ATHAR بـ `Stop-ATHAR.bat` وافتحه تاني: الـ History لسه موجود.

---

## 7. الـ 3D

1. صفحة **3D View** وفيه خريطة متحطّة: اضغط **Floor plan**.
   - المتوقع: الحيطان مرفوعة، والأبواب مفتوحة.
   - جدول الارتفاعات فيه **Basis** لكل جزء (estimated أو assumed).
2. بعد تشغيل autonomy في UNKNOWN: اضغط **Discovered by the robots**. المتوقع: اللي الروبوتين شافوه بس.
3. اضغط **Export GLB**، وافتح الملف في أي glTF viewer.

---

## 8. الأمان والتحكم

- **STOP ALL** (الشريط اللي فوق): الاتنين يقفوا، والمهمات تبقى PAUSED، ومفيش حاجة تكمل لوحدها.
  - ده **STOP سوفتوير** ومش emergency stop فيزيائي.
- صفحة **MQTT Broker**: الـ broker بتاع ATHAR شغال على 127.0.0.1 بس (local-only).
- صفحة **Modes and Settings**: **Hybrid** و**Hardware** مكتوب عليهم **Not implemented**، وزرارهم **Unavailable**. ده متعمد: مفيش عتاد.

---

## 9. خرايط Swiss Dwellings (بعد إصلاحات 2026-12-19)

خطوات إعادة الاختبار على الدورين 43378 و43314 بالوضعين، والنتيجة المتوقعة لكل خطوة: [ACCEPTANCE_DEFECTS_2026-12-19_AR.md](reports/ACCEPTANCE_DEFECTS_2026-12-19_AR.md)، القسم 5.

---

## اللي ماينفعش تختبره في المرحلة دي

| البند | الحالة |
|---|---|
| موديل الـ AI على الـ Raspberry Pi (SCTNet) | **Deferred** لمرحلة الـ hardware integration. واجهته جاهزة (`athar-model-detections-1`) |
| الكاميرا والـ LiDAR والـ dock contacts والراديو الحقيقيين | مش متاحين. كلهم افتراضات محاكاة (D-49، D-50، D-55، D-57) |
| SLAM والتموضع | مش متنفذين. المحاكاة بتستخدم مواقع معروفة بالظبط |
| CubiCasa5K | **Blocked**، والبديل هو Swiss Dwellings |
