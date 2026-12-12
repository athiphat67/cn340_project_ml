# คู่มือทำความเข้าใจงาน Data Engineer และระบบทำนายหุ้นของทีม

จัดทำวันที่ 14 พฤศจิกายน 2026 · เวลาอ้างอิง Asia/Bangkok

เอกสารนี้อธิบายงานตั้งแต่การสร้าง dataset ให้เพื่อนฝึกโมเดล จนถึงการนำโมเดลมาใช้ทำนายบนเครื่อง เก็บผล และประเมินผลจริง จุดประสงค์คือให้ Data Engineer เข้าใจสิ่งที่ทีมสร้าง เหตุผลของการเปลี่ยนแผน ปัญหาที่พบ และขอบเขตของสิ่งที่กล่าวอ้างได้ เพื่อนำไปเล่าต่อและทำสไลด์

เนื้อหาอ้างอิงโค้ดและเอกสารใน working tree ณ วันที่จัดทำ รวมถึง repo ข้างกัน `CN340_stock_data_validate` เอกสารนี้ไม่ได้เป็นการรันทดสอบระบบใหม่ ตัวเลขที่อ้างจากการตรวจรับเดิมจะระบุแหล่งและวันที่ ส่วนตัวอย่างเพื่ออธิบายจะระบุว่าเป็นข้อมูลสมมติ ไม่ใช้ผล Task 3 v1–v3 ที่อยู่ภายใต้ embargo

## วิธีอ่าน

| ต้องการเข้าใจอะไร | อ่านส่วนใด |
|---|---|
| ภาพรวมงานของตัวเองและเหตุผลที่ปรับระบบ | 1–3 |
| Dataset หลักสร้างอย่างไร มีข้อมูลอะไร และเชื่อถือได้แค่ไหน | 4–6 |
| ข้อมูลถูกจัดส่งให้แต่ละโมเดลอย่างไร | 7–9 |
| Readiness, cutoff และข้อกำหนดที่เคยทำให้ติดขัด | 10 |
| ปัญหาหลายวันและวิธีที่ทีมจัดการ | 11 |
| Actual, baseline, metrics และหลักฐานย้อนหลัง | 12–13 |
| ข้อจำกัดที่ควรพูดให้ชัด และไฟล์หลักที่ควรรู้จัก | 14–15 |
| แปลงเนื้อหาเป็นสไลด์ | 16 |

ศัพท์ที่ใช้บ่อย: **M1** คือแท่งหนึ่งนาที, **D1** คือข้อมูลรายวัน, **observed** คือแท่งที่ source ส่งมา, **imputed** คือแถวที่เติมตาม policy, **slot** คือวัน × รอบ × task × หุ้นหนึ่งช่อง, **snapshot** คือชุดข้อมูลที่คัดให้การทำนายครั้งหนึ่ง, **candidate** คือผลที่ผู้ใช้เลือกไปประเมิน, **actual** คือค่าจริงตามนิยาม target

## 1. งานของ Data Engineer ในโครงการนี้

จากแนวคิดที่ผู้รับผิดชอบอธิบาย ระบบตั้งใจให้ทีมใช้เอง เพื่อนรับผิดชอบสร้างโมเดล ส่วน Data Engineer ต้องทำให้โมเดลเหล่านั้นรับข้อมูลและคำนวณผลได้จริง งานจึงต่อเนื่องกันสองฝั่ง: สร้างข้อมูลสำหรับฝึก และเตรียมข้อมูลสำหรับใช้งานโมเดลที่ส่งกลับมา

```mermaid
flowchart LR
    A["หาและตรวจข้อมูลย้อนหลัง"] --> B["สร้าง master dataset"]
    B --> C["เพื่อนสร้าง features และฝึกโมเดล"]
    C --> D["ส่ง model bundle และ contract"]
    D --> E["Data Engineer หา input และสร้าง adapter"]
    E --> F["ทำนายและบันทึกผล"]
    F --> G["จับคู่ actual และประเมินผล"]
    G --> H["แสดงผลและอธิบายข้อจำกัด"]
```

| หน้าที่ | สิ่งที่ทำจริง | สิ่งที่ต้องเข้าใจเพื่ออธิบายงาน |
|---|---|---|
| สร้าง dataset | Parse, ตรวจคุณภาพ, จัดเวลา/session, เติมแท่งตาม policy, export และเก็บหลักฐาน | แถวหนึ่งหมายถึงอะไร สิ่งใดเป็นราคาจริงจาก source หรือค่าทดแทน |
| รับ model handoff | อ่าน target, schema, lookback, features, cutoff, preprocessing, weights และ fallback | โมเดลที่โหลดได้อาจยังไม่มี input ที่ใช้คำนวณได้ |
| จัดหา input | หา MT5, Yahoo, daily, peers และ XD ตามรุ่นโมเดล | ข้อมูลที่มีอยู่ตรงกับความหมายที่โมเดลต้องการหรือไม่ |
| เชื่อมโมเดล | สร้าง adapter แปลง schema/type/time และเรียก feature code ที่ส่งมอบ | แปลงรูปแบบได้โดยต้องรักษาความหมายและ preprocessing ที่สัมพันธ์กับ weights |
| ควบคุมการทำนาย | เลือกวัน/รอบ, fetch, ตรวจข้อมูล, predict, บันทึกและเลือกผล | แยกเวลาของตลาด เวลารับข้อมูล และเวลาสร้างผล |
| ประเมินและส่งต่อ | ตาม actual, จับคู่ baseline, คำนวณ metrics, sync ไปหน้า review | คะแนนอธิบายตัวอย่างกลุ่มไหน และมีหลักฐานส่วนใดขาด |

ความสำเร็จจึงมีทั้งความถูกต้องของข้อมูลและความสำเร็จในการเชื่อมระบบ คะแนนโมเดลเป็นอีกมิติหนึ่งที่ต้องวัดจาก prediction กับ actual ไม่ใช่จากจำนวนขั้นตอนหรือจำนวน tests ที่ผ่าน

## 2. แนวคิดเดิม เปลี่ยนอะไร และเพราะอะไร

ตารางนี้สรุปทิศทางจากเจตนาของผู้รับผิดชอบและเอกสาร handoff ไม่อ้างว่าระบบอัตโนมัติทุกส่วนเคยใช้งานสำเร็จครบเส้นทาง คำว่า **Workbench** ในเอกสารนี้หมายถึงหน้าควบคุมงานบนเครื่อง ชื่อ `one_click` ยังคงปรากฏในโค้ดเก่า แต่ไม่ใช้เป็นชื่อหลักของระบบที่นำเสนอ

| ประเด็น | แนวคิดช่วงแรก: ระบบที่ deploy | ช่วงกลาง: Workbench ควบคุมงาน | วิธีใช้งานที่มุ่งไปสู่ Local workflow |
|---|---|---|---|
| ภาพที่ต้องการ | เก็บข้อมูล ทำนาย ส่งผล และแสดงผลผ่านระบบที่เผยแพร่ | รวมคำสั่งหลายขั้นให้เริ่มจากหน้าควบคุม | เปิดระบบเมื่อใช้ แล้วควบคุม Fetch/Predict บนเครื่อง |
| ที่ทำ inference | ต้องประสาน runtime, collector และช่องทางส่งผล | Backend บนเครื่องเรียก pipeline เดิมผ่าน job | Backend บนเครื่องอ่านข้อมูลที่เก็บและเรียก adapter |
| เวลาทำงาน | ผูกกับหน้าต่างเวลาและ deadline ของ LIVE | มีการรอเวลา refresh/inference และติดตามหลายสถานะ | Local รันได้ตาม input ที่มี พร้อมบันทึกว่า early, late หรือ retrospective |
| ข้อมูลไม่ครบ | เงื่อนไขบางชั้นปฏิเสธก่อนถึงโมเดล | เริ่มมี diagnostics และ fallback แต่ยังมี gates ซ้อนกัน | ให้แต่ละ slot ใช้เส้นทางที่โมเดลรองรับ หรือบันทึกเหตุผลเฉพาะช่อง |
| การเก็บผล | การส่งเข้า canonical LIVE เป็นเงื่อนไขสำคัญ | มี local store และ outbox แต่การส่งยังมีข้อกำหนด | เก็บผล local ก่อน เลือก candidate และ sync เป็นคนละขั้น |
| บทบาทเว็บที่เผยแพร่ | คาดหวังเป็นส่วนของระบบทำงานครบวงจร | หน้าควบคุม local เป็นจุดเริ่มงาน | หน้าเผยแพร่เป็น read-only review ของผลที่ sync แล้ว |
| บทเรียน | งาน deploy ไม่ได้ทำให้ input และ model interface พร้อมโดยอัตโนมัติ | การกดเริ่มงานครั้งเดียวต้องประสาน failure/timing/storage จำนวนมาก | ทำเส้นทางหลักให้ผู้ใช้เข้าใจและตรวจผลแต่ละขั้นได้ |

```mermaid
flowchart TB
    subgraph OLD["แนวคิดที่ต้องประสานหลายระบบ"]
        A["Collector และข้อมูลตามเวลา"] --> B["Readiness และ LIVE runtime"]
        B --> C["ส่งและยืนยันผลก่อน deadline"]
        C --> D["Dashboard"]
    end
    subgraph LOCAL["การใช้งานที่แยกหน้าที่ชัดขึ้น"]
        E["ผู้ใช้ Fetch บน local"] --> F["ตรวจ input และ Predict"]
        F --> G["เก็บผล local และเลือก candidate"]
        G --> H["Actual และ Metrics"]
        G --> I["Sync ประวัติ"]
        H --> I
        I --> J["เว็บสำหรับ review"]
    end
```

สิ่งที่ผู้รับผิดชอบมองว่าใกล้ perfectionist เกินไป คือการพยายามปิดข้อกำหนดหลายเรื่องพร้อมกันก่อนใช้งานเส้นทางหลัก เอกสารและโค้ดยืนยันได้ว่ามี timing, source, persistence, recovery และ delivery gates หลายชั้น แต่ไม่สามารถพิสูจน์จากโค้ดว่าปัญหาทั้งหมดเกิดจาก prompt หรือ AI เพียงอย่างเดียว ยังมี provider limitations และ integration bugs ที่ระบุได้โดยตรง

แหล่งประกอบ: [Workbench baseline](WB0_WORKBENCH_HANDOFF.md), [ประวัติการเชื่อม LIVE](WB5_DEVELOPMENT_HANDOFF.md), [Local-first final spec](LOCAL_FIRST_PREDICTION_FINAL_SPEC.md), [Review dashboard handoff](REVIEW_DASHBOARD_DEPLOY_HANDOFF.md)

## 3. แผนที่ข้อมูล: master ย้อนหลัง กับ input สำหรับทำนาย

**Master dataset เป็นฐานข้อมูลตลาดสำหรับส่งต่อ ไม่ได้เป็นตารางที่รวม input ของทุกโมเดลเสร็จแล้ว** เมื่อเพื่อนเลือกใช้ข้อมูลภายนอกหรือ feature เพิ่ม Data Engineer ต้องจัดหาและเชื่อมข้อมูลเพิ่มตาม model contract

| ชุดข้อมูล | หน้าที่ | สิ่งที่ไม่ควรสับสน |
|---|---|---|
| Master M1 ย้อนหลังจาก repo validate | ส่ง OHLCV ที่จัดเวลา/session และมี quality/lineage ให้ทีมสร้าง features/targets | ไม่ได้รวม Nikkei, HSI, XD และ fitted preprocessing ทุกโมเดล |
| MT5 M1/D1 ที่ fetch มาใช้บน local | ประวัติและข้อมูลล่าสุดสำหรับ runtime รวมถึงการตรวจรายวัน | Predict ปัจจุบันไม่ได้เปิดไฟล์ master ย้อนหลังทุกครั้งโดยอัตโนมัติ |
| Yahoo external daily | Context ของตลาดต่างประเทศ ดัชนี ETF และค่าเงินตามโมเดล | ชื่อ feature ที่เหมือนกันไม่ได้พิสูจน์ว่าค่าจาก provider ต่างกันตรงกัน |
| XD ledger/evidence | เงินปันผล วัน XD และหลักฐานการตรวจช่วงวันที่ | ไม่มีแถวใน ledger อาจหมายถึงยังไม่ได้ตรวจ |
| SET Smart daily reference ใน repo validate | ตรวจเทียบรายวัน และเก็บ source-specific daily fields | ชุดที่ตรวจพบเป็น adjusted และ volume หน่วย k.Shares |
| SET web historical daily ใน runtime | Official close สำหรับ final afternoon actual และหลักฐานที่เกี่ยวข้อง | เป็นคนละชุด/price basis กับ SET Smart adjusted workbook |
| Prediction/actual/baseline records | เก็บผลและหลักฐานเพื่อประเมินภายหลัง | ราคาที่ตามเก็บหลังทำนายใช้ประเมินได้ตามนิยาม แต่ห้ามอ้างว่าโมเดลเห็นตั้งแต่ก่อน cutoff |

```mermaid
flowchart LR
    A["Raw MT5 export ย้อนหลัง"] --> B["Master M1 ใน repo validate"]
    B --> C["Features / training ของเพื่อน"]
    C --> D["Frozen model bundle"]
    E["Pi MT5 fetch M1 และ D1"] --> F["Local input storage"]
    G["Yahoo / XD evidence"] --> F
    F --> H["Snapshot และ adapter"]
    D --> H
    H --> I["Prediction"]
    J["Observed target bars / SET close"] --> K["Actual และ evaluation"]
    I --> K
```

Task ที่ active ในระบบรอบเช้า/บ่ายคือ Task 2 และ Task 3 ส่วน Task 1 คู่/คี่เก็บเป็นงาน coursework เก่า ไม่ควรวาดเป็น runtime ปัจจุบัน แม้ README เก่าบางแห่งยังอธิบาย target และเวลารุ่นก่อน

## 4. Dataset หลัก: แนวคิดและการเปลี่ยนรุ่น

### 4.1 Source of truth ของ master ปัจจุบัน

ชุดที่ตรวจพบคือ `master-1m-20261106` จาก batch `MT5-20261106` ใช้ policy `set-m1-fill-v1` โค้ดสร้างหลักอยู่ที่ [build_master_1m.py](../../CN340_stock_data_validate/src/build_master_1m.py) และผลของ build อยู่ที่ [README ของ master](../../CN340_stock_data_validate/data/processed/master-1m-20261106/README.md)

| เรื่อง | Flow รุ่นเก่าที่พบในเอกสาร | Flow M1 ปัจจุบัน |
|---|---|---|
| Timeframe | เคยมี M10 และ release M1/M5 | Raw M1 → preprocessed M1 → master M1 |
| Aggregation | Legacy builder สร้าง M5 จาก M1 | Builder ปัจจุบันไม่สร้าง M5/M10 |
| Missing bars | เอกสาร pipeline รุ่นเก่าอธิบายการรายงาน gap โดยไม่เติม | เติมใน session grid ด้วย previous observed close พร้อม flags |
| ขอบเขตเวลา | Legacy มี broad window 09:30–16:40 | ส่งออกแท่งเริ่ม `[10:00,16:30)` |
| ผลส่งต่อ | ข้อมูลและรายงานของ release เดิม | M1, manifest, daily quality summary และ README ตาม build จริง |

**จุดที่ต้องระวังเวลาอ่านเอกสาร:** [data_engineering_pipeline.md รุ่นเดิม](../../CN340_stock_data_validate/docs/data_engineering_pipeline.md) ยังมีเนื้อหา M1/M5/M10 และนโยบายไม่เติมแท่ง จึงใช้ศึกษาประวัติและ validation ได้ แต่คำอธิบาย master ปัจจุบันต้องยึด [README ปัจจุบัน](../../CN340_stock_data_validate/README.md), [preprocessing plan](../../CN340_stock_data_validate/docs/PREPROCESSING_PLAN.md) และ builder รุ่น M1

ข้อจำกัดตั้งแต่เริ่มโครงการไม่ได้มีเพียงแท่งขาด แต่รวมถึงความยาวประวัติ ความถี่ และ price basis ของข้อมูลที่หาได้ด้วย:

| ช่วง/แนวคิด | ข้อมูลที่ต้องการ | ข้อจำกัดที่พบในเอกสารช่วงนั้น | วิธีจัดการของทีมและผลต่อความเข้าใจ |
|---|---|---|---|
| Daily master รุ่นแรก | ประวัติยาวของ ADVANC/KBANK สำหรับสร้างฐานทดลอง | มี Yahoo daily แต่คุณภาพบางแถวและ corporate-action evidence ยังมีข้อจำกัด | เก็บ raw/lineage และใช้ exclusion policy ของ release นั้น; ไม่อ้างว่าใช้ imputation แบบ master M1 ปัจจุบัน |
| Daily hybrid v1.1 | ข้อมูลรายวันทางการร่วมกับประวัติย้อนหลังเดิม | SETSMART package ที่ใช้ในตอนนั้นย้อนข้อมูลไม่ถึงต้นช่วงสิบปี | แผนอนุมัติ 29 ส.ค. ให้ SETSMART ตั้งแต่ 2021 และ Yahoo backfill ช่วง 2016–2020; เป็น policy ของ daily release นั้น |
| ต้องการ intraday | รู้พฤติกรรมก่อน cutoff ไม่ใช่แค่ OHLC ทั้งวัน | Daily workbook ให้ข้อมูลภายในวันระดับนาทีไม่ได้ | ใช้ MT5 intraday และใช้ daily reference ตรวจเทียบในระดับที่มีข้อมูลร่วมกัน |
| เพิ่ม peers และเปลี่ยนมาใช้ M1 | ประวัติและแกนเวลาที่โมเดลแต่ละตัวใช้ได้ | หุ้นแต่ละตัวเริ่มมีข้อมูลคนละวัน และมี missing minutes | แยก coverage ต่อ symbol แล้วสร้าง M1 grid พร้อม imputation flags ตามรุ่น |
| นำโมเดลมาใช้งานจริง | ข้อมูลที่พร้อมก่อน cutoff รวม external features | การมี historical master ไม่ได้รับประกัน current feed, Nikkei/HSI, XD หรือ futures ที่ตรง contract | เพิ่มการจัดหา input และ adapter ตามโมเดล ไม่ใช้ master เดียวแทนทุกอย่าง |

Daily hybrid ใน repo หลัก กับ SET Smart adjusted workbook ใน repo validate เป็นคนละ artifact ห้ามนำ policy หรือผลตรวจของชุดหนึ่งไปยืนยันอีกชุดอัตโนมัติ ประวัติการเลือก daily source อ่านได้ที่ [SETSMART source evaluation](../data/docs/SETSMART_SOURCE_EVALUATION.md) ซึ่งเป็นเอกสารภายในทีม รายงานนี้ใช้เฉพาะแนวคิดและข้อจำกัดด้าน coverage ไม่คัดลอกข้อมูลเปรียบเทียบราคาที่จำกัดการเผยแพร่

### 4.2 ทำไมเริ่ม 10:00 และจบแท่งที่ 16:30

ทีมระบุว่า broker มักมีแท่งขาดก่อน 10:00 หากเติมช่วงต้นที่ยาว จะได้แท่ง flat จำนวนมากซึ่งสะท้อนการเติมมากกว่าการเคลื่อนไหวที่สังเกตได้ จึงตัดแถวก่อน 10:00 ออกจากชุดส่งมอบ และจบที่ 16:30 เพื่อแยก continuous-session grid ออกจาก closing-label/auction หลังจากนั้น

`timestamp` เป็นเวลาเริ่มแท่ง ส่วน `bar_end = timestamp + 1 minute` ดังนั้นแท่งสุดท้ายเริ่ม **16:29** และจบ **16:30** การเขียนว่า “ถึง 16:30” ต้องบอกว่าเป็นเวลาจบแท่ง ไม่ใช่เก็บแท่งเริ่ม 16:30

| Session grid | จำนวนแท่งเต็ม session | เหตุผล |
|---|---:|---|
| เช้า `[10:00,12:30)` | 150 | เก็บถึงแท่งเริ่ม 12:29 |
| บ่ายก่อน 25 มี.ค. 2024 `[14:30,16:30)` | 120 | รักษา session policy ย้อนหลัง |
| บ่ายตั้งแต่ 25 มี.ค. 2024 `[14:00,16:30)` | 150 | ใช้ขอบเขตหลังเปลี่ยนเวลา |
| รวมวันเต็มก่อน/หลังเปลี่ยนเวลา | 270 / 300 | ไม่เติมเวลาที่ตลาดปิดเพื่อบังคับให้ทุกวันยาวเท่ากัน |

ขอบเขตนี้เป็น policy ของ dataset โครงการ ไม่ได้หมายความว่ามีข้อมูลครบทุกช่วงการซื้อขายของตลาด และ master M1 ที่ตัดก่อน closing auction ไม่ใช่แหล่งยืนยัน official daily close ด้วยตัวเอง

### 4.3 Raw มี field อะไร

Raw MT5 เป็นไฟล์คั่นด้วย tab แม้นามสกุล `.csv` มี 9 field ตาม header นี้:

```text
<DATE>  <TIME>  <OPEN>  <HIGH>  <LOW>  <CLOSE>  <TICKVOL>  <VOL>  <SPREAD>
```

| Field | ความหมาย | การจัดการ |
|---|---|---|
| `<DATE>`, `<TIME>` | วันและเวลาเริ่มแท่งตาม export | Parse รวมเป็น datetime; ไฟล์ raw ไม่ได้บรรจุ timezone metadata |
| `<OPEN>`, `<HIGH>`, `<LOW>`, `<CLOSE>` | OHLC ที่ broker ส่งมา | Parse เป็น Decimal และตรวจขอบเขตราคา |
| `<TICKVOL>` | Tick volume จาก broker | เก็บแยกเป็น `tick_volume` |
| `<VOL>` | Volume ตาม MT5 export | เก็บเป็น `volume`; ต้องรักษาหน่วยและ source |
| `<SPREAD>` | Spread ตาม source | เก็บเดิมสำหรับ observed และใช้ค่าก่อนหน้าเป็น proxy เมื่อเติม |

Symbol ได้จากชื่อไฟล์ รูปแบบชื่อท้าย `_YYYYMMDDHHMM.csv` ให้เวลา snapshot ที่ builder ใช้ตัดแท่งที่ยังไม่ปิด การใส่ timezone ในโค้ดเป็นการตีความ raw เป็น Bangkok bar-open ตามข้อตกลงของ export นี้ ไม่ใช่การค้นพบ timezone จากตัวเลขใน CSV

## 5. Raw → preprocessing → master: โค้ดทำอะไรทีละขั้น

```mermaid
flowchart TD
    A["Raw M1 CSV ต่อ symbol"] --> B["parse_mt5_csv<br/>ตรวจ header / ตัวเลข / duplicate / OHLC / order"]
    B --> C["build_symbol<br/>อ่าน snapshot time และ hash"]
    C --> D["เลือกวันและสร้าง session_grid"]
    D --> E["เดินทีละนาทีที่ปิดแล้ว"]
    E --> F{"มีแท่งจริงหรือไม่"}
    F -->|มี| G["รักษาราคาและ volume เดิม"]
    F -->|ไม่มี แต่มี seed| H["OHLC = close ของ seed<br/>volume = tick_volume = 0"]
    F -->|ไม่มี seed| I["รายงาน unresolved ไม่ใช้อนาคตเติม"]
    G --> J["ตรวจ output และสรุปคุณภาพ"]
    H --> J
    I --> J
    J --> K["Preprocessed Parquet"]
    J --> L["Master Parquet และ CSV"]
    J --> M["Manifest / Quality summary / README"]
```

### 5.1 Parse และปฏิเสธ source ที่ผิดโครงสร้าง

`parse_mt5_csv()` ตรวจ header, parse วันเวลา/ตัวเลข, นับ duplicate row/timestamp, out-of-order และ invalid OHLC เช่น high ต่ำกว่า open หรือ close แล้วส่ง `rows` กับ `profile` กลับไปให้ builder

`build_symbol()` หยุดเมื่อ profile มี errors หรือไฟล์ว่าง แทนการเลือกแถวซ้ำหรือซ่อมราคาเงียบ ๆ ส่วน output ตรวจ key ไม่ซ้ำและ volume/tick volume ไม่ติดลบ รวมถึงตรวจ invariant ของแถวที่เติม Raw ไม่ถูกแก้

### 5.2 สร้าง grid และตัดอนาคตของ snapshot

Builder วนวันที่พบใน raw ข้าม weekend/วันหยุดตาม calendar ที่โหลด แล้วสร้าง grid ของวันนั้น ถ้าเป็นวัน snapshot จะปล่อยเฉพาะแท่งที่ปิดแล้ว เช่น snapshot label **14:16** ปล่อยได้ถึงแท่งเริ่ม **14:15** ที่จบ 14:16 ไม่ปล่อยแท่งเริ่ม 14:16 ซึ่งกำลังก่อตัว

Calendar ทางการที่ส่งมากับชุดนี้ครอบคลุมปี 2022–2026 ช่วงก่อนหน้านั้นยังมีข้อจำกัดด้านหลักฐาน calendar ตาม [calendar README](../../CN340_stock_data_validate/data/processed/calendar/README.md)

### 5.3 เติมแท่งที่หายด้วย seed จากอดีต

| สถานการณ์ | วิธีของ master builder | สิ่งที่ต้องจำ |
|---|---|---|
| มี raw ตรงนาที | เก็บ OHLCV เดิม | เป็น observed |
| ขาดหลังมีแท่งจริง | ใช้ close ของแท่งจริงล่าสุดเป็น OHLC ทั้งสี่ค่า | ไม่คัดลอก high/low/volume ทั้งแท่ง |
| ขาดหลายแท่งติดกัน | ใช้ seed จริงเดิมจนพบ observed ใหม่ | เกิดช่วง flat ตาม policy |
| 10:00 ขาด แต่มีแท่งจริงก่อน 10:00 วันเดียวกัน | ใช้แท่งก่อนหน้าเป็น seed โดยไม่ส่งแถวนั้นเข้า master | ขอบเขต seed กว้างกว่าขอบเขตแถวที่ส่งออก |
| ต้นบ่ายขาด | ใช้แท่งจริงก่อนหน้าวันเดียวกันได้ | ไม่สร้างแท่งพักกลางวัน |
| ไม่มี seed ก่อนหน้าในวันเดียวกัน | ใช้ seed จริงจากวันก่อนที่ builder เก็บไว้ได้ | ต้องเห็นเวลา seed และตรวจผลกระทบของ XD/ช่องว่างยาว |
| ยังไม่มี seed จริงเลย | นับ unresolved และไม่สร้างราคาจากแท่งอนาคต | ไม่ backward-fill |
| วันล่าสุดยังไม่ครบ | จบตาม snapshot ที่ปิดแล้ว | เป็น partial ไม่เติมไปถึงสิ้นวันในอนาคต |

แถวเติมตั้ง `volume=0`, `tick_volume=0`, ใช้ spread ล่าสุดเป็น proxy, `is_imputed=true`, `imputed_from_timestamp` ชี้แท่งจริงต้นทาง และ `raw_record_id=null` เพราะแถวเติมไม่มี raw record ของตัวเอง

### 5.4 ตัวอย่างก่อนและหลัง

ข้อมูลต่อไปนี้เป็น **ตัวอย่างสมมติ** ใช้อธิบาย logic ไม่ใช่ราคาหรือผลจริงของหุ้นในโครงการ

| เวลาเริ่ม | Raw มีหรือไม่ | Raw O / H / L / C | Raw VOL |
|---|---|---|---:|
| 10:00 | มี | 240.00 / 241.00 / 239.50 / 240.50 | 1,200 |
| 10:01 | ไม่มีแถว | — | — |
| 10:02 | มี | 240.50 / 241.00 / 240.00 / 241.00 | 800 |

| timestamp | bar_end | O / H / L / C หลัง preprocessing | volume | is_imputed | imputed_from_timestamp |
|---|---|---|---:|---|---|
| 10:00 | 10:01 | 240.00 / 241.00 / 239.50 / 240.50 | 1,200 | false | null |
| 10:01 | 10:02 | 240.50 / 240.50 / 240.50 / 240.50 | 0 | true | 10:00 |
| 10:02 | 10:03 | 240.50 / 241.00 / 240.00 / 241.00 | 800 | false | null |

สิ่งที่ได้คือแกนเวลาสม่ำเสมอขึ้น ราคาตอน 10:01 ยังคงเป็นค่าทดแทน ไม่ใช่ราคาที่กู้กลับมาจากตลาด และ volume ศูนย์ไม่ได้พิสูจน์ว่าไม่มีการซื้อขาย การเติมอาจเปลี่ยน return, volatility, range และสัดส่วน window ที่โมเดลมองว่ามีข้อมูล

### 5.5 Preprocessed กับ master ต่างกันอย่างไร

ใน builder ปัจจุบัน `main()` เรียก `build_symbol()` แล้วเขียน rows ชุดเดียวกันออกเป็น preprocessed และ master จึงไม่มี transformation เพิ่มอีกชุดระหว่างสองชั้นนี้ หน้าที่ของชั้น master คือส่งมอบข้อมูลพร้อม schema และหลักฐาน ไม่ใช่การเติมซ้ำ

| Output | ใช้ทำอะไร |
|---|---|
| `data/preprocessed/MT5-20261106/1m/*.parquet` | เก็บผล preprocessing ต่อ symbol |
| `data/processed/master-1m-20261106/1m/*.parquet` | ไฟล์หลักสำหรับ downstream |
| CSV ของ symbol เดียวกัน | สำเนาเพื่ออ่าน/ตรวจ ไม่ใช่แถวเพิ่มอีกชุด |
| `quality_summary.csv` | observed/imputed/unresolved/gap/partial ต่อ symbol/วัน |
| `manifest.json` | policy, raw/output hashes, snapshot/build time, code revision และสถานะ working tree |
| `README.md` | ขอบเขต วิธีเติม ผล build และ caveats สำหรับผู้รับข้อมูล |

แผนเดิมเคยเสนอไฟล์ `preprocess_1m.py` แต่ implementation ที่ตรวจพบรวมงานนี้ไว้ใน `build_master_1m.py` จึงควรเริ่มอ่านไฟล์ที่ทำงานจริง

## 6. Master มีคอลัมน์สำคัญอะไร และผล build บอกอะไร

### 6.1 ทั้ง 28 คอลัมน์ แบ่งตามหน้าที่

| กลุ่มเวลาและ identity | ความหมาย |
|---|---|
| `timestamp` | เวลาเริ่มแท่งพร้อม timezone |
| `bar_end` | เวลาจบแท่ง ใช้ตรวจ cutoff |
| `trade_date` | วันซื้อขายสำหรับ group/join |
| `symbol` | ชื่อหุ้นมาตรฐาน |
| `interval` | `1m` ใน release นี้ |

| กลุ่มราคาและ activity | ความหมาย |
|---|---|
| `open`, `high`, `low`, `close` | OHLC; ต้องอ่านร่วมกับ is_imputed |
| `volume` | Broker-reported VOL; แถวเติมเป็น 0 |
| `tick_volume` | Broker-reported TICKVOL; แถวเติมเป็น 0 |
| `spread` | ค่า source หรือ previous spread proxy |

| กลุ่ม source | ความหมาย |
|---|---|
| `source` | `metatrader5` ใน master; runtime ใช้ชื่อ source ของตัวเอง |
| `source_symbol` | ชื่อ symbol ของ source |
| `market` | SET |
| `currency` | THB |

| กลุ่ม session และคุณภาพ | ความหมายและขอบเขต |
|---|---|
| `session` | morning/afternoon ของ grid |
| `is_set_trading_window` | อยู่ในขอบเขตที่ builder กำหนด |
| `is_complete` | แท่งปิดแล้ว; แถวเติมก็เป็น true ได้ |
| `timezone_verified` | Flag ตาม policy/หลักฐานที่ใช้ในการ build ไม่ใช่ metadata ที่ raw ให้มาเอง |
| `session_verified` | Flag ของการจัด session ตาม policy |
| `source_timezone` | Raw ไม่มี timezone field จึงเป็น null ใน output ที่ตรวจ |
| `is_imputed` | แถวที่เติมหรือแถว observed |
| `imputed_from_timestamp` | เวลา observed seed; null สำหรับแถวจริง |

| กลุ่ม lineage | ความหมาย |
|---|---|
| `retrieved_at` | เวลา source snapshot ที่ builder อ่านจากชื่อไฟล์; ไม่ใช่ receipt ย้อนหลังต่อแท่ง |
| `raw_record_id` | ตัวตนแถวจริงที่ผูก symbol/time/hash; null เมื่อเติม |
| `raw_file` | ชื่อไฟล์ต้นทาง |
| `raw_sha256` | Hash ของไฟล์ต้นทาง |

Key ของ master คือ `(symbol, interval, timestamp)` คอลัมน์ lineage ใช้ตรวจสอบและทำซ้ำ ไม่ได้เป็น predictive features โดยอัตโนมัติ การมีทุกคอลัมน์ไม่ได้หมายความว่าแต่ละโมเดลใช้ทั้งหมด

### 6.2 ตัวเลขจาก manifest ของ batch ปัจจุบัน

ตารางนี้อ่านจาก manifest ของ release โดยตรงเมื่อจัดทำรายงาน เปอร์เซ็นต์คำนวณเป็น `imputed_rows / output_rows × 100` ไม่ได้ rebuild ข้อมูล

| Symbol | Master rows | Observed | Imputed | Imputed % | Seed ข้ามวัน (แถวเติม) |
|---|---:|---:|---:|---:|---:|
| ADVANC | 646,336 | 575,764 | 70,572 | 10.92% | 387 |
| KBANK | 647,146 | 594,599 | 52,547 | 8.12% | 388 |
| BBL | 659,836 | 558,550 | 101,286 | 15.35% | 387 |
| KKP | 621,766 | 483,063 | 138,703 | 22.31% | 388 |
| KTB | 610,156 | 568,570 | 41,586 | 6.82% | 387 |
| SCB | 315,586 | 298,906 | 16,680 | 5.29% | 0 |
| TISCO | 606,106 | 520,658 | 85,448 | 14.10% | 388 |
| TTB | 378,496 | 372,014 | 6,482 | 1.71% | 127 |

ทั้งแปด symbol มีสถานะ `PARTIAL_AS_OF` และ unresolved ที่รายงานเป็น 0 วันสุดท้ายคือ 6 พ.ย. 2026 แท่งสุดท้ายเริ่ม 14:15 สอดคล้องกับ snapshot 14:16 ตัวอย่างช่วงวันที่เริ่มต้น: ADVANC 12 เม.ย. 2017, KBANK 7 เม.ย. 2017, SCB 27 เม.ย. 2022 ดังนั้นประวัติของ peers แต่ละตัวไม่ได้ยาวเท่ากัน

**วิธีอ่านอย่างถูกต้อง:** unresolved=0 หมายถึงนาทีที่ builder ตรวจและต้องสร้างมี seed ไม่ได้แปลว่าไม่มี missing raw bars เพราะเติมไปแล้ว และไม่ได้แปลว่าไม่มีวันหายทั้งวัน

### 6.3 ข้อจำกัดที่ต้องติดไปกับ master

| สิ่งที่ตรวจพบใน implementation | ผลต่อการตีความ |
|---|---|
| Builder วนวันที่พบใน raw และข้ามวันที่ไม่มีข้อมูลใน export window | วันหายทั้งวันอาจไม่เข้า daily quality table; grid ครบของวันที่พบไม่พิสูจน์ date coverage ครบ |
| Calendar ทางการครอบคลุมเพียงบางช่วงประวัติ | ไม่กล่าวว่า calendar verified ครบตั้งแต่ 2017 |
| โหลด holiday file ไม่พบแล้วคืนชุดว่าง | การ build จบไม่เพียงพอยืนยันว่าใช้ calendar artifact สำเร็จ; ตรวจ manifest/hash ด้วย |
| Seed ข้ามวันได้ | อาจพาราคาเก่าข้าม XD หรือช่องว่างยาว; ต้องเห็น timestamp seed และสัดส่วน imputation |
| มีแถวเติมจำนวนมากในบาง symbol | ชุดข้อมูลเชื่อมต่อเวลาได้ แต่จำนวน observations จริงต่ำกว่าจำนวน master rows |
| Raw export ไม่มี timezone metadata | การ localize ต้องอาศัยข้อตกลงของ broker/export ไม่ใช่เชื่อ flag อย่างเดียว |
| มี snapshot time และ raw hash | รองรับ lineage แต่ไม่พิสูจน์ว่าในอดีตทุกแถวถูกส่งมาทัน cutoff ของวันนั้น |
| Master ไม่มี scaler, features, targets หรือ split labels สำเร็จรูป | Downstream ต้องสร้างและ fit learned preprocessing จาก train เท่านั้น |

แหล่งหลัก: [master manifest](../../CN340_stock_data_validate/data/processed/master-1m-20261106/manifest.json), [master README](../../CN340_stock_data_validate/data/processed/master-1m-20261106/README.md), [builder](../../CN340_stock_data_validate/src/build_master_1m.py)

## 7. Data Engineer จัด input ให้แต่ละ task อย่างไร

### 7.1 เริ่มจาก target ก่อนหา features

| Task / รอบปัจจุบัน | โมเดลคืนอะไร | ค่าจริงที่ใช้ประเมิน |
|---|---|---|
| Task 2 Morning | Up / Not Up และ score | Close ของแท่งที่จบ 12:30 > open ของแท่งเริ่ม 10:00 → Up; เท่ากันเป็น Not Up |
| Task 2 Afternoon | Up / Not Up และ score | Official SET daily close รวม auction > open ของแท่งบ่ายอ้างอิง → Up |
| Task 3 Morning | ราคาปิดภาคเช้า หน่วยบาท | Observed terminal-session close ที่ 12:30 |
| Task 3 Afternoon | ราคาปิดรายวัน หน่วยบาท | Official SET daily close รวม closing auction |

Task 2 บ่ายใช้ first observed M1 open ตามช่วงค้นหาที่อนุมัติ สำหรับวันที่ปัจจุบันเริ่ม 13:55 และก่อน 16:30 ไม่อ้างว่าเป็น official auction opening price และต้องมีหลักฐาน coverage ก่อนขอบเขตค้นหา ไม่เลือกแท่งโดด ๆ แล้วถือว่าเป็นแท่งแรกแน่นอน ราคาเปิดของ target ใช้สร้าง actual/reference ภายหลังได้ แต่ไม่ส่งเป็น feature ของการทำนายก่อนตลาดเปิด

### 7.2 ตารางจัดหาข้อมูลตามกลุ่มโมเดล

| กลุ่ม | Input หุ้นไทย | Input เพิ่มเติม | หน้าที่ของ Data Engineer |
|---|---|---|---|
| Task 2 Morning | ประวัติ target M1 ของ session ก่อนหน้า; handoff มี history/gap policy ของตัวเอง | SET trading calendar; ไม่ใช้ Nikkei/HSI โดยตรง | ส่ง observed bars ตาม type/time ที่ package ต้องการ รักษา feature representation และ checkpoint |
| Task 2 Afternoon / ADVANC | Observed M1 เช้าวันเป้าหมาย | SP500, NASDAQCOM ซึ่ง runtime map จาก Yahoo ^GSPC/^IXIC | จัด daily history และ receipt ให้ rolling context คำนวณได้ |
| Task 2 Afternoon / KBANK | Observed M1 เช้า และ peers BBL/KKP/KTB/TISCO ตาม package | เพิ่ม VIX จาก ^VIX | รักษา peer order, missing masks และ public-feature clock |
| Task 3 Morning | Target M1 และ derived daily history อย่างน้อย 21 วันซื้อขายตาม runtime | ^GSPC, THD, THB=X, ^N225, ^HSI และ XD evidence | ตรวจ source/history/volume, สร้าง anchor และ features; รุ่นปัจจุบันไม่ต้องใช้ S50/peers ใน morning primary |
| Task 3 Afternoon | Target M1 จนถึงเช้าวันเป้าหมายและ daily history; KBANK มี peer context | External history เช่นเดียวกับ Task 3 เช้า และ XD | ตรวจ morning anchor/coverage และส่ง features ตาม primary/fallback |

Registry query window เช่น 60/90/120 **วันปฏิทิน** ไม่ใช่จำนวน observations ที่โมเดลใช้จริง และ “มี 21 rows” ไม่เท่ากับ “ครบ 21 วันซื้อขายที่ต้องการ” ต้องอ่านทั้ง requirement ของ registry และ validation ของ adapter/package

### 7.3 Input ที่เคยเป็นปัญหา มีหน้าที่อะไร

| Input | โมเดลต้องการอะไร | ปัญหาที่พบ | วิธีจัดการและขอบเขต |
|---|---|---|---|
| Nikkei `^N225` / HSI `^HSI` | Task 3 ใช้ open วันนี้เทียบ prior close | Daily row อาจยังไม่มา หรือ open มาแต่ close ว่างจน validator ปฏิเสธทั้ง row | Bundle มีพฤติกรรมแทน missing open return ด้วย 0; ต้องระบุ substitution ไม่อ้างว่าตลาดไม่เปลี่ยน |
| XD ledger | วัน XD, dividend ต่อหุ้น และเวลาประกาศ/เวลาตรวจ | ไม่ได้มี historical complete ledger เชื่อมตั้งแต่ต้น | ใช้ scoped official evidence ตามช่วงวันที่และเวลารับ; missing ledger default กับหลักฐาน no-XD เป็นคนละกรณี |
| S50 futures | รุ่นเดิมต้องการ post-close feature `log(fut_1655/fut_1645)` ของวันก่อน | มีข้อมูลบาง contract แต่ยังไม่พิสูจน์ roll/endpoint ตรงกับ training continuous series | ใช้ fallback ที่ bundle รองรับ; v9.2 morning primary ตัด fut_post/peer_prev ออก โดยเป็นการเปลี่ยนรุ่นของโมเดล |
| US external / VIX | Public features ของ Task 2 บ่ายและ Task 3 | Task 2 ฝึกอ้าง FRED/Cboe แต่ runtime ใช้ Yahoo mapping | เก็บ source ให้ชัด; exact numeric parity ยังไม่ยืนยัน |
| Target M1/D1 | สร้าง price/volume history ของ Task 3 | Volume และ coverage ต่างกันระหว่าง providers | ใช้ประวัติ source เดียวกัน ตรวจ M1-derived daily เทียบ Pi D1 |
| Official SET close | Final actual ของบ่าย | หน้า source อาจ stale หรือวันล่าสุดยังไม่ปรากฏ | เก็บ provisional ตาม policy ที่อนุมัติและตาม official ภายหลัง; ไม่หยุด prediction เพื่อรอ actual |

การมี symbol S50 อยู่ใน provider ไม่ได้แปลว่ามี feature ที่ตรงกับ training แล้ว และ Nikkei/HSI เป็นข้อกำหนดของ Task 3 ไม่ควรถูกนำไปตั้งเป็น gate ร่วมให้ Task 2 ทุกตัว

### 7.4 ข้อมูลชื่อเหมือนกันแต่ความหมายต่างกัน

| คู่ที่ต้องแยก | เหตุผล |
|---|---|
| VOL ↔ TICKVOL | Broker ให้คนละ field; โครงการไม่ถือว่าใช้แทนกันได้ |
| MT5 volume ↔ Yahoo volume | ราคาตรงกันไม่ได้พิสูจน์ว่า volume ตรงกันหรือมีอัตราแปลงคงที่ |
| MT5 volume ↔ SET Smart Total Volume | Reference daily ที่ตรวจพบเป็น k.Shares; ต้องตรวจหน่วยก่อนเทียบ |
| Raw price ↔ adjusted price | การปรับ corporate actions ทำให้ความหมายของราคาและ returns เปลี่ยน |
| Continuous-session close ↔ official daily close | Official close รวม auction; ตัด master ที่ 16:30 แล้วใช้แทนตรง ๆ ไม่ได้ |
| วันตลาดไทย ↔ วันที่ exchange ต้นทาง | US close และเอเชีย open มี timezone/calendar ของตัวเอง |

แหล่งประกอบ: [requirements และ adapters](../src/live_fetcher/prediction/batch_e_adapters.py), [source policy](../configs/prediction_sources.json), [SET Smart reference README](../../CN340_stock_data_validate/data/processed/reference-daily/README.md), [source evidence review](P1B_SOURCE_EVIDENCE_REVIEW_2026_11_10.md)

## 8. Local prediction workflow ตั้งแต่ Fetch จนได้ผล

### 8.1 ภาพการใช้งาน กับภาพในโค้ด

```mermaid
flowchart TD
    A["ผู้ใช้เลือกวันและรอบ"] --> B["Fetch จาก Pi MT5 / Yahoo"]
    X["XD evidence ที่ตรวจและบันทึกแยก"] --> C
    B --> C["Normalize และเก็บ Local พร้อม readback"]
    C --> D["เลือก snapshot ตาม contract และ cutoff"]
    D --> R["Readiness diagnostics<br/>มีอะไร ขาดอะไร เก่าแค่ไหน"]
    D --> E["Adapter.prepare<br/>จัด schema และเตรียม feature inputs"]
    R -. "ประกอบการตัดสินใจ" .-> E
    E --> F["Feature builder และ fitted preprocessing"]
    F --> G["Adapter.predict เรียกโมเดล"]
    G --> H["Output หรือเหตุผลที่คำนวณไม่ได้"]
    H --> I["บันทึก run และแต่ละ attempt ใน Local"]
    I --> J["ผู้ใช้เลือก Candidate"]
    J --> K["จับคู่ Actual / Baseline และ Metrics"]
    I --> L["Sync ประวัติที่เลือกช่วงไว้"]
    K --> L
    L --> M["Read-only review dashboard"]
```

Readiness และ Predict ใช้ logic เตรียม input ร่วมกันได้ ภาพนี้แยกตามหน้าที่ให้อ่านง่าย ไม่ได้หมายความว่า source code ทุกโมเดลมี function แยกตามกล่องเหมือนกัน บาง feature ถูกสร้างใน `prepare()` บางส่วนใน package ที่ `predict()` เรียก

### 8.2 แต่ละขั้นรับอะไรและคืนอะไร

| ขั้น | Input | งานหลัก | Output / สิ่งที่ควรดู |
|---|---|---|---|
| Fetch | วันที่ รอบ แหล่งข้อมูล และ symbols | Pi bridge ดึง M1/D1; Yahoo ดึง external history | ข้อมูลที่ได้จริง เวลารับ สถานะ source และข้อผิดพลาด |
| Normalize/persist | Provider records | จัด source/time/units/complete flags แล้วเก็บ local | Rows ที่อ่านกลับได้ พร้อม provenance |
| Daily cross-check | Observed target M1 และ Pi D1 | First open, max high, min low, last close, sum volume แล้วเทียบ D1 | Derived daily ที่ผ่าน gate; ไม่ใช่ official SET actual |
| Snapshot | Stored revisions และ requirements ของ release | กรอง source/symbol/fields/event/receipt/ingestion แล้วเลือก revision ที่มีสิทธิ์ใช้ | Snapshot identity, hash, coverage และ rows |
| Readiness | Snapshot และ adapter requirements | ตรวจ history, fields, coverage, freshness และการเตรียม input | GOOD/DEGRADED/BLOCKED พร้อมเหตุผล; ไม่ได้วัดความแม่นยำ |
| Adapter/features | Snapshot กับ bundle | เปลี่ยน schema/types/representation และใช้ preprocessing ที่ฝึกไว้ | Features/tensor/request ที่โมเดลเข้าใจ |
| Predict | Prepared inputs | เรียก primary หรือ fallback ตาม bundle | Label/score หรือราคา พร้อม actual model/path/warnings |
| Save/select | ผลแต่ละ attempt | บันทึก local อัตโนมัติในเส้นทางปัจจุบัน; ผู้ใช้เลือก candidate แยก | ประวัติ run, output time, selection time และรุ่น |
| Evaluate/sync | Candidate, actual, baseline และ history | คำนวณบนคู่ที่ตรงกัน และส่งประวัติไปแสดง | Metrics พร้อม N/finality/evidence; sync ไม่ใช่ inference ใหม่ |

Local store เป็น PostgreSQL/PostgREST บนเครื่อง ไม่ใช่เพียงตัวแปรในหน้าจอ Named volume เก็บประวัติข้าม restart; API เป็นทางให้ Python อ่าน/เขียนข้อมูล ส่วน Pi MT5 บน Mac ใช้ bridge ไป Windows Python ผ่าน Wine ตาม setup ที่มีอยู่

เส้นทางสำคัญในโค้ดคือ `workbench._fetch_data()` → `local_data` สำหรับ fetch/persist และเมื่อ Predict จะอ่าน stored inputs ผ่าน `local_data.preview()` → `LocalProvider` → `preflight()` → `build_snapshot()` → adapter โดย Predict จาก stored-input path ไม่ได้ fetch ใหม่ทุกครั้ง

### 8.3 การสร้าง daily จาก M1 ต่างจาก master M1

`derive_mt5_daily()` ใช้ observed M1 ของ target ไม่รวม imputed และใช้ข้อมูล session ที่เก็บจริงเพื่อรวมรายวัน จากนั้นรับเฉพาะวันที่มี Pi D1 ตรงกัน โดยราคาใช้ tolerance เล็กตามโค้ดและ volume ต้องตรง ไม่ใช้จำนวนแถวเพียงอย่างเดียว

| เรื่อง | Master M1 ย้อนหลัง | Derived daily สำหรับ runtime |
|---|---|---|
| Grain | หนึ่งนาที | หนึ่ง symbol/วัน |
| Missing policy | เติม grid ตาม policy | รวม observed แล้วตรวจ D1 |
| ขอบเขต | Continuous grid จบ 16:30 | ใช้ observed sessions ที่ source เก็บสำหรับ daily aggregation |
| ใช้เพื่อ | ส่งประวัติให้สร้าง features/training | Daily features ที่เข้ากับ source ของ bundle |
| ไม่ใช่หลักฐานอะไร | ไม่ยืนยัน official close หรือ receipt ย้อนหลัง | M1/D1 ตรงกันภายใน Pi ไม่ได้พิสูจน์ parity กับ official SET ทุก field |

## 9. Feature creator และ adapter ของแต่ละโมเดล

### 9.1 Adapter ทำหน้าที่อะไร

ตัวอย่างของปัญหาที่ adapter ต้องแก้คือ master ใช้ `timestamp` เป็นเวลาเริ่มแท่ง แต่ package อาจอ่าน `bar_end`; record เก็บเวลาเป็น ISO string แต่ feature code บังคับ pandas timezone-aware datetime; ชื่อ `^GSPC` ต้อง map เป็น `SP500` ตาม schema ของ package

| ชั้น | คำถามที่ตอบ | ตัวอย่าง |
|---|---|---|
| Snapshot | ข้อมูลใดมีสิทธิ์เข้าการทำนายครั้งนี้ | ห้ามใช้ revision ที่รับหลัง cutoff |
| Adapter | ข้อมูลที่มีต้องจัดรูปให้ package อย่างไร | แปลง timestamp dtype, source names, DataFrame/CSV/request |
| Feature builder | แปลงข้อมูลเป็นตัวแปรใด | Log return, range, STFT, peer context, volume ratio |
| Fitted preprocessing | ใช้ค่าที่ฝึกไว้อย่างไร | Scaling, clipping, PCA และ normalization จาก bundle |
| Model scoring | คำนวณผลและใช้ decision rule อย่างไร | Score ≥ threshold → Up; anchor × exp(return) → ราคา |

เปลี่ยนลำดับ feature, mask หรือ scaler อาจทำให้ tensor shape ยังถูกแต่ความหมายผิด จึง reuse package ที่ส่งมอบแทนการเขียนสูตรใหม่โดยเดา

### 9.2 Task 2 Morning

ใช้ประวัติที่จบแล้วเพื่อทำนาย session เช้าของวันเป้าหมาย ไม่ต้องรอราคาหุ้นช่วงเช้าของวันนั้น Input เป็น observed target bars; package จัด bounded gap ตาม policy ของตัวเอง

เส้นทางเดิมใช้สัญญาณราคาและ STFT ซึ่งแปลงการเคลื่อนไหวตามเวลาเป็น representation ด้านความถี่ ร่วมกับ context และค่าที่ฝึกไว้ สำหรับ ADVANC เส้นทางปัจจุบันเรียก ResNet50 `close_to_close` แล้วเฉลี่ย scores ของ seeds ตาม package; หากเรียกไม่ได้ adapter รองรับกลับไปโมเดลเดิมพร้อมเหตุผล ส่วน KBANK คงเส้นทางเดิมตาม registry

```text
Observed history → เลือก session ที่เกี่ยวข้อง → สร้าง signal/context
→ train-fitted representation/normalization → model score → threshold → Up / Not Up
```

ชื่อ legacy release มีคำว่า `signed-stft-shadow` จึงต้องดู implementation/weights/actual model ประกอบ ไม่อนุมาน algorithm จากชื่ออย่างเดียว รายงานสัปดาห์ระบุการใช้ ADVANC ResNet ในผล 12–13 พ.ย.; การมี fallback ในโค้ดไม่ได้พิสูจน์ว่า fallback เกิดทุกครั้ง

### 9.3 Task 2 Afternoon

ใช้ observed M1 เช้าวันเป้าหมายและ public daily context โมเดลนี้ไม่ใช้ volume ของหุ้นไทยในการ inference ตาม package ที่ตรวจ

| ขั้น | Logic หลัก |
|---|---|
| Admit | เก็บ observed complete M1 ที่ผ่าน event และ actual receipt boundaries |
| Partial M5 | รวม observed minutes เป็น bucket 5 นาที ไม่อ้างว่าทุก bucket มีครบห้านาที |
| Signals/mask | Close log return และ log high/low range พร้อม mask ของ observations ที่รองรับ |
| Public context | Return 1/5/20 observations, volatility, age/missing และ VIX ตามหุ้น |
| Peer context ของ KBANK | Return/range/volatility/coverage ของ BBL/KKP/KTB/TISCO; missing peer ใช้ค่าตาม package |
| Transform/score | ใช้ STFT, stored normalization และ head/encoders ของ V37/V40 ตาม bundle |
| Decision | ADVANC threshold 0.50; KBANK 0.45 |

Package มี native signal `[N,2,31]` และ mask `[N,31]` ก่อน spectral transform แต่สิ่งที่สำคัญสำหรับ Data Engineer คือรักษา field order, mask และ fitted transforms ไม่จำเป็นต้องนำทุก tensor dimension ไปไว้บนสไลด์หลัก

Threshold ADVANC 0.50 เป็นค่าที่ผู้ใช้กำหนดใน release 1.0.1 ไม่ใช่ threshold ที่ชนะ validation ตามประวัติใน package จึงเทียบคะแนนเก่าที่ใช้ threshold อื่นตรง ๆ ไม่ได้ Yahoo → FRED/Cboe mapping ยังไม่พิสูจน์ numerical parity เช่นกัน

### 9.4 Task 3 เช้าและบ่าย

Task 3 คาดการณ์ log-return แล้วแปลงกลับเป็นราคา โดยมีราคา anchor ที่ต้องมีความหมายตรงกัน

```text
anchor เช้า = C_prev − D
anchor บ่าย = P
prediction_raw = anchor × exp(predicted_log_return)
prediction = ปัด prediction_raw ตาม SET tick rule ของ bundle
```

`C_prev` คือ prior daily close ตาม input path ที่รับเข้า, `D` คือเงิน XD ของวันเป้าหมาย, `P` คือราคาปิดภาคเช้า ไม่ใช้ราคา actual ปลายวันมาสร้าง anchor สำหรับการทำนายก่อนเวลานั้น

| กลุ่ม features | Main idea |
|---|---|
| ต่างประเทศ | SPX/THD/THB returns และ Nikkei/HSI open เทียบ prior close |
| ราคาวันก่อน | Overnight/intraday return, range และแรงขยับระหว่าง continuous close กับ daily close (`atc_push`) |
| Volume | Daily/morning volume เทียบ rolling history และ close-weighted volume gap |
| Calendar/XD | Monday, gap days, long break และเงิน XD ต่อ prior close |
| เช้าวันเป้าหมาย | Morning return, opening jump, last 30/60 minute returns, range และ tick direction สำหรับบ่าย |
| Peers | Context ของหุ้นกลุ่มธนาคารเฉพาะโมเดลที่เลือกใช้ |

| รุ่น/รอบ | Primary | Fallback | ขอบเขต |
|---|---|---|---|
| Morning รุ่นเดิม v9 | Primary เดิมมี fut_post ใน feature needs | `ols_atc` × 0.7 ใน log-return space | Adapter ไม่ได้เชื่อม live futures ที่ยืนยัน parity; ระบุ actual path |
| Morning v9.2 ปัจจุบัน | `huber_lite` แยกหุ้น | `ols_atc` × 0.7 | ตัด fut_post/peer_prev จาก morning primary; ยังมี XD/external inputs |
| Afternoon v9 | `hgb` pooled | `ols_small` แยกหุ้น × 0.5 | ใช้ morning anchor และ features ตาม model columns |

Fallback ต้องมี features ของตัวเอง ถ้ายังขาดจึงคำนวณไม่ได้ ส่วน missing Asian open ที่ builder แทนด้วย 0 อาจทำให้ primary ยังรันได้ จึงต้องแยก **model fallback** ออกจาก **input substitution** ไม่อ่านคำว่า primary แล้วสรุปว่า input ครบทุกตัว

### 9.5 การเติมแท่งใน master กับ runtime มีขอบเขตต่างกัน

| ทางเดิน | วิธีที่โค้ดปัจจุบันใช้ |
|---|---|
| Historical master builder | เติม grid และรองรับ seed ก่อน session/ข้ามวันตาม policy |
| Shared runtime `prepare_session_bars()` | เติมหลังพบ observed ภายใน session ที่ส่งเข้า; ไม่ seed ข้าม session และไม่สร้าง leading bars |
| Task 2 Morning adapter | ไม่สร้าง synthetic grid ก่อนส่ง; ส่ง observed ให้ package ใช้ gap policy ของตัวเอง |
| Task 2 Afternoon adapter | ใช้ observed และ mask ของ package |
| Task 3 adapter | เรียก frame ที่ materialize marked session fills ได้ และคง flags ให้ feature code |

เอกสาร parity เดิมยืนยัน observed OHLCV ในช่วงตัวอย่างที่ตรวจ แต่ไม่ได้พิสูจน์ว่า filled rows, leading gaps และทุก historical window ตรงกันทุกกรณี ความต่างของ seed ข้างต้นเป็นข้อจำกัดที่เห็นจากโค้ด ผลกระทบต่อคะแนนยังไม่ได้วัดในการจัดทำรายงานนี้ จึงไม่สรุปว่าเป็นสาเหตุของ prediction ที่ผิดรายการใด

แหล่งหลัก: [adapters](../src/live_fetcher/prediction/batch_e_adapters.py), [runtime missing bars](../src/live_fetcher/prediction/missing_bars.py), [Task 2 afternoon package](../src/live_fetcher/model_bundles/batch_e/task2_afternoon_v37_v40/README.md), [Task 3 features](../src/live_fetcher/model_bundles/batch_e/task3_v9/v9_features.py), [training/inference baseline](M1_TRAINING_INFERENCE_BASELINE.md)

## 10. Readiness, contract และ cutoff: อะไรควรหยุด อะไรควรแจ้ง

### 10.1 แยกกฎตามหน้าที่

| ชนิดของกฎ | ตัวอย่าง | ผลที่เหมาะสมใน flow ปัจจุบัน |
|---|---|---|
| ความถูกต้องของข้อมูล/การทดลอง | Future rows, invalid OHLC, units ผิด, history/anchor ที่จำเป็นหาย | กรองหรือหยุด slot ที่คำนวณไม่ได้ |
| ความสามารถของโมเดล | Feature ที่ primary ขาด แต่มี fallback ที่รับรอง | ใช้ fallback และบันทึกชื่อ/เหตุผล |
| ข้อมูลที่ใช้ค่าทดแทนได้ | Asian open missing ตามพฤติกรรมที่ bundle รองรับ | รันได้พร้อมบอก substitution และข้อจำกัด |
| ข้อจำกัดการปฏิบัติงาน | รันหลัง deadline หรือ sync ช้า | Local เก็บผลพร้อมเวลาจริงและจัดประเภท แยกจากการยอมรับ canonical LIVE |
| หลักฐานการประเมิน | ไม่มี baseline anchor เดิม | Model error ยังวัดได้เมื่อมี actual; baseline comparison รอตามหลักฐานของมัน |

ตัวอย่างกฎที่ถูกลดความเข้มคือการบังคับ exact terminal minute ของ local preflight ซ้ำกับ gap policy ของโมเดล ส่วนการห้าม future data ยังจำเป็น การทำระบบให้ simple จึงเป็นการแยกหน้าที่ของกฎและลดเงื่อนไขซ้ำ ไม่ใช่ลบ validation ทั้งหมด

### 10.2 GOOD / DEGRADED / BLOCKED ควรอ่านอย่างไร

| สถานะ | อธิบายแบบใช้งานได้ | ไม่ได้พิสูจน์อะไร |
|---|---|---|
| GOOD | ผ่านการเตรียม/คำนวณตามเส้นทางและ diagnostics ที่ใช้ | ไม่รับรองว่าทำนายถูก |
| DEGRADED | คำนวณได้แต่มี source quality, missingness, substitution หรือ fallback ที่ต้องดูรายละเอียด | ไม่ได้หมายความว่า output ใช้ไม่ได้ทุกกรณี |
| BLOCKED | มีเหตุผลที่ทำให้เส้นทางนั้นเตรียมหรือคำนวณไม่ได้ | ไม่ได้หมายความว่าทั้งสี่ slot ต้องหยุดตาม |

Readiness-only ยังไม่รัน inference จึงไม่ควรกล่าวว่ามี prediction แล้วจากสถานะ readiness ในโค้ด raw source quality บางชุดยังเป็น degraded แม้ source policy ยอมรับใช้ใน Local Preview ได้ ต้องอ่าน input diagnostics และ actual model ประกอบป้ายรวม

### 10.3 นาฬิกาคนละเรือน

| เวลา | หมายถึงอะไร | ตัวอย่างสมมติ |
|---|---|---|
| Event/bar end | เหตุการณ์ตลาดเกิดถึงเมื่อไร | แท่ง 12:29 จบ 12:30 |
| Provider publication | Provider เผยแพร่เมื่อไร ถ้ามีหลักฐาน | อาจไม่มี field ให้ยืนยัน |
| Received | เครื่องได้รับข้อมูลเมื่อไร | 12:42 |
| Ingested/recorded | เก็บข้อมูล version นั้นเมื่อไร | 12:43 |
| Output time | โมเดลสร้างผลสำเร็จเมื่อไร | 12:54 |
| Candidate recorded time | ผู้ใช้บันทึกการเลือกผลเมื่อไร | 12:57 |
| Sync/server receipt | Hosted รับประวัติเมื่อไร | 17:30 |

แท่งที่จบ 12:30 แต่รับ 12:42 ใช้ได้ในเส้นทางที่ event cutoff 12:30 และ receipt cutoff 12:50 การบังคับ receipt ให้เท่ากับ event cutoff จะปฏิเสธข้อมูลที่ระบบรอรับได้ ขณะเดียวกันข้อมูลที่รับครั้งแรกวันถัดไปใช้เป็นหลักฐาน historical on-time receipt ไม่ได้

| รอบตาม central contract | Event cutoff | Receipt cutoff | Canonical inference start | Deadline |
|---|---|---|---|---|
| Morning | ก่อน 09:20 ตาม exclusive admission | ก่อน 09:20 | 09:22 | ก่อน 09:30 |
| Afternoon | ถึง bar end 12:30 | ถึง 12:50 | 12:52 | ก่อน 13:00 |

Local-first policy ปัจจุบันใช้ 09:30/13:00 เป็น deadline สำหรับจัดประเภท ไม่บังคับให้ Local หยุดทำนายหลังเวลา เอกสารเก่าบางแห่งยังกล่าวถึง 09:00 หรือเวลา 15:45/15:59 ของ protocol ก่อนหน้า ต้องอ้าง [local policy](../configs/local_first_policy.json) และ [round config](../configs/prediction_rounds.json) ให้ตรงรุ่น

### 10.4 Snapshot และ revision selection

```text
แบบที่เคยทำให้ข้อมูลหายจาก cutoff:
เลือก revision ล่าสุดทั้งหมด → revision ใหม่รับหลัง cutoff → กรองทิ้ง → ดูเหมือนไม่มีข้อมูล

หลักที่ต้องรักษา:
เก็บ revisions ไว้ → กรอง event/receipt/ingestion ที่ใช้ได้ → เลือก revision ล่าสุดในชุดที่ผ่าน
```

การ refresh ไม่ได้ทำให้ revision ก่อนหน้าที่เคยใช้ได้ต้องหายไปจากการ replay การตรวจนี้สำคัญกว่าการเห็นเพียง “มีข้อมูลวันล่าสุดในฐานข้อมูล” เพราะต้องดูว่า version นั้นพร้อมเมื่อไร

แหล่งประกอบ: [incident 10 พ.ย.](PREDICTION_INCIDENT_2026_11_10.md), [snapshot builder](../src/live_fetcher/prediction/input_snapshot.py), [Local-first spec](LOCAL_FIRST_PREDICTION_FINAL_SPEC.md)

## 11. ปัญหาตลอดช่วงงาน: เหตุการณ์ สาเหตุ และสิ่งที่เปลี่ยน

ตารางนี้รวบรวมเหตุการณ์ที่มีหลักฐานในแชตและเอกสารถึง 14 พ.ย. ไม่ได้อ้างว่ากู้ทุก error ที่เคยเกิดได้ครบ วันที่บางแถวเป็นวันที่บันทึกตรวจรับ ไม่ใช่เวลาที่ bug เริ่มเกิดครั้งแรก

| ช่วง / หลักฐาน | ปัญหาที่พบ | สาเหตุหรือสิ่งที่ยืนยันได้ | การจัดการ / สิ่งที่ยังเหลือ |
|---|---|---|---|
| ก่อน batch 6 พ.ย. / dataset docs | แนวคิดและ timeframe ของ dataset เปลี่ยน | มี legacy M10/M1-M5 กับ flow M1 ใหม่ที่เติมแล้ว | แยก release และอ้าง builder/manifest ให้ตรงรุ่น; เอกสารเก่ายังเป็นประวัติ |
| เช้า 9 พ.ย. / คำอธิบายของผู้รับผิดชอบและ report ภายหลัง | ระบบยังปรับไม่เสร็จและเพิ่งพบ input อย่าง Nikkei/HSI/XD | เป็นประสบการณ์ที่ผู้รับผิดชอบยืนยัน; original release/snapshot evidence ของ replay เช้ายังไม่ครบ | ระบุเรื่องเล่ากับหลักฐานระบบแยกกัน; ไม่ยกสาเหตุของรอบบ่ายมาพิสูจน์รอบเช้า |
| บ่าย 9 พ.ย. / incident report | Task 2 ทั้งสองหุ้นไม่มี successful output ใน original final attempts | Adapter ส่งเวลาเป็น strings แต่ frozen builder ต้องการ timezone-aware pandas dtype | แปลง dtype ก่อนเรียก package; labels ที่ส่งด้วยมือไม่มี successful original output ให้ตรวจยืนยัน |
| บ่าย 9 พ.ย. | มี MT5 export แต่ original attempts ใช้ Yahoo | Storage/source admission ยังไม่เชื่อม MT5 เข้า LIVE snapshots ตามเส้นทางที่รองรับ | เพิ่ม supported reader/source policy; imported file มีอยู่ไม่เท่ากับถูกใช้จริง |
| บ่าย 9 พ.ย. | เหลือเวลาน้อยและการดำเนินงานเฉพาะหน้า | รายงาน incident พบ inactive LaunchAgent และ inline overrides แทน reusable dispatch path | สร้าง/ใช้ supported dispatch และ state/recovery; การมีโค้ด worker ไม่พิสูจน์ว่ารันอยู่ |
| บ่าย 9 พ.ย. | KBANK Task 3 สร้างผลแล้วแต่ Hosted readback ไม่ยืนยัน | Envelope เดิมราว 12.19 MB และ retry ที่สังเกต timeout | เก็บ original request ใน durable outbox และแยก recovery/readback ต่อ slot; generated ไม่เท่ากับ delivered |
| 9–10 พ.ย. / source review | TTB ดูเหมือนราคาไม่เข้ากันทั้งหมด และ volume เทียบยาก | Exact float equality ทำให้ราคาต่างระดับ precision ถูกนับผิด; volume ต่างจริงและไม่ใช่ scale เดียว | เทียบราคาด้วย tolerance ที่มีเหตุผล แยกข้อสรุป volume จาก OHLC |
| เช้า 10 พ.ย. / repair report | มีข้อมูล 9 พ.ย. แต่ preflight ดูเหมือนล่าสุดแค่ 6 พ.ย. | Collapse เป็น latest receipt ก่อนกรอง cutoff ทำให้ revision เก่าที่มีสิทธิ์ใช้หาย | รักษา revisions จนถึง admission แล้วจึงเลือก |
| 10 พ.ย. | Local preflight บล็อกจาก terminal minute ที่ขาด | Gate ร่วมเข้มกว่าบาง model gap policies | ลดเป็น expected-session check และ warning; missing session/history/anchor ที่จำเป็นยังบล็อก |
| 10 พ.ย. | Recovery พา LIVE child เข้า preview executor | Recovery ไม่แยก mode และ health GET เคย trigger recovery | Health เป็นการอ่านสถานะ; recovery แยก LIVE/Preview; แก้เส้นทางโดยไม่สร้าง timestamp ย้อนหลัง |
| 10 พ.ย. | Read path ผูกกับ DDL/Hosted และ outbox path บน Mac ไม่ครบ | ขอบเขต read/write/local dependencies ซ้อนกัน | ย้าย setup ไป startup/write และใช้ local cached inputs; กำหนด persistent outbox ตาม repair |
| 10 พ.ย. / source evidence review | รอ HSI/Nikkei โดยไม่รู้ว่าต้องรอนานเท่าไร | มี local first-seen receipts แต่ไม่มี continuous sampling หรือ provider publication SLA | บันทึก actual receipt; missing open ใช้ behavior ที่ bundle รองรับ ไม่สัญญา arrival จากเวลาเปิดตลาด |
| 10–11 พ.ย. / manual workbench/spec | รันทดลองนอกหน้าต่างได้บางทาง แต่อีกทางยังรอ/บล็อกตาม LIVE | มี manual preview, latest-data, coordinator และ canonical runtime หลายเส้นทาง | Local-first แยก execution กับ submission; อ่านตาม path/version ไม่ใช้คำว่า “รันทุกเวลา” เหมารวม legacy |
| 11 พ.ย. / model integration update | Morning primary เดิมพึ่ง input ที่เชื่อมยาก | S50 continuous-series parity ยังไม่ปิด | รับ v9.2 huber_lite เป็น morning release ใหม่; บ่ายใช้ v9 เดิม ไม่แก้ output เก่า |
| 11–12 พ.ย. / acceptance | XD มี no-event evidence แต่ขอบเขตและเวลารับต้องชัด | หลักฐานเช็กภายหลังไม่พิสูจน์ว่ามีตั้งแต่ historical cutoff | ใช้ scoped proof ที่รับ 11 พ.ย. สำหรับ 12–13 พ.ย. ตามเงื่อนไข; ไม่อ้าง historical complete ledger |
| Checkpoint 11–12 พ.ย. / acceptance | การอ่านประวัติทำ readiness ช้าจน timeout | อ่านหลาย PostgREST pages; checkpoint ระบุ 240-second timeout | ปรับ page size จาก 500 เป็น 1,000; ครั้งที่บันทึกถัดไปใช้ 132 วินาที ยังไม่ใช่ latency guarantee |
| 11–12 พ.ย. / actual acceptance | มี prediction แต่ actual บางส่วน pending/provisional | SET วันเป้าหมายยังไม่ผ่าน validation และ morning finality เดิมรอ D1 parity | ตามเก็บภายหลัง; ปัจจุบัน exact completed morning target bar final ได้ ส่วนบ่ายใช้ provisional ที่อนุมัติรอ official |
| 12–13 พ.ย. / review handoff | Local กับหน้าแชร์ยังต้องตรงกัน | การส่ง history/outcomes/market bars เป็นอีกงานจาก inference | ขยาย mirror และตรวจ readback; sync ยังเป็นแบบสั่งเอง |
| 13–14 พ.ย. / baseline amendments | คะแนนโมเดลมี แต่ baseline เปรียบเทียบบางส่วนว่าง | Output เดิมไม่ได้เก็บ no-change anchor ที่เข้าเงื่อนไข | เพิ่ม baseline evidence แบบ retrospective แยก record ไม่แก้ prediction; ระบุ captured/reconstructed |
| 14 พ.ย. / IO export manifests | ประกอบ input ย้อนหลังได้ แต่ hash ไม่ตรงเดิมบางชุด | Input เต็มชุด/tensor เดิมไม่ได้เก็บคู่ output ทุกครั้ง; metadata/revision อาจเปลี่ยน | แพ็กเพื่อศึกษา พร้อม match/mismatch และข้อจำกัด ไม่อ้าง exact replay ครบทุกชุด |

### บทเรียนที่เชื่อมเหตุการณ์เหล่านี้

| สิ่งที่เคยคาดหวัง | สิ่งที่ได้เรียนรู้ | Main idea ที่ใช้กับระบบ |
|---|---|---|
| โมเดลพร้อมแล้ว น่าจะเรียก predict ได้ | ยังต้องมี data availability, type/schema และ source semantics ที่ตรงกัน | ตรวจ model handoff กับตัวอย่าง input จริงตั้งแต่ต้น |
| Fetch สำเร็จแปลว่าข้อมูลพร้อม | อาจ stale, history สั้น, field ผิด หรือ revision รับไม่ทัน | วัดความพร้อมของ input ที่ slot ใช้จริง |
| Validation ยิ่งมากยิ่งมั่นใจ | Gate ซ้ำอาจขัด gap/fallback ของโมเดล | ให้แต่ละ gate มีหน้าที่และ failure scope ชัด |
| เก็บ output ก็เพียงพอ | ยังขาด inputs/model/anchor ที่ใช้ทำซ้ำและเทียบ baseline | รู้ว่าเก็บอะไรไว้จริงก่อนกล่าวว่า reproducible |
| Deploy สำเร็จคือระบบเสร็จ | Deployment, feed, inference, persistence และ delivery เป็นคนละชั้น | นำเสนอความสำเร็จพร้อมขอบเขตของแต่ละชั้น |

แหล่งหลัก: [incident 9 พ.ย.](CN340_INCIDENT_2026_11_09.md), [incident 10 พ.ย.](PREDICTION_INCIDENT_2026_11_10.md), [manual workbench](FLEXIBLE_MANUAL_WORKBENCH_HANDOFF.md), [acceptance 11–12 พ.ย.](LOCAL_FIRST_ACCEPTANCE_2026_11_11.md), [source evidence review](P1B_SOURCE_EVIDENCE_REVIEW_2026_11_10.md), [review handoff 13–14 พ.ย.](REVIEW_DASHBOARD_DEPLOY_HANDOFF.md)

## 12. หลัง Predict: บันทึก เลือกผล Actual และ Metrics

### 12.1 อย่ารวมเหตุการณ์คนละอย่างเป็นคำว่า “สำเร็จ”

| เหตุการณ์ | หมายถึงอะไร |
|---|---|
| Inference สำเร็จ | โมเดลสร้าง output ได้ |
| Local saved | Output/attempt บันทึกและอ่านกลับจาก local ได้ |
| Selected | ผู้ใช้เลือก attempt นั้นเป็น candidate ของ slot |
| Synced | Hosted รับประวัติและตรวจ readback แล้ว |
| Submitted on time | ต้องมีหลักฐานตามช่องทางและ timing contract ที่ใช้ ไม่พิสูจน์ด้วย sync ภายหลัง |
| Scored | มี candidate กับ actual ตามนิยาม จึงคำนวณ error/correctness ได้ |

Predict ใหม่สร้าง run/attempt ใหม่ ส่วน retry บันทึกหรือส่งคำขอเดิมใช้ identity เดิมเพื่อลดผลซ้ำ การเปลี่ยน candidate ชี้ไป attempt อื่น ไม่แก้ตัวเลข output ด้วยมือ เวลา output กับเวลาบันทึก selection ต้องคงแยกกัน โดยเฉพาะการเลือกหลังรู้ actual ซึ่งไม่ควรถูกเล่าเป็นการเลือกแบบ blind

### 12.2 Actual เช้าและบ่าย

| รอบ | ปัจจุบันใช้ actual อย่างไร | การเปลี่ยนจากกฎเดิม |
|---|---|---|
| Morning | Observed complete/non-imputed M1 ที่จบตรง 12:30 และได้รับหลังจบแท่ง; Task 2 ต้องมี reference open 10:00 | Exact target-session bar final ได้ ไม่ต้องรอ daily parity หลัง 16:40 เพื่อวัด target นี้ |
| Afternoon provisional | แท่ง Pi M1 เริ่ม 16:35 จบ 16:36 ที่ครบและไม่ imputed ตาม policy | ใช้เป็นเบื้องต้นได้เมื่อ official ยังไม่มา; ไม่แทนด้วยแท่งใกล้เคียง |
| Afternoon final | Official SET web daily close ของวัน/หุ้นตาม validation | เพิ่ม outcome revision ใหม่แทนการแก้ provisional ทับ |

`Resolve actuals` เป็นขั้นตามเก็บ/ประเมิน ไม่ใช่รัน prediction ใหม่ ถ้าข้อมูลจริงยังไม่มาให้เป็น pending ไม่ใส่ error=0 และไม่ถือว่าทำนายผิด

### 12.3 Baseline แต่ละตัวตอบคำถามอะไร

| Task | Baseline ปัจจุบัน | ความหมาย |
|---|---|---|
| Task 2 | Always Not Up | เทียบกับวิธีง่ายที่ตอบ Not Up ทุกครั้ง |
| Task 3 Morning | `to_tick(C_prev − D)` | สมมติไม่มี return เพิ่มจาก morning anchor |
| Task 3 Afternoon | `to_tick(P)` | สมมติราคาปิดวันเท่าราคาปิดเช้า |

Baseline ที่ต้องมี anchor ไม่ได้โหดเพราะต้องชนะมากเป็นพิเศษ แต่ต้องมีราคา reference ที่ตรงกับนิยาม ปัญหาเดิมบางส่วนเป็น **หลักฐาน anchor ไม่ถูกเก็บ** ไม่ใช่ว่าโมเดลยังทำนายไม่ได้ หรือสูตร MAE/RMSE คำนวณไม่ได้

| แบบเดิมที่จำกัดการเปรียบเทียบ | การปรับ 13–14 พ.ย. | สิ่งที่ยังต้องแสดง |
|---|---|---|
| ไม่มี captured anchor → baseline unavailable | ใช้ matching session price ประกอบย้อนหลังได้ตาม approved policy | ติดป้าย reconstructed retrospective และรักษา receipt จริง |
| ข้อมูลที่ตามเก็บหลัง cutoff เสี่ยงถูกเข้าใจว่าเป็น input เดิม | แยก baseline evidence ออกจาก prediction/snapshot | ไม่ยืนยันว่าราคานั้นอยู่ในมือโมเดลตอนรัน |
| เลือก baseline rows คนละชุดกับโมเดล | ใช้ paired targets และ actual revision เดียวกัน | รายงาน paired N และ unavailable reasons |

การประกอบ baseline ต้องไม่ใช้ target actual มาสร้าง anchor และไม่เลือก baseline จากผลที่ชนะภายหลัง เมื่อ baseline error เป็นศูนย์ สูตร skill ที่ต้องหารด้วย baseline MSE จะเป็น null พร้อมเหตุผล

### 12.4 สูตรที่ควรอธิบายได้

```text
Task 2 Accuracy = จำนวนครั้งที่ label ถูก / N
Task 2 baseline comparison = Accuracy(model) − Accuracy(always Not Up)
                            แสดงเป็น percentage points

Task 3 error_i = prediction_i − actual_i
MAE = mean(abs(error_i))
RMSE = sqrt(mean(error_i²))
MSE improvement % = 100 × (1 − MSE_model / MSE_baseline)
```

MAE/RMSE ของราคาใช้หน่วยบาท ส่วน RMSE ของ P(Up) ถ้ามีในหน้า metrics เป็น RMSE ของ score เทียบ binary 0/1 คนละความหมายกับ price RMSE และยังไม่พิสูจน์ probability calibration

หนึ่งวัน × รอบ × task × หุ้นนับหนึ่ง target ใน cohort ไม่เพิ่ม N จากจำนวน reruns หรือ outcome revisions N น้อยยังแสดงค่าที่นิยามได้พร้อมข้อจำกัด; ค่า 30 samples ที่ evaluator แสดงเป็นคำแนะนำในระบบ ไม่ใช่เส้นแบ่งที่รับรองความน่าเชื่อถือทางสถิติโดยอัตโนมัติ

## 13. Snapshot, reproducibility และสถานะผลล่าสุดที่มีหลักฐาน

### 13.1 แยกสิ่งที่มีอยู่จริง

| สิ่งที่มี | ใช้ทำอะไรได้ | ยังไม่พิสูจน์อะไร |
|---|---|---|
| Prediction output | รู้ค่าที่โมเดลคืนและใช้จับคู่ actual | ไม่ได้กู้ inputs/weights/config ทุกอย่างกลับมาเอง |
| Snapshot ID/hash | ระบุชุดข้อมูลและตรวจการเปลี่ยนของ representation ที่ hash | ไม่ใช่ไฟล์ข้อมูลเต็มชุด และไม่ใช่ trusted external timestamp |
| Source rows กับ revisions | ช่วยสร้าง input ย้อนหลังตามเงื่อนไข | อาจไม่เท่าชุดที่ runtime อ่านเดิมทุก field |
| Feature tensor เดิม | ใช้ตรวจ representation ที่ส่งเข้าโมเดล | งานสัปดาห์นี้ยังไม่ได้เก็บเป็น artifact คู่ทุก prediction |
| Candidate/output time | อธิบายการเกิดผลกับการเลือก | ไม่ใช้แทนหลักฐานส่งอาจารย์ทันเวลาหากไม่มีช่องทางส่งยืนยัน |

Hash ต่างกันอาจเกิดจาก receipt, ingestion, revision, provenance หรือข้อมูลราคาเปลี่ยนอย่างใดอย่างหนึ่ง จึงสรุปจาก hash อย่างเดียวไม่ได้ว่าราคาหรือ prediction เดิมผิด ในทางกลับกัน hash ตรงก็ต้องอ่านคู่กับสิ่งที่นำมา hash และ metadata ที่มี ไม่เติม field เดิมที่ไม่มีหลักฐานขึ้นมาเอง

### 13.2 ชุด input/output ที่ประกอบให้เพื่อน

Manifest ของ export `weekly_model_io_2026_11_09_13_20261114_201437` ยืนยันผลดังนี้:

| กลุ่ม | Input/output slots | Snapshot hash ตรงเดิม | ไม่ตรงเดิม |
|---|---:|---:|---:|
| Task 2 Morning | 10 | 6 | 4 |
| Task 2 Afternoon | 10 | 8 | 2 |
| Task 3 เช้า/บ่าย | 20 | 8 | 12 |
| รวม | 40 | 22 | 18 |

ชุดนี้เป็น input ก่อนสร้าง features ที่ประกอบจากข้อมูลเก็บไว้ ไม่ใช่ tensor ต้นฉบับทุกครั้ง ใช้เรียนรู้ schema และ flow ได้ แต่ 18 ชุดที่ hash ไม่ตรงยังยืนยัน exact input reconstruction ไม่ได้ ข้อจำกัดนี้ต่างจาก replay เช้า 9 พ.ย. จำนวน 4 slots ที่ original release/snapshot evidence ไม่ครบ

แหล่ง: [Task 2 Morning manifest](../outputs/weekly_model_io_2026_11_09_13_20261114_201437/task2_morning/manifest.json), [Task 2 Afternoon manifest](../outputs/weekly_model_io_2026_11_09_13_20261114_201437/task2_afternoon/manifest.json), [Task 3 manifest](../outputs/weekly_model_io_2026_11_09_13_20261114_201437/task3_regression/manifest.json) ไฟล์เหล่านี้เป็น generated local artifacts ที่ไม่ได้มากับการ clone repo เสมอ

### 13.3 สถานะที่เอกสารตรวจรับล่าสุดบันทึกไว้

ตาม [Review handoff วันที่ 14 พ.ย.](REVIEW_DASHBOARD_DEPLOY_HANDOFF.md) ช่วง 9–13 พ.ย. เลือกผลครบ 40 slots และ actual final ครบ 40 มี prediction evidence ครบ 36 และ replay evidence ไม่ครบ 4 ที่รวมใน descriptive metrics ตามกติกาทีม Task 3 paired baseline มี 10 ต่อหุ้น โดยแต่ละหุ้น captured 4 และ reconstructed 6 รวม retrospective anchors 12

สถานะนี้เป็นหลักฐานตรวจรับที่บันทึกไว้ ไม่ใช่ผล query Production ใหม่ในการจัดทำรายงาน และไม่ควรตีความว่า 40 slots ทั้งหมดเป็น verified on-time blind predictions คะแนนรายวัน/รุ่นโมเดลและตัวเลขทั้งหมดอ่านต่อที่ [รายงานสัปดาห์ 9–13 พ.ย.](WEEKLY_PREDICTION_FLOW_REPORT_2026_11_09_13.md)

## 14. ข้อจำกัดที่ควรเข้าใจและสื่อสารอย่างตรงไปตรงมา

| ประเด็น | สิ่งที่กล่าวได้ | ข้อจำกัดที่ต้องติดไปด้วย |
|---|---|---|
| Dataset | มี grid, flags, schema และ lineage ที่ตรวจได้ | Imputed ≠ observed; บางวัน/ช่วง calendar ยังต้องระวัง |
| Volume | มี VOL และ TICKVOL แยกกัน และ runtime มี source policy | Unit approval ของ export ไม่ได้พิสูจน์ทุก provider equivalent |
| Training/inference | Reuse feature/preprocessing จาก bundle และมี parity evidence บางช่วง | ไม่กล่าวว่า filled windows ตรงทั้งหมดหรือ Yahoo เท่ากับ FRED/Cboe |
| External opens | ใช้ actual received fields หรือ substitution ที่ประกาศ | ไม่มี SLA รับรองว่า provider ส่งทันทุกวัน |
| XD | มี scoped evidence ของวันโครงการและรู้เวลารับ | ไม่ใช่ complete historical ledger หรือการตรวจประกาศอัตโนมัติตลอดเวลา |
| Futures | มี raw contract evidence และ approved fallback | Continuous-roll parity ยังไม่ปิด; รุ่นปัจจุบันเช้าเลี่ยง dependency นี้ผ่าน model release ใหม่ |
| Local operation | ใช้ fetch/predict/persist จาก local และอ่านประวัติได้ | เครื่อง, MT5, network และ local services ต้องพร้อมเมื่อใช้งาน; ไม่อ้าง unattended cloud operation |
| Delivery/dashboard | หน้า review ใช้ผลที่ sync ไปแล้ว | Manual sync ไม่ใช่ realtime และ sync receipt ไม่แทน submission evidence |
| Evaluation | วัด Accuracy/MAE/RMSE และ paired baseline บนตัวอย่างที่มีได้ | N น้อย หลาย model versions และ replay/late selection จำกัดข้อสรุปเชิงพยากรณ์ |
| Reproducibility | มี outputs/provenance และ reconstruct ได้บางส่วน | Input/tensor เดิมไม่ครบทุกครั้ง และ hash mismatch ยังมี |
| Testing evidence | มี targeted checks และ acceptance ที่บันทึกตามวัน | จำนวน tests ไม่แทน live availability; full-suite issues ใน handoff ยังต้องระบุแยก |

วันที่นำไปเลือก features/threshold/model หลังเห็นผลแล้วเป็น development evidence ไม่ควรเรียก untouched test set อีก การ compare กับผล test/validation ตอนฝึกต้องตรง target, horizon, price basis, preprocessing, threshold, model version และ sample population ก่อน

## 15. แผนที่โค้ดหลัก: อ่านอะไรแล้วเข้าใจส่วนไหน

### 15.1 Repo สร้าง dataset

| ไฟล์ | Function หลัก | เข้าใจอะไรจากไฟล์นี้ |
|---|---|---|
| [parse_mt5.py](../../CN340_stock_data_validate/src/parse_mt5.py) | `parse_mt5_csv()` | Raw header, Decimal, datetime และ validation profile |
| [build_master_1m.py](../../CN340_stock_data_validate/src/build_master_1m.py) | `session_grid()`, `build_symbol()`, `output_row()` | ขอบเขต session, การเติม, seed, flags และแถว output |
| [build_master_1m.py](../../CN340_stock_data_validate/src/build_master_1m.py) | `main()`, `write_rows()`, `write_readme()` | เส้นทาง build จริง, schema/export, manifest และรายงาน |
| [build_master_10m.py](../../CN340_stock_data_validate/src/build_master_10m.py) | `FIELDS`, `schema()` | Schema พื้นฐานที่ M1 builder reuse; ไม่ได้แปลว่ารัน M10 pipeline ด้วย |

### 15.2 Repo runtime

| ไฟล์ | Function/class หลัก | เข้าใจอะไรจากไฟล์นี้ |
|---|---|---|
| [workbench.py](../src/live_fetcher/operations/workbench.py) | `_fetch_data()`, `preview_snapshot()`, `select_candidate()` | ประสาน Fetch/Predict, บันทึก run/attempt และเลือกผล |
| [local_data.py](../src/live_fetcher/operations/local_data.py) | `preview()`, `main()` | อ่าน persisted inputs และ entry point ของ local commands |
| [local_fallback.py](../src/live_fetcher/operations/local_fallback.py) | `normalize_batches()`, `derive_mt5_daily()` | Clock/source normalization และ M1/D1 cross-check |
| [local_fallback.py](../src/live_fetcher/operations/local_fallback.py) | `LocalProvider`, `preflight()` | เชื่อม storage, resolve release, snapshot, diagnostics และเรียก adapter ต่อ slot |
| [input_snapshot.py](../src/live_fetcher/prediction/input_snapshot.py) | `build_snapshot()` | Admission, time bounds, source/revision และ coverage |
| [batch_e_adapters.py](../src/live_fetcher/prediction/batch_e_adapters.py) | `build_batch_e_registry()`, adapter `prepare()/predict()` | รุ่นโมเดล, declared inputs, schema bridge และ scoring |
| [missing_bars.py](../src/live_fetcher/prediction/missing_bars.py) | `prepare_session_bars()` | Runtime fill ที่จำกัดอยู่ภายใน session |
| [Task 2 morning predict_live.py](../src/live_fetcher/model_bundles/batch_e/task2_cnn_morning/peer_src/task2/session_cnn/predict_live.py) | `signed_map()`, `cutoff_context()`, `predict()` | Representation/context ของ handoff เดิม |
| [Task 2 ResNet adapter package](../src/live_fetcher/model_bundles/batch_e/task2_cnn_morning/peer_src/task2/session_cnn/predict_advanc_resnet50_shadow.py) | `predict()` | เส้นทาง ADVANC ResNet ปัจจุบัน |
| [Task 2 afternoon features.py](../src/live_fetcher/model_bundles/batch_e/task2_afternoon_v37_v40/features.py) | `partial_signals()`, `peer_features()`, `market_features()` | Feature logic ที่ใช้จริง |
| [Task 3 live.py](../src/live_fetcher/model_bundles/batch_e/task3_v9/live.py) | `raw_for()` | แปลงตาราง input เป็น raw groups และ known_at |
| [Task 3 v9_features.py](../src/live_fetcher/model_bundles/batch_e/task3_v9/v9_features.py) | `truncate()`, `build()` | Cutoff และสูตร feature/anchor |
| [Task 3 predict.py](../src/live_fetcher/model_bundles/batch_e/task3_v9/predict.py) | `predict()` | Primary/fallback, fitted transform, shrinkage และแปลงกลับราคา |
| [round_outcome_preview.py](../src/live_fetcher/operations/round_outcome_preview.py) | `preview_outcomes()` | Actual/reference, exact bar และ provisional/final |
| [workbench_evaluation.py](../src/live_fetcher/operations/workbench_evaluation.py) | `resolve()`, `_metrics()`, `_baseline_info()`, `_dashboard_summary()` | ตาม actual, จับคู่ selected results และคำนวณ metric/baseline |
| [workbench_sync.py](../src/live_fetcher/operations/workbench_sync.py) | `prepare_review_range()`, `dispatch()` | สร้างประวัติสำหรับ sync และตรวจ Hosted readback |

แนะนำลำดับอ่าน: `build_symbol()` → ตัวอย่างแถวในส่วน 5 → `preflight()` → adapter ของ task ที่สนใจ → feature builder → `preview_outcomes()`/`_metrics()` ไม่จำเป็นต้องเริ่มจากทุก API route, SQL helper หรือ job/retry function

### 15.3 ตัวอย่างหนึ่งรอบให้ตามความคิดได้

ตัวอย่างนี้เป็นสถานการณ์สมมติของ Afternoon ไม่ใช่หลักฐานว่าเคยรันตามเวลาเหล่านี้จริง

1. ผู้ใช้ Fetch หลัง 12:30 ได้ target M1 เช้าผ่านแท่ง 12:29–12:30, prior daily history และ Yahoo context ที่รับภายใน cutoff
2. ระบบ normalize/persist/readback ผู้ใช้จึงเห็นว่าข้อมูลเก็บอยู่จริง แม้ยังไม่ได้ Predict
3. Readiness ของ Task 2 ตรวจ observed bars/public context ส่วน Task 3 เพิ่ม daily/anchor/history และ XD diagnostics จึงเตือนต่างกันได้
4. Predict อ่าน stored data เลือก revisions ที่ event/receipt/ingestion ผ่าน bounds ของรอบนั้น
5. Task 2 adapter แปลงเวลา สร้าง partial signals/masks/public/peer features แล้วคืน Up/Not Up กับ score
6. Task 3 adapter สร้าง morning features กับ P; ถ้า model columns พร้อมใช้ primary ถ้าไม่พร้อมจึงลอง fallback ตาม bundle แล้วแปลง return กลับเป็นราคา
7. แต่ละ slot บันทึก output หรือเหตุผลที่คำนวณไม่ได้ ช่องหนึ่งล้มเหลวไม่ควรทำ output ของช่องอื่นหาย
8. ผู้ใช้เลือก candidate ที่ต้องการ ระบบคงเวลา output และเวลาบันทึก selection แยกกัน
9. หลังตลาดปิดตาม actual ถ้า SET ยังไม่มาจึงใช้ provisional ตาม policy ได้ เมื่อ official มาให้ append revision ใหม่
10. Metrics ใช้ candidate/actual/baseline ที่จับคู่ตรงกัน จากนั้น sync ประวัติเพื่อให้เพื่อนเปิดหน้า review เห็นผลเดียวกัน

## 16. นำไปทำสไลด์อย่างไร

| สไลด์ | คำถามที่สไลด์ตอบ | ภาพ/ตารางจากรายงาน | Main idea ที่ควรเล่า |
|---|---|---|---|
| 1. บทบาท | Data Engineer ทำอะไรหลังและก่อนทีมสร้างโมเดล | Flow ส่วน 1 | เชื่อมข้อมูลกับโมเดลให้ทำนายและตรวจสอบได้จริง |
| 2. แผนที่ระบบ | Master, runtime และ actual สัมพันธ์กันอย่างไร | Flow ส่วน 3 | เป็นข้อมูลคนละหน้าที่ |
| 3. Dataset pipeline | Raw กลายเป็น master อย่างไร | Flow ส่วน 5 | ตรวจ → grid → fill พร้อม flag → export/หลักฐาน |
| 4. ตัวอย่างข้อมูล | เติมแท่งแล้วตารางเปลี่ยนอย่างไร | ตารางก่อน/หลังส่วน 5.4 | Regular grid แลกกับค่าทดแทนที่ต้องเปิดเผย |
| 5. คุณภาพ dataset | มีข้อมูลจริงและเติมเท่าไร | ตารางส่วน 6.2 และข้อจำกัด 6.3 | จำนวน rows มากไม่เท่าจำนวน observations จริง |
| 6. จัด input ให้โมเดล | ทำไมแต่ละ task ต้องการข้อมูลต่างกัน | ตารางส่วน 7.2–7.3 | เริ่มจาก contract และความหมายของ features |
| 7. การเปลี่ยนแนวคิด | ทำไมเปลี่ยนมาใช้ local | ตารางส่วน 2 | ลดภาระ coordination และให้ผู้ใช้ควบคุมเส้นทางหลัก |
| 8. Local flow | Fetch แล้วเกิดอะไรจนเป็น prediction | Flow ส่วน 8 | Readiness ให้ข้อมูล; adapter รักษา interface/preprocessing |
| 9. ปัญหาและบทเรียน | สิ่งใดทำให้ระบบติดขัดหลายวัน | เลือก 3–4 แถวจากส่วน 11 | แยก integration bug, provider limit และ gate ที่ซ้ำ |
| 10. ผลและขอบเขต | สิ่งที่ส่งมอบได้กับสิ่งที่ยังพิสูจน์ไม่ได้ | ส่วน 12–14 และรายงานสัปดาห์ | Model score, delivery และ evidence เป็นคนละมิติ |

วางชื่อฟังก์ชันและ tensor shapes ใน backup slides หรือ speaker notes ส่วนสไลด์หลักใช้ตัวอย่างข้อมูลกับเหตุผลการตัดสินใจ ถ้าต้องการอธิบายเหตุการณ์หลายวัน ให้เลือกแถวที่เป็นปัญหาคนละชนิดแทนการนำ log ทั้งหมดขึ้นจอ

ประโยคอธิบายงานที่สอดคล้องกับหลักฐานในรายงานนี้:

> งานของผมคือสร้างข้อมูลพื้นฐานให้ทีมฝึกโมเดล แล้วเชื่อมโมเดลที่ส่งกลับมากับข้อมูลที่หาได้จริงก่อนเวลาทำนาย ระหว่างทำงานพบว่าข้อกำหนดของแต่ละโมเดลไม่เหมือนกัน ทั้งแหล่งข้อมูล เวลา หน่วย และวิธีรับมือข้อมูลขาด จึงปรับมาใช้ workflow บน local ที่แยก Fetch การตรวจ input การทำนาย การเก็บผล และการประเมินออกจากกัน ทำให้ตรวจสาเหตุและใช้เส้นทางสำรองที่โมเดลรองรับได้ โดยยังเก็บข้อจำกัดของข้อมูลและหลักฐานไว้ตามจริง

## 17. ขอบเขตหลักฐานและการตรวจรายงานฉบับนี้

รายงานฉบับนี้ตรวจ source code, current configuration, dataset release manifest/README, incident/acceptance/handoff และแชตที่ผู้ใช้ระบุเป็นบริบท ไม่ได้ใช้ Git history ของไฟล์ embargo ไม่เปิดผล Task 3 v1–v3 ที่ห้ามอ่าน และไม่ใช้ผลสัปดาห์นี้ไปเลือกหรือปรับโมเดล

ตัวเลข dataset กับ IO reconstruction อ่านจาก local manifests และตรวจผลคำนวณประกอบ ส่วน Production coverage และ acceptance timings อ้าง dated handoff ไม่ได้ query remote หรือรัน acceptance ใหม่ในงานเอกสารนี้ ลิงก์ไป sibling repo และ ignored local artifacts ต้องมีข้อมูลเหล่านั้นอยู่บนเครื่องจึงจะเปิดได้ เมื่อส่งต่อไฟล์เดี่ยวให้ใช้ตารางและคำอธิบายในรายงาน หรือแนบเอกสาร/ข้อมูลที่มีสิทธิ์แบ่งปันประกอบ

การจัดทำเปลี่ยนเฉพาะ Markdown ฉบับนี้ ไม่แก้ pipeline, model, config, data, candidate, metrics, database หรือการ deploy และไม่ทำ commit/push/merge

การตรวจเอกสารครอบคลุมลิงก์ local, ชื่อ functions/classes หลักจาก AST ของ source, จำนวนและตัวเลข dataset จาก manifest, ความสม่ำเสมอของคอลัมน์ตาราง, code fences และ whitespace แผนภาพทั้งห้าเขียนด้วย Mermaid; เครื่องนี้ไม่มี Mermaid renderer ที่ติดตั้งไว้ จึงยังไม่ได้ตรวจภาพที่ render จริง ผู้รับรายงานควรเปิดด้วย Markdown viewer ที่รองรับ Mermaid
