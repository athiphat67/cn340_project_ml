# ชุดเตรียมตอบคำถาม: Data Engineer ตั้งแต่ข้อมูลถึง Metric

เอกสารนี้เป็น speaker notes ประกอบ [`data_engineer.html`](data_engineer.html) และเป็นแผนที่เปิดโค้ดเมื่อมีคำถามต่อ ใช้ภาษาในระดับเล่า flow ก่อน แล้วค่อยเปิด implementation เฉพาะจุด

> **วิธีเล่าอย่างซื่อตรง:** บอกให้ชัดว่าตัวอย่างเป็นข้อมูลสมมติ, replay หรือ evidence จาก run จริง อย่าเปลี่ยนผลการคำนวณย้อนหลังให้กลายเป็นหลักฐานว่า provider ส่งถึงเครื่องทัน cutoff

## สรุปสั้นหนึ่งนาที

> “งาน Data Engineer เริ่มจากรักษาข้อมูลต้นทางและตรวจว่าข้อมูลถูกต้องก่อนสร้างชุดที่ฝึกซ้ำได้ จากนั้นทำให้ target, feature, เวลา, หน่วย และ split ตรงกับสัญญาของโมเดล เมื่อโมเดลส่งกลับมา เราตรวจ bundle และต่อ adapter ให้รับ snapshot ตาม cutoff แล้วคืน output พร้อมที่มาและสถานะ เราเก็บแต่ละ attempt แยกจากการเลือกผล การส่ง และการ sync สุดท้ายรอ actual ที่ตรง target มาจับคู่ จึงคำนวณ metric และ baseline พร้อมจำนวนตัวอย่างกับข้อจำกัดได้”

## ภาพใหญ่: ใครรับผิดชอบอะไร

| ช่วง | ผู้รับผิดชอบหลัก | งาน Data Engineer ที่มองเห็นได้ |
|---|---|---|
| Source → Raw | Data engineering / provider owner | ระบุ source, symbol mapping, request window, receipt time, hash และเก็บต้นฉบับให้ย้อนตรวจได้ |
| Raw → normalized/master | Data engineering | ตรวจ schema/time/calendar/quality, บันทึก reject/quarantine, ทำ normalization และ lineage |
| Dataset → train | Data Engineer + model owner | ส่ง release/split/metadata ที่ชัด; model owner นิยาม target/features และเลือกแบบจำลองตาม protocol |
| Model bundle → runtime | Model owner ส่งมอบ; integration/Data Engineer รับ | ตรวจ artifact, versions, feature order, transforms, units, cutoff และ output contract; ทำ adapter |
| Live run → prediction | Runtime/Data engineering | Fetch/persist/readback, point-in-time snapshot, readiness, adapter execution และเก็บ per-slot attempt |
| Prediction → review | ผู้ใช้เลือก candidate; runtime/evaluator จัดเก็บและคำนวณ | รักษา identity, clocks, actual provenance, baseline pairing, metrics, coverage และ sync receipt |

Data Engineer ไม่ได้เปลี่ยน target, features, splits หรือ metric ของเพื่อนเอง หากต้องแก้ contract ให้เสนอทีมและเปลี่ยนเอกสาร/รุ่นร่วมกันก่อน

## 1. Historical data ก่อนฝึก

### 1.1 เริ่มจากสัญญาข้อมูล ไม่เริ่มจากการรวมไฟล์

ก่อน fetch ให้ตอบคำถามเหล่านี้ก่อน:

| คำถาม | ตัวอย่างคำตอบที่ต้อง pin |
|---|---|
| ใช้หุ้น/ตลาดอะไร | canonical symbol เช่น KBANK; source symbol อาจเป็น `KBANK.BK` หรือชื่อจาก MT5 |
| ราคาอะไร | raw close, adjusted close, provider close หรือ official close — อย่าถือว่าเท่ากัน |
| ความถี่อะไร | daily, 1-minute, 10-minute ฯลฯ; ห้ามนำ frequency ข้าม protocol โดยไม่อนุมัติ |
| เวลาแต่ละแถวแทนอะไร | bar open, bar end, trade date, provider publish/receipt/ingestion time |
| ช่วงข้อมูลและ session คืออะไร | start/end, timezone, SET calendar, auction/lunch/session boundary |
| Target/feature จะถูกสร้างเมื่อไร | target horizon, decision cutoff, price basis, feature availability |
| การใช้/เผยแพร่ข้อมูลอนุญาตไหม | source terms, attribution, raw retention/share restrictions |

Master เป็น release ที่มี schema, version, lineage และ quality evidence; การมี master ไม่ได้แปลว่า input ของทุกโมเดลครบ เพราะโมเดลอาจต้องใช้ intraday, peer, foreign-market, dividend/XD หรือ daily reference แยกต่างหาก

### 1.2 สอง historical paths ที่ไม่ควรเอามาปะปน

โครงการมี data artifacts หลายชุดและต่างจุดประสงค์:

1. **Daily historical path ใน repo นี้:** fetch Yahoo/SETSMART ตาม source policy → validate → normalize → reconcile → merge/build draft → point-in-time/release checks → approved versioned master และ split manifest
2. **Intraday M1 master path ใน repo ตรวจข้อมูลที่แยกต่างหาก:** Raw MT5 M1 → validate → สร้าง expected session grid → เติม missing bars ตาม policy พร้อม flags → preprocessed/master M1 + manifest/quality summary
3. **Runtime input:** ประวัติที่ persisted พร้อมข้อมูลสด/รอบปัจจุบัน ใช้สร้าง snapshot ตาม contract ของ release ไม่ใช่อ่าน historical master ทั้งก้อนโดยไม่มี cutoff

Daily release กับ M1 release เป็นคนละ artifact และอาจมี source, price basis, coverage, missing-data policy และความเหมาะสมต่อ target ต่างกัน ต้องบันทึก dataset version ที่ใช้กับแต่ละ experiment/model

### 1.3 ขั้น Raw → release และสิ่งที่ต้องเก็บ

| Stage | ทำอะไร | ไฟล์/ผลส่งต่อที่ควรเห็น | เมื่อไม่ผ่าน |
|---|---|---|---|
| Fetch/export | เรียก source หรือรับ export และเก็บ window/parameter | raw response/CSV/Parquet, run manifest, source/symbol, retrieved time, hash | บันทึก source error; ห้ามเติมค่าขึ้นเองเพื่อให้ดูครบ |
| Parse / validate | อ่าน schema/types/time, duplicates, OHLC/volume/range และ calendar | validation report, summary, anomaly/quarantine ledger | ปฏิเสธทั้ง run หรือ quarantine record ตาม stage contract; แสดงสาเหตุ |
| Normalize | เปลี่ยนชื่อ/ชนิด/เขตเวลาเป็น schema กลาง; ไม่สร้าง target | normalized version + field mapping + transformation manifest | สร้าง run/version ใหม่เมื่อเปลี่ยนขั้นตอน; raw ยังคงเดิม |
| Reconcile / merge | ใช้ source precedence, overlap, seam, corporate-action/calendar evidence | reconciliation, exclusions, accepted rows, lineage | anomaly ค้างใน warning/quarantine; gate อาจห้าม finalize |
| Build / release | สร้าง master, ตรวจ PK/schema/coverage/leakage/reproducibility | dataset, manifest, quality report, split artifact | ไม่ปล่อย release ถ้า required gate fail; บันทึกสถานะ BLOCKED/FAIL |
| Monitor / supersede | ตรวจ refresh, revision, drift, freshness และ contract change | monitor evidence + decision ว่าต้องออก version ใหม่ไหม | อย่าเขียนทับ release เดิม; change control เมื่อมี schema/source/policy drift |

คำว่า **immutable raw** หมายถึงไม่แก้เนื้อหาเดิม หากข้อมูลต้นทางเปลี่ยนให้เก็บ response/revision ใหม่พร้อมเวลาและ hash แล้วตัดสินผ่าน policy ว่า release ใหม่ต้อง supersede ของเดิมหรือไม่

### 1.4 Missing bars: เติมได้เมื่อใด และต้องเล่าอย่างไร

สำหรับ M1 master ของ external repo ที่กล่าวใน walkthrough: สร้าง grid เฉพาะเวลาซื้อขายที่ policy กำหนด; ช่องที่ไม่มี bar อาจ fill ด้วย close จริงล่าสุดก่อนหน้า, ตั้ง OHLC เท่ากับ close, volume/tick volume เป็นศูนย์ และติด `is_imputed=true` พร้อม `imputed_from_timestamp` หากไม่มี seed จริงให้ unresolved; ห้าม backward-fill ด้วยอนาคต และไม่สร้าง bar สำหรับ lunch/night/วันหยุด

ผลที่ต้องอธิบายทุกครั้ง:

- filled row ช่วยให้ index/window สม่ำเสมอ แต่ไม่ใช่การสังเกตราคาตลาด
- volume 0 เป็นค่าตาม fill policy ไม่ยืนยันว่าไม่มีการซื้อขาย
- rolling return, volatility, range หรือ volume feature อาจเปลี่ยนเมื่อมี filled rows
- ต้องแสดง observed/imputed/unresolved counts, longest gaps, seed lineage และช่วง partial snapshot
- การ fill ใน dataset ไม่ได้อนุญาตให้ runtime adapter มองแถวนั้นเป็น observed input โดยอัตโนมัติ; runtime มี quality/missingness contract ของตัวเอง

### 1.5 Dataset handoff ที่ทีมฝึกต้องได้รับ

อย่างน้อยให้ส่งต่อ:

- dataset/release identifier, symbol, source(s), price basis, interval และ timezone
- schema + data dictionary + unit ของแต่ละคอลัมน์
- coverage, exclusions, quarantine และ observed/imputed policy
- source manifests, hashes, transform versions และ lineage ไป raw input
- calendar/session และ cutoff semantics
- target/feature contract ที่ตกลงกับ model owner (หรือบอกชัดว่า DE ยังไม่ได้สร้าง target/features)
- split manifest ที่เรียงตามเวลา พร้อมขอบเขตและช่วง reserved/embargo ถ้ามี
- validation/reconciliation, point-in-time, leakage และ reproducibility evidence
- วิธี load/rebuild และ package/dependency versions ที่จำเป็น

อย่าส่งเพียง Parquet แล้วปล่อยให้ทีมเดา units, adjusted/raw basis, missing policy, target shift หรือ split boundary

## 2. Training: จาก dataset เป็นโมเดลที่รับมอบได้

### 2.1 นิยาม target กับ cutoff ก่อน features

ในโครงการมีหลาย protocol/รุ่น จึงไม่มี target หนึ่งแบบที่ใช้ได้ทุกที่:

| ตัวอย่าง runtime contract ปัจจุบัน (`cn340-two-round-v1`) | Target ที่ประกาศ |
|---|---|
| Task 2 Morning | `Up` เมื่อ observed M1 close ที่ boundary 12:30 สูงกว่า open ของ M1 ที่เริ่ม 10:00; ไม่เช่นนั้น `Not Up` |
| Task 2 Afternoon | official daily close รวม auction สูงกว่า approved open ของ M1 บ่ายแท่งแรกตั้งแต่ 13:55 หรือไม่ |
| Task 3 Morning | ราคาปิด session เช้าตรง boundary 12:30 หน่วย THB, raw |
| Task 3 Afternoon | official daily raw close รวม closing auction หน่วย THB |

นี่คือ contract รอบ runtime ที่ pin ใน `configs/prediction_rounds.json`; README ของ task หรือ archived model อาจอธิบาย target คนละ protocol ให้เปิดไฟล์ที่ model release อ้างก่อนตอบเสมอ อย่านำ previous-day daily close target จากงานเก่าไปแทน label ของรอบปัจจุบัน

กติกาที่ต้องรักษา:

1. ระบุ event/end time, received time, ingestion time และเวลาที่ feature รู้ได้จริง
2. เลือก feature จากข้อมูลที่มี ณ decision cutoff; target outcome อยู่หลัง cutoff และห้ามเข้า X
3. กำหนดปฏิทิน, lookback, missingness และ target joins ให้ deterministic
4. แบ่ง train → validation → test ตามเวลา; ไม่สุ่ม series
5. fit scaler/encoder/imputer/feature selection บน train เท่านั้น แล้วใช้ state เดิม transform validation/test/live
6. เลือก model/hyperparameter/threshold จาก validation; กัน test ไว้สำหรับรายงานสุดท้าย
7. เทียบ baseline ที่ตรง target/anchor และบันทึก sample population
8. บันทึก config, code revision, data release/hash, feature list/order, split/folds, seed, params, transforms, metrics และ run ID

### 2.2 Training artifacts ที่ runtime ต้องใช้ต่อ

model handoff ที่รันได้ควรบอกให้ครบ:

| รายการ | คำถามที่ต้องตอบ |
|---|---|
| Identity | task, symbol, round/horizon, model name/version, release ID |
| Feature contract | ชื่อและ order, dtype/shape, required/optional, null policy, unit |
| Transform state | scaler/encoder/imputer/clipping/selection ที่ fit แล้วและ fit split ที่มา |
| Target/output | target definition, threshold/probability หรือ raw price/return, currency/unit, tick rounding |
| Input contract | source/price basis/interval, lookback, cutoff, history and anchor requirements |
| Runtime | Python/framework/package versions, load entrypoint, hardware assumptions |
| Degraded path | fallback ที่อนุญาต, เงื่อนไขเปิดใช้, warning/model identifier; ห้ามเดาเอง |
| Provenance | dataset/config/code hashes, seed, train/valid periods และ approved release |
| Checks | load smoke test, feature parity/selftest, known input/output fixture และ expected tolerance |

น้ำหนักโมเดลอย่างเดียวไม่พอ เพราะ inference ต้องใช้ feature order และ fitted preprocessing state ตรงกับ training เสมอ

### 2.3 Readiness ของ model release

ก่อนเปิด release ให้ runtime ตรวจ: artifact path/hash โหลดได้; release registry map task × symbol × round ชัด; input/output fields, units และ target ตรง; transform state อยู่ครบ; dependencies ติดตั้งได้ใน environment ที่กำหนด; prediction fixture/self-check ผ่าน; fallback มีเอกสาร; rollout/revocation path ชัด การผ่าน readiness ไม่ได้พิสูจน์ว่า model ทำนายแม่น

## 3. Model handoff กับ Adapter

### 3.1 แยก adapter สองชั้น

| ชั้น | หน้าที่ | ตัวอย่าง |
|---|---|---|
| Source adapter | ดึง/อ่าน provider, แปลง field/timezone/unit และบันทึก source/receipt/revision | Yahoo/MT5/SETSMART ingest หรือ LocalProvider |
| Model adapter | แปลง snapshot กลางเป็น feature row/tensor ที่ release ต้องการ เรียก fitted transform/inference แล้วคืน result กลาง | Task 2 morning/afternoon และ Task 3 v9 adapters |

อย่าใส่ source polling, model feature logic, persistence และ metric สูตรทั้งหมดไว้ในฟังก์ชันเดียว มิฉะนั้นแยกสาเหตุ error หรือทดสอบ parity ยาก

### 3.2 Interface ในภาษาคน

```text
release = registry.resolve(task, symbol, round, as_of)
snapshot = build_snapshot(provider, slot, release.input_requirements, event_cutoff, receipt_cutoff)
prepared = adapter.prepare(snapshot, release)       # ตรวจ/จัดรูป input และ features
result = adapter.predict(prepared, slot)             # ใช้ model + fitted transform
attempt = persist(run_id, slot, result, diagnostics) # เก็บ success หรือ failure แยก slot
```

`prepare` ควรตรวจ coverage, identity, price basis, source mix, history, anchors, optional input และ model schema; `predict` ไม่ควรเลือก arbitrary latest data หรือ fit preprocessing ใหม่; result ควรประกอบด้วย output, actual model, release ID, input snapshot/hash, warning/fallback, relevant baseline anchor และ timestamps ตามที่ contract รองรับ

### 3.3 ตัวอย่างขอบเขตในโค้ด

- `InputRequirement` ระบุ source, symbol, interval, fields, units, quality, sessions, minimum records และ optionality
- `build_snapshot` กรอง event/received/ingested boundaries ก่อนเลือก latest eligible revision และตรวจ requirement/gaps; snapshot ได้ hash เพื่อระบุตัว input
- `build_batch_e_registry()` เชื่อม task/symbol/round ไป release และ adapter ที่ใช้จริง
- `Task2MorningAdapter`, `Task2AfternoonAdapter`, `Task3V9Adapter` แสดงว่า feature logic กับ fallback เป็น model-specific
- Source ที่ชื่อ Yahoo/MT5 อย่างเดียวไม่ได้บอกคุณภาพ/การยอมรับ; ตรวจ policy และ quality fields ของ requirement

## 4. Live Fetch → Readiness → Predict

### 4.1 เวลา contract ปัจจุบัน

`configs/prediction_rounds.json` pin contract `cn340-two-round-v1`, Asia/Bangkok และเวลาหลัก:

| รอบ | เตรียมข้อมูล | Event cutoff | Receipt cutoff | เวลาเริ่ม inference ตามสัญญา | Deadline exclusive |
|---|---:|---:|---:|---:|---:|
| Morning | 09:15 | ก่อน 09:20 | ก่อน 09:20 | 09:22 | ก่อน 09:30 |
| Afternoon | 12:45 | ถึงขอบเขต event 12:30 ตาม slot rules | ไม่เกิน 12:50 (snapshot รับ boundary นี้) | 12:52 | ก่อน 13:00 |

เวลานี้เป็น contract รุ่นปัจจุบันของสองรอบ อย่าสับสนกับ cutoff รุ่นเก่าที่มีในเอกสาร/experiment อื่น สำหรับบ่าย event bar ที่จบ 12:30 อาจรับภายหลังได้ถ้ายังผ่าน receipt cutoff; เวลา event กับ received คนละนาฬิกา การจัดประเภท deadline `cn340-local-first-v1` ระบุว่า deadline มีผลต่อ classification เท่านั้น จึงยังเก็บ late/replay output ได้ แต่ห้ามแสดงเป็น canonical on-time submission

#### Task 2: model path กับ cutoff ที่ adapter ใช้

| เส้นทาง | input/transform ที่ควรอธิบาย | ขอบเขตสำคัญ |
|---|---|---|
| Task 2 Morning · ADVANC ResNet | runtime ลอง ResNet-50 `close_to_close` shadow ก่อน; ค่า log-return ไม่คูณ 10,000; spectral map มี real, imaginary และ observed-fraction channels; ใช้ mean/std จาก checkpoint ไม่มี context scaler ใน path นี้ | wrapper ตรวจ coverage ของทั้ง close-to-close และ open-to-close maps ก่อนใช้ map close-to-close; ถ้าไม่มี forecast หรือเกิด handled error ให้เรียก signed-STFT fallback |
| Task 2 Morning · KBANK / ADVANC fallback | signed-STFT ใช้ log-return หน่วย bps; KBANK เพิ่ม open-to-close และ high-to-low channels; context ใช้ own-stock history และค่าที่ checkpoint เลือกพร้อม stored transforms | current morning adapter ใช้ input หุ้นเป้าหมาย; bank-peer aggregate ใน helper code ไม่ได้ต่อเข้า adapter เส้นทางนี้ |
| Task 2 Afternoon · integrated runtime | M1/peer bars ต้องมี `bar_end≤12:30` และ actual `available_at≤12:50`; ADVANC มี 12 public context values; KBANK มี 4×17 peer + 20 public = 88 context values พร้อม partial signal/mask | public rows ต้องผ่าน actual `available_at≤12:50` และ source clock ด้วย: ADVANC ใช้ US close +60 นาที (SP500/NASDAQ 16:00 NY, VIX 16:15 NY); KBANK ใช้ `observed_date+2 calendar days` ที่ 00:00 BKK. Standalone package CLI ใช้ feature/admission cutoff เดียวที่ 12:30 และรับ `as_of` ใน `[12:30,13:00)` จึงอย่าสับสนกับ adapter ที่รับ receipt ถึง 12:50 |

Task 2 feature table มี 7/43 **registry entries** ไม่ใช่ tensor width. Task 2 Afternoon `imputed_fraction` ใน peer block คำนวณ `(150−admitted_observed)/150`; เพราะ imputed rows ถูกตัดออก ค่านี้จึงแทนส่วนที่ไม่ admitted/missing ไม่ใช่จำนวน provider rows ที่ถูก flag ว่า imputed.

Task 3 feature formula ที่อ้าง daily OHLCV เป็นบทบาทของ input ใน feature definition. Runtime `Task3V9Adapter` รับ daily references แบบ `mt5_1m_derived_ohlcv` และ XD จาก `local_xd_evidence`; derived daily source ที่เห็นใน local trace เป็น `DEGRADED` และไม่ควรเรียก official daily feed.

### 4.2 ขั้นทำงานจริง

1. เลือก trade date/round/tasks/symbols และ mode (`PREVIEW`, replay หรือ LIVE path ที่รองรับ)
2. Fetch provider inputs แยกสถานะตาม source; normalize timestamps/fields; persist พร้อม source/retrieved/ingested/revision evidence
3. อ่านกลับจาก storage หรือส่งข้อมูลใน handoff ที่ระบุ และตรวจว่าได้ข้อมูลที่เก็บจริง
4. สร้าง readiness diagnostics ต่อ slot จาก release requirement: required fields, coverage, gaps, units, source quality และ history
5. `Predict` สร้าง point-in-time snapshot ต่อ slot; filter future/late/revision/source-policy violations
6. Resolve model release → `prepare` → fitted transform/features → `predict`
7. บันทึก attempt สำเร็จหรือ fail ต่อ slot พร้อม output/warning/reason, clocks, release และ snapshot provenance
8. แสดงให้ผู้ใช้เลือก candidate; การเลือกเป็น event แยกจาก inference
9. ถ้าเป็นการส่งผล ให้ส่งผ่าน delivery guard ที่ตรวจ round/time/input/identity/release ก่อน; local preview/replay ไม่ถูกแปลงเป็น live submission
10. sync เป็นงานอีกขั้น; ตรวจ payload hash กับ server receipt/readback ก่อนแสดงว่า sync สำเร็จ

### 4.3 Readiness status อ่านอย่างไร

| Status | ความหมายที่พูดได้ | สิ่งที่พูดไม่ได้ |
|---|---|---|
| `GOOD` | diagnostics ของ slot ผ่านตาม checks ที่รัน และยังไม่พบ warning ที่จัดเป็น degraded | ไม่ได้แปลว่า inference รันแล้วหรือ prediction จะถูก |
| `DEGRADED` | มี missingness/source-quality/substitution/fallback ที่อนุญาตให้ดำเนินต่อได้; ต้องอ่าน diagnostics | ไม่ได้แปลว่า output ผิดเสมอ หรือทุก missing field แทนได้ |
| `BLOCKED` | ข้อมูลหรือ contract ที่จำเป็นของ slot ทำให้ไม่พร้อมต่อ; อ่าน reason ราย field | ไม่ได้บังคับให้ slot อื่นทั้งหมดหยุด |

Readiness-only **ไม่เรียก model inference**; Predict เป็นอีก action และพยายามแต่ละ slot แยกกัน บาง runtime preflight เป็น advisory ส่วน snapshot/model contract ยังคุมการยอมรับจริง อย่าตีความแค่สีรวมโดยไม่เปิด reason

### 4.4 Error behavior ที่ควรเล่า

| ปัญหา | ตำแหน่งพบ | การตอบสนองที่ควรเห็น |
|---|---|---|
| Provider timeout / error | fetch/source adapter | source status/เหตุผล; แหล่งอื่นอาจยังผ่าน, run เป็น partial/failed ตามผลรวม |
| Schema/units/price basis ผิด | validation/snapshot contract | ปฏิเสธข้อมูลนั้น; อย่า cast/แปลงเองโดยไม่บอก |
| Required coverage/gap/history ขาด | snapshot/adapter prepare | block slot พร้อม reason; ไม่สร้าง output จาก input ไม่ครบ |
| Optional field หาย | adapter | ใช้ fallback/default ได้ต่อเมื่อ model code ระบุ; เก็บ actual model + warning |
| Revision ใหม่รับหลัง cutoff | snapshot selector | เลือกเฉพาะ revision ที่ยังผ่าน boundary; late revision ไม่ลบ revision เก่าที่ eligible |
| Inference exception / invalid output | model adapter/runner | failed slot attempt พร้อม error category; slot อื่นยังเก็บผลได้ |
| Local DB write/readback fail | persistence | แยกจาก model inference; export/retry save เดิมเมื่อมีข้อมูลในหน่วยความจำ |
| Delivery guard fail | delivery validator | BLOCKED/HELD พร้อม reason; no false claim of submission |
| Hosted sync/hash/readback fail | outbox/sync | FAILED + retryable outbox; dashboard receipt ยังไม่อ้างว่าผ่าน |
| Actual not published yet | evaluator | pending; ไม่เขียน error/correctness ศูนย์ |

Error ควรผูกกับ `stage × source × slot × run/attempt` และ sanitized reason ที่ช่วยตามต่อ ไม่ dump credentials/raw provider response ลง log

## 5. หลัง Predict: Attempt → Candidate → Delivery/Sync

| คำ | ความหมาย |
|---|---|
| Run | การขอประมวลผลชุดหนึ่ง มี ID และเวลาเริ่ม/จบ |
| Attempt | ผลหรือเหตุผล fail สำหรับ task × symbol × round; rerun ใหม่เป็น attempt ใหม่ |
| Candidate | attempt ที่ผู้ใช้เลือกเป็นผลสำหรับ target slot; เก็บ selection event/time แยก |
| Export | นำ local evidence ออกเป็นไฟล์/JSON; ไม่แปลว่า server รับแล้ว |
| Delivered/submitted | มีผลรับจากช่องทางเป้าหมายและหลักฐานตาม contract; local created_at อย่างเดียวไม่พิสูจน์ |
| Synced | Hosted รับ payload, hash/identity ตรง และ readback receipt ผ่าน |
| Scored | มี selected candidate และ actual ที่เข้าคู่ตาม target definition แล้ว |

การรันซ้ำไม่ควรเขียนทับ attempt เดิม; retry การบันทึก/ส่งข้อมูลเดิมควรใช้ idempotent identity หรือ outbox เดิมตามระบบ การแก้ candidate เป็น event ชี้ attempt อื่น ไม่แก้ค่าคำทายด้วยมือ

เวลาอย่างน้อยที่ต้องแยก: event/bar end, received, ingested, inference start/end, local save, candidate output time, candidate recorded time, delivery attempt/receipt, sync attempt/server receipt และ actual receipt. Store UTC timezone-aware แล้วแสดง ICT; timestamp proxy เช่น file mtime ต้องติดป้าย proxy

## 6. Actual, baseline และ metrics

### 6.1 จับ actual ให้ตรง target

Target ต้องได้ actual ตาม definition และ source policy ของ release:

- Morning actual ใช้ observed M1 bar ที่จบตรง 12:30; ต้องครบ ไม่ imputed และรับหลัง event จบ
- Afternoon official final ใช้ SET daily close ของวันนั้นที่รวม auction; ก่อน official มาอาจมี provisional late M1 เฉพาะเมื่อ policy ยอมรับ bar/time/source นั้น
- official actual ที่มาทีหลัง append outcome/evaluation revision; เก็บ provisional evidence เดิมไว้
- หา actual ไม่เจอให้ pending พร้อมเหตุผล; ห้ามแทนด้วย bar ใกล้เวลา หรือเอา actual จากวันอื่น

Task 2 label ใช้ actual/reference pair ตาม contract; Task 3 ใช้ numeric actual raw THB ตรง target. Actual ไม่ได้มาจากการรัน prediction ใหม่

### 6.2 เลือก candidate และ cohort ก่อนคิดคะแนน

หนึ่ง observation คือ unique `(contract, target date, task, symbol, round, cohort)` ตาม evaluator policy ไม่ใช่ทุก run/attempt. Metrics ต้องเลือก attempt จาก selection event; ห้าม first/latest run โดยอัตโนมัติ

แยกอย่างน้อย:

- at-deadline cohort — มี selection event ชี้ attempt ที่ `candidate_at` ก่อน deadline และไม่ใช่ historical replay; `recorded_at` ของการเลือกเป็นหลักฐานอีกเวลาและอาจเกิดภายหลัง จึงไม่พิสูจน์ว่ากดเลือกหรือส่งมอบทัน deadline
- flexible/current — output ก่อน deadline และ selection ก่อนรู้ actual ตามเวลารับ actual
- late/replay/retrospective — output หรือ selection มี clock evidence หลังขอบเขต หรือเป็น replay
- actual source/finality — provisional กับ final คนละ profile/revision
- model release กับ actual model — fallback อาจต่างจาก primary
- input path/source profile — แสดง quality/substitution และ timing ตาม evidence

หาก evidence เวลาไม่ครบ ให้ติดป้าย unknown/proxy/reconstructed; ห้ามแสดงเป็น blind on-time prediction

### 6.3 Metric ที่ตอบได้

| Task/metric | สูตร/ความหมาย | ต้องระบุ |
|---|---|---|
| Task 2 correctness | `1[predicted label = actual label]`; Accuracy = correct / N | N, target cohort, confusion matrix; F1/precision/recall อาจ undefined เมื่อ denominator/class ไม่มี |
| Task 2 baseline | Accuracy(model) เทียบ Always Not Up ตาม percentage points | paired population เดียวกัน; ระวัง class imbalance |
| Task 3 signed error | `eᵢ = predictionᵢ − actualᵢ` | หน่วยบาท; เครื่องหมายบอกทายสูง/ต่ำ |
| Task 3 MAE | `Σ|eᵢ| / N` | บาท; ให้น้ำหนัก errors แบบเชิงเส้น |
| Task 3 RMSE | `sqrt(Σeᵢ² / N)` | บาท; ลงโทษ error ใหญ่เพิ่ม |
| Task 3 baseline | no-change/anchor ตาม round และ approved evidence | paired N ต้องตรงกับโมเดล; ห้ามสร้าง anchor จาก target actual |
| Coverage | จำนวน slots มี output/candidate/actual เทียบ slot ที่คาดหวัง | อย่ารวม coverage เป็น accuracy |

N น้อยยังรายงาน metric ที่คำนวณได้พร้อมป้าย descriptive/small sample; metric ไม่มี denominator ให้ null พร้อมเหตุผล ไม่เขียน 0. Missing actual ยังเป็น pending และไม่อยู่ใน scored N

### 6.4 Dashboard / output bundle

Dashboard สรุปค่า ไม่แทน raw evidence ต้นทาง ควรไล่กลับจาก metric row ไป candidate/attempt, actual revision, baseline, model release, snapshot/source profile และเวลาได้ CSV/XLSX export ต้องคง missing values เป็น blank และบอก population/cohort ไม่สร้างข้อมูลที่ขาดให้ดูครบ

## 7. คำถามที่อาจารย์อาจถามและคำตอบสั้น

### “งานของคุณคืออะไร?”

ผมทำให้ข้อมูลที่เข้าระบบตรวจที่มาและเวลาได้ แล้วต่อ data contract จากทีมโมเดลไปสู่การทำนายจริง เก็บ attempt พร้อมหลักฐาน และประเมินจาก actual ที่ตรง target

### “ทำไมไม่ส่ง raw CSV ให้ train เลย?”

Raw แต่ละ source มี schema, timezone, session, units, anomalies และ revisions ของตัวเอง การ validate/normalize/reconcile ช่วยให้ dataset สม่ำเสมอและรู้ที่มา; เก็บ raw ไว้เพื่อ rebuild/audit ไม่แก้ต้นฉบับ

### “ถ้าข้อมูลมีช่องว่าง เติมไหม?”

ขึ้นกับ stage policy และ contract บาง historical M1 release เติม previous observed close พร้อม `is_imputed`/seed provenance; daily pipeline อาจ quarantine/exclude ตามเหตุผล; runtime อาจต้อง block, tolerate หรือใช้ model fallback การ fill ทุก stage ด้วยกฎเดียวกันผิด

### “จะป้องกัน leakage ยังไง?”

แยก event time ออกจาก received/ingested time, pin decision cutoff, ตัดข้อมูลหลัง cutoff ก่อนสร้าง feature, สร้าง target แยกจาก X, split ตามเวลา และ fit learned preprocessing จาก train เท่านั้น จากนั้นตรวจ parity ระหว่าง training กับ inference และเก็บ release/config/hash เพื่อ audit

### “ตอน train ใช้ test เลือกโมเดลได้ไหม?”

ไม่ได้ Validation ใช้เลือก features/model/hyperparameters/threshold ตาม protocol; test เก็บไว้ final reporting. ถ้า test ถูกเปิดดูเพื่อปรับ design แล้ว ชุดนั้นไม่ใช่ untouched test อีก

### “Model bundle ต้องส่งอะไรนอกจาก weights?”

Task/symbol/round, release ID, feature order/shape/units, fitted preprocessing, target/output contract, cutoff/input requirements, dependencies, fallback behavior, provenance/hashes และ self-check fixture

### “Adapter ทำอะไร?”

แปลง admitted snapshot ไปเป็น inputs/features ที่ model release ต้องการ เรียก fitted transform และ inference แล้วคืน typed result พร้อม release/input provenance และ diagnostics; adapter ไม่ควร fit scaler ใหม่หรือเดา column order

### “Readiness GOOD คือโมเดลทำนายแล้วหรือยัง?”

ยัง Readiness-only สรุป diagnostics; Predict เป็น action แยกและบันทึก per-slot attempt. GOOD ก็ไม่รับรองว่า prediction ถูก

### “ถ้า Yahoo ขาดแต่ MT5 มาครบ ระบบทำอย่างไร?”

ดู `InputRequirement` ของ release ว่า Yahoo จำเป็นหรือ optional และดู adapter รองรับ substitution/fallback หรือไม่ ถ้า optional และ code ระบุ path ระบบอาจทำนายแบบ degraded พร้อมเตือน; ถ้า required ก็ block slot ด้วย reason

### “ทำไมแถวที่ bar จบก่อน cutoff ใช้ไม่ได้?”

เพราะเวลา event อย่างเดียวไม่พอ ต้องรู้ด้วยว่า provider/ระบบรับและบันทึกเมื่อไร Contract แยก event cutoff, receipt cutoff และ ingestion boundary เพื่อป้องกันข้อมูลที่รู้หลังเวลาทำนาย

### “รัน late ยังได้ผลไหม?”

local preview/replay อาจได้ output พร้อมเวลาจริงและ late/replay classification; การได้ output ไม่ได้ทำให้มันกลายเป็น canonical on-time delivery

### “Predict สำเร็จแต่ sync error ถือว่าสอบไม่ผ่านไหม?”

เป็นคนละ stage inference อาจสำเร็จแต่ persistence, selection, delivery หรือ sync ล้มเหลว ต้องรายงานสถานะที่เกิดจริงและ retry เฉพาะ stage เดิมตาม identity/outbox policy

### “ถ้ายังไม่มี actual จะวัดคะแนนอย่างไร?”

ยังไม่ให้คะแนน slot นั้น เป็น pending พร้อม reason เมื่อ actual ที่ตรง target มาถึงจึง join และสร้าง evaluation revision

### “โมเดลดีขึ้นเท่าไรเทียบ baseline?”

ตอบจาก candidate ที่เลือก, actual/source revision และ baseline บน paired target population เดียวกัน พร้อม N/cohort/model release ถ้าข้อมูลไม่ครบก็รายงาน unavailable/null พร้อมเหตุผล; ไม่หยิบคะแนนคนละ sample มาเทียบ

### “หน้า HTML คือ live system หรือเปล่า?”

หน้าเว็บเป็น offline walkthrough และ scenario player ไม่เรียก provider, model หรือ database ตอนกดปุ่ม. Bundle ฝัง local PREVIEW readback หนึ่งรายการที่อ่านจาก local workbench ด้วย GET ก่อนสร้างเว็บ: ADVANC · Task 3 Morning · 2026-11-13. Record แสดง output 342 THB, baseline 343 THB, input DEGRADED, freshness PASS, snapshot/release/hash และ diagnostics. สไลด์ล่าสุดแสดง reconstructed snapshot ซึ่งเป็น evidence คนละชุดกับ persisted preview; อย่ารวมสองชุดเป็น run เดียวโดยไม่มี output/hash ที่ตรงกัน. Attempt นี้ไม่มี raw selected rows และ numeric feature vector. Bundle ไม่ได้ capture actual, candidate-selection, delivery, sync หรือ evaluation records จึงไม่คำนวณ metric ในหน้าเว็บ; การไม่อยู่ใน bundle ไม่ได้ยืนยันว่า workbench ไม่มี record เหล่านั้น. ต้องตอบว่า feature values ของ attempt นี้เรียกคืนจาก record ไม่ได้.

## 8. จุดเปิด source code เมื่อตอบคำถาม

เปิดไฟล์เหล่านี้จาก root ของ repository ตามเรื่องที่อาจารย์ถาม:

| เรื่อง | จุดเริ่ม | สิ่งที่ยืนยันได้ |
|---|---|---|
| กติกาทีม / leakage | `AGENTS.md`, `README.md`, `CONTRIBUTING.md` | chronological splits, train-only transforms, test discipline, reproducibility |
| data zones / source policy | `data/README.md`, `data/docs/DATA_SOURCES.md`, `data/docs/DATA_DICTIONARY.md` | Raw/processed/prediction roles, sources, fields, units |
| daily ingestion | `src/data_ingestion/daily/fetch_yahoo_daily.py`, `fetch_setsmart_eod.py`, `validate_*.py`, `normalize_*.py`, `reconcile_phase6.py` | Provider fetch, quality gates, normalization, reconciliation |
| master/release/split | `src/data_ingestion/master/merge_sources.py`, `build_master_dataset.py`, `point_in_time_acceptance.py`, `release_master_dataset.py`, `split_master_dataset.py` | Draft, PIT gate, reproducible release, split outputs |
| intraday historical M1 | external `CN340_stock_data_validate/src/build_master_1m.py` | Session grid, observed/fill flags, manifests; read its current README too |
| round target/time | `configs/prediction_rounds.json`, `configs/local_first_policy.json` | Four targets, event/receipt/inference/deadline clocks, timing classification |
| Task 2 training example | `src/task2/v2_arch/pipeline.py`, `split.py`, `features.py`, `target.py`, `run_experiment.py` | Load/split/features/target, scaler fit, train/validation and saved bundle |
| Task 3 feature/training method | `src/task3/versions3/docs/00_INDEX.md`, `02_prediction_spec_task3_v3.md`, `pipeline/build/{cutoff,sample,target,transforms}.py`, `pipeline/stages/{build,develop,audit}.py` | PIT cutoff, sample/target/features/transforms and governed stages; use method docs/code only while v4 embargo is active |
| Snapshot admission | `src/live_fetcher/prediction/input_snapshot.py` | Time boundaries, revision choice, contract/quality/coverage checks, hash |
| Model registry/adapters | `src/live_fetcher/prediction/batch_e_adapters.py`, `model_adapters.py` | Requirements, adapter prepare/predict, output metadata/fallback |
| Fetch/persist/run | `src/live_fetcher/operations/workbench.py`, `local_data.py`, `local_fallback.py` | Fetch statuses, readback, run/slot failure and saved attempts |
| Delivery / sync | `src/live_fetcher/operations/workbench_delivery.py`, `workbench_sync.py` | Delivery guards, hash, hosted readback, retry status |
| Actual + metrics | `round_outcome_preview.py`, `workbench_evaluation.py`, `api/metrics.py` | Actual finality/revisions, candidate selection, pairing, metrics and pending reason |
| Human walkthrough | `docs/DATA_ENGINEERING_SYSTEM_WALKTHROUGH_TH.md`, `docs/archive/LOCAL_FIRST_PREDICTION_FINAL_SPEC.md`, `src/live_fetcher/README.md` | System narrative, operational decisions and known limitations; check current code/config for timing details |

เมื่อ source code กับ narrative doc ขัดกัน ให้อ้าง contract/config และ implementation ที่ release ปัจจุบันใช้ พร้อมแจ้งว่ามีเอกสารเก่า ไม่เลือกตัวเลขเวลาจากความจำ

## 9. ข้อจำกัดและสิ่งที่ห้ามอ้างเกินหลักฐาน

- Historical master กับ current runtime snapshot มีวงจรชีวิตและ eligibility คนละแบบ
- Source provider, freshness, completeness และ official quality เป็นคุณสมบัติแยกกัน
- `imputed` ≠ `observed`; source policy ที่ยอมรับ ≠ official/verified
- Model selected/inference success ≠ candidate selected ≠ submitted on-time ≠ synced ≠ scored
- `server_received_at` ยืนยันการ sync/readback ของระบบนั้น ไม่ยืนยันการส่งงานให้อาจารย์ทัน
- Replay ที่ download ภายหลังไม่พิสูจน์ว่าเครื่องมีข้อมูลนั้นก่อน cutoff
- Baseline reconstruction ภายหลังไม่พิสูจน์ว่า anchor อยู่ใน snapshot ตอนทำนาย
- RMSE/MAE น้อยลงบน N เล็กเป็น descriptive evidence; ต้องแสดง N, pairing, cohort และ uncertainty ที่ protocol รองรับ
- การเทียบข้าม task/version ต้อง target, cutoff, source, preprocessing, price basis, population และ metric definition ตรงกัน
- ระหว่าง Task 3 v4 freeze ห้ามเปิด/ใช้ผลหรือ artifacts v1–v3 ที่ถูก embargo; ถ้าต้องการเปรียบเทียบ ให้รอ design/results lock และการอนุญาตตามกติกาทีม

## 10. หลักฐานใน local PREVIEW และวิธีเดินตอบ

หน้าเว็บฝัง readback จาก GET /api/rounds ที่ local workbench สำหรับ slot นี้:

| Field | ค่าที่บันทึก | สิ่งที่สรุปได้ |
|---|---|---|
| Contract / target | cn340-two-round-v1 / task3-morning-close-1230-thb-v1 | output ที่คาดคือราคาเช้า 12:30 หน่วย THB raw |
| Slot clock | เตรียม 09:15, event/receipt cutoff ก่อน 09:20, inference เริ่ม 09:22, deadline ก่อน 09:30 | contract ของรอบ; ไม่ใช่เวลาที่ attempt นี้ถูกเรียก |
| Attempt execution | LOCAL_PREVIEW, เริ่ม 09:11 ICT | เป็น preview ก่อน inference schedule; อย่าใช้เป็นหลักฐานว่าทำนาย/ส่งจริงตามรอบ |
| Snapshot as-of | 09:10:52 ICT; event/receipt cutoff ของ attempt เท่ากับเวลานี้ | input ที่ attempt เห็นถูกจำกัดไว้ตามเวลาและมี snapshot_id |
| Release / estimator | task3-v9.2-morning-huber-lite-2026-11-11 / huber_lite | identity ของ bundle และโมเดลที่รัน |
| Baseline / output | 343 / 342 THB | baseline no-change และราคาทำนายที่ถูก tick-round แล้ว |
| Freshness / quality | PASS / DEGRADED | เวลาที่ตรวจผ่านและ source quality เป็นคนละมิติ |
| Eligibility | verified_live_eligible=false, LOCAL_EXPERIMENTAL_ONLY | ผลนี้ไม่ใช่ canonical LIVE submission |
| Actual / metrics | ไม่ได้ capture ใน bundle | หน้าเว็บไม่คำนวณ metric; ไม่ใช่ข้อสรุปว่า workbench ไม่มี actual/evaluation |

การอ่าน diagnostics ของ attempt นี้พบ M1 target history 10,714 records จาก pi_securities_mt5, records ถูกติด quality เป็น degraded แต่ผ่าน source requirement ของ adapter; ไม่มี imputed record. External daily history เป็น 415 records รวมหลาย symbol; same-day ^N225 และ ^HSI มี event/receipt ใน run ที่เลือก. เวลา receipt ของ HSI อยู่ที่ 09:09:52 ICT และ snapshot ถูกสร้างเวลา 09:10:52 ICT. ดูรายละเอียดต่อ source ใน state Readiness และ Freshness + cutoff ของเว็บ

ลำดับที่แนะนำเมื่อตอบอาจารย์:

1. เริ่มที่ InputRequirement: source, symbol, interval, fields, unit, lookback, minimum rows, optionality และ quality
2. เปิด input_diagnostics: observed/degraded/imputed counts, source acceptance, latest event และ receipt
3. เทียบ event/received/ingested กับ cutoff ของ slot; อธิบายว่า collector health threshold 1,200 วินาทีเป็นอีกตัวชี้วัด
4. เปิด release metadata และ feature registry ตาม round; แสดง formula, source, known time และ field order
5. เปิด attempt output: actual model, anchor, baseline, predicted THB, snapshot ID และ model hash
6. ปิดท้ายด้วย persistence/selection/delivery/actual/metrics โดยระบุ stage ที่มีและไม่มี evidence

สำหรับ live-week attempt ใหม่ ใช้ python3.11 docs/data_engineer_demo/demo.py --capture-local YYYY-MM-DD --task task3 --symbol ADVANC --round morning --site. คำสั่ง capture อ่าน slot/history ที่บันทึกแล้วด้วย GET บน 127.0.0.1:7860; ไม่ได้รัน fetch/predict. หากอาจารย์ต้องการ numeric feature vector ของ run จริงครบทุก column จะต้องเพิ่มการเก็บ sanitized feature vector และ feature-builder version ใน attempt evidence ตาม change control; ปัจจุบันเว็บแสดง formula/schema และระบุช่องว่างนี้ตรง ๆ.

