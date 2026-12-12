# CN340 Data Engineer walkthrough

เปิด [data_engineer.html](data_engineer.html) ใน browser ได้ทันที หน้าเป็น static HTML, ไม่มี package เพิ่ม และเล่น flow ทีละ state ได้ด้วยปุ่ม **ก่อนหน้า / ถัดไป / เล่นต่อเนื่อง / เปิด state Predict** หรือคลิก step บน timeline

## ในเว็บมีอะไรบ้าง

- 12 states ตั้งแต่ historical input, normalize, สร้าง point-in-time dataset, train/release, fetch, cutoff, readiness, adapter/features, inference, persist/deliver/sync และ metrics
- ตาราง field contract ของ normalized input, requirements และ per-source diagnostics
- แยก **collector freshness health** ออกจาก **event/receipt/ingestion cutoff** ของ model snapshot
- ตัวสำรวจ input/feature ของ Task 2 และ Task 3: Task 2 Morning 7 registry entries, Afternoon 43 entries; Task 3 v9.2 Morning 14 model fields, Afternoon 24 model fields พร้อมสูตร, source, cutoff/availability, model/cohort และ fallback contract. จำนวน registry entries ของ Task 2 ไม่ใช่ความกว้างของ input tensor: ADVANC มี 12 public context values; KBANK มี 88 context values (4×17 peer + 20 public) พร้อม partial-signal representation
- scenarios จำลองสำหรับ complete, fallback, required input missing, late input, save/sync error และ pending→final actual
- local PREVIEW readback หนึ่งรายการจาก workbench ที่มีอยู่แล้ว: ADVANC · Task 3 Morning · 2026-11-13

## หลักฐานจริงที่ฝังใน bundle

หน้าเปิดด้วย local PREVIEW ที่อ่านจาก GET /api/rounds บน local workbench ข้อมูลที่เก็บมี run/attempt ID, slot contract, event/receipt clocks, release/model/hash, snapshot ID, input requirements/diagnostics และ output: **342 THB**, baseline **343 THB**. Input quality เป็น DEGRADED, release registry เป็น READY, freshness เป็น PASS; status เหล่านี้วัดคนละเรื่องกัน. Record ระบุ verified_live_eligible=false และ evaluation_eligibility=LOCAL_EXPERIMENTAL_ONLY.

นี่เป็นหลักฐานของ local preview ที่บันทึกไว้แล้ว ไม่ใช่ canonical LIVE submission. Preview เกิดก่อนเวลา inference schedule ของ slot. Bundle นี้ไม่ได้ capture actual/candidate-selection/delivery/sync/evaluation records จึงไม่คำนวณ metric ในหน้าเว็บ; การไม่อยู่ใน bundle ไม่ได้ยืนยันว่า workbench ไม่มี record เหล่านั้น. หน้าเว็บไม่อ้างผลทำนายนี้ว่าถูกหรือผิด

สไลด์ล่าสุดระบุว่า snapshot ตัวอย่างเป็น reconstructed ไม่ใช่ tensor เดิมที่เก็บครบ. Reconstruction ในสไลด์กับ local persisted preview ใน bundle เป็น evidence คนละชุด; อย่าถือว่าเป็น run เดียวกันจากวัน/slot ที่ตรงกันอย่างเดียว. Local attempt นี้เก็บ hash และ diagnostics แต่ไม่ได้เก็บ raw selected rows หรือตัวเลข feature vector. เว็บจึงแสดง schema, สูตร, release columns และ diagnostics จริง พร้อมทำเครื่องหมายชัดเจนว่าค่าของ feature แต่ละช่องไม่ได้อยู่ใน attempt ที่บันทึกไว้

Task 3 feature rows บอกทั้งบทบาทของ daily fields ใน feature definition และแหล่งที่ runtime adapter รับจริง. Runtime ปัจจุบันใช้ `mt5_1m_derived_ohlcv` และ `local_xd_evidence`; derived series อาจเป็น `DEGRADED` และไม่ควรเรียกว่า official daily. Task 2 morning ก็มี representation คนละแบบ: ADVANC ResNet ใช้ raw log-return maps กับ coverage channel; KBANK และ ADVANC fallback ใช้ signed-STFT path และ stored context transforms.

## ใช้เดโม

จาก repository root:

~~~bash
python3.11 docs/data_engineer_demo/demo.py --site
~~~

แสดงรายการสถานการณ์:

~~~bash
python3.11 docs/data_engineer_demo/demo.py --list
~~~

จับข้อมูลจาก **slot ที่บันทึกใน local workbench อยู่แล้ว** และฝังลง bundle ใหม่ (อ่านด้วย HTTP GET เท่านั้น):

~~~bash
python3.11 docs/data_engineer_demo/demo.py \
  --capture-local 2026-11-13 --task task3 --symbol ADVANC --round morning --site
~~~

คำสั่ง capture อ่าน 127.0.0.1:7860/api/rounds แบบ read-only แล้วเขียน snapshot ที่คัด field แล้วลง examples.json ก่อนสร้าง HTML. มันไม่สั่ง fetch, readiness, predict, select, delivery, sync หรือ database write. หากไม่มี local workbench หรือ slot ที่เลือกไว้ คำสั่งจะแจ้ง error; หน้า static ที่มีอยู่ยังเปิดได้ตามปกติ

เมื่อแตก ZIP แล้ว ใช้ python3.11 demo.py --site จากโฟลเดอร์ bundle. คำสั่ง capture ใช้ได้เมื่อ repository local workbench ทำงานและมี slot ที่บันทึกไว้แล้ว

## เวลาและ target ที่ต้องตอบให้ตรง

- Task 3 Morning target คือราคา close ที่ boundary 12:30; Task 3 Afternoon target คือ official daily close รวม auction
- Morning contract: preparation 09:15, event/receipt cutoff ก่อน 09:20, inference เริ่ม 09:22, deadline ก่อน 09:30
- Afternoon contract: preparation 12:45, event cutoff 12:30, receipt cutoff ถึง 12:50, inference เริ่ม 12:52, deadline ก่อน 13:00
- Task 2 Afternoon integrated adapter ตัด M1 ด้วย event `bar_end≤12:30` แล้วตรวจ actual `available_at≤12:50`; public history ต้องผ่านทั้ง receipt time และ source clock (ADVANC: US close+60 minutes; KBANK: observed date+2 calendar days at Bangkok midnight). Standalone model CLI ใช้ feature/admission cutoff เดียวที่ 12:30 และรับ `as_of` ในช่วง `[12:30,13:00)`; ให้ใช้กติกา adapter เมื่อเล่า integrated runtime
- max_yahoo_lag_seconds=1200 เป็น collector health setting. Model input ยังต้องผ่าน slot-specific event, receipt และ ingestion checks
- Task 3 runtime daily fields มาจาก `mt5_1m_derived_ohlcv` ตาม adapter requirement; feature formula ที่ใช้ daily OHLCV ไม่ได้แปลว่า runtime source เป็น official daily feed
- Task 3 Morning v9.2 primary มี 14 feature fields; bundle train_end 2026-10-21. Runtime predict โหลด fitted artifact; ไม่ fit preprocessing ใหม่

ตรวจเวลา/target/release ของ live week จาก configs/prediction_rounds.json, configs/live_market_data.json, src/live_fetcher/prediction/batch_e_adapters.py และ src/live_fetcher/model_bundles/batch_e/task3_v9/metadata.json ก่อนอ้างเป็นปัจจุบัน

## ขอบเขต

ตัวเว็บไม่เรียก provider, ไม่โหลด model weights, ไม่เชื่อม Supabase และไม่รัน inference. ปุ่ม Predict พาไป state ที่แสดง output ใน trace หรือ scenario ที่ฝังไว้. ตัวเลข/สถานะของ scenario simulations ติดป้ายว่าเป็นตัวอย่าง. Local readback แสดงเฉพาะ field ที่มีอยู่ใน local attempt และไม่ส่งข้อมูลออกจากเครื่อง

Bundle ไม่รวม raw/vendor market data, model weights, credentials หรือ generated run artifacts. Source paths ในเว็บชี้กลับไปยัง repository; เปิด source repository ควบคู่เมื่อต้องการเจาะ implementation. คำตอบเตรียมสอบอยู่ที่ [QA_TH.md](QA_TH.md).

