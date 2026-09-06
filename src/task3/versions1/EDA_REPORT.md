# EDA Report — Task 3 Phase 2

สรุปผลของ Phase 2 ตาม [`MODEL_DEVELOPMENT_GUIDE.md`](MODEL_DEVELOPMENT_GUIDE.md)
ตัวเลขทุกตัวในไฟล์นี้คัดมาจาก artifact ของ run จริงใน `data/processed/task3/eda/<RUN_ID>/`
ซึ่งถูก `.gitignore` เอกสารนี้จึงเป็นสำเนาที่ commit ไว้ให้ตรวจย้อนได้ ดู RUN_ID และ
code_version ของ run ที่อ้างถึงใน [`PHASE_LOG.md`](PHASE_LOG.md)

> **ขอบเขตของข้อมูลในเอกสารนี้**
> EDA เต็มรูปแบบและกราฟทั้งหมดมาจาก `train` เท่านั้น `valid` ใช้เฉพาะ diagnostic ที่
> ลงทะเบียนล่วงหน้า: row count/asymmetry, min/max ของ `close` และจำนวน/สัดส่วนแถวที่
> อยู่นอกช่วง train โดยไม่คำนวณ mean, return, delta, volatility หรือ autocorrelation
> **ไม่มีตัวเลขใดในเอกสารนี้คำนวณจากค่าใน `test.parquet`** — test ถูกตรวจแค่ checksum,
> จำนวนแถวและ schema ซึ่งทั้งสามอย่างอ่านจาก metadata ของไฟล์ ไม่ใช่จากค่าในแถว

---

## 1. Readiness — ข้อมูลที่ใช้คือชุดที่ทีม release จริง

| รายการ | ผล |
|---|---|
| SHA-256 ของ `train` / `valid` / `test` | ตรงกับ `split_checksums.json` ทั้ง 3 ไฟล์ |
| จำนวนแถว | train 3,404 · valid 601 · test 716 ตรงกับ `SPLIT_REPORT.md` |
| Schema | 18 คอลัมน์ เรียงลำดับตรงกันทั้ง 3 ไฟล์ |
| คอลัมน์ต้องห้าม | ไม่มี `adjusted_close`, `target`, `feature`, `split` ในไฟล์ใดเลย |
| `interval` | เป็น `1d` ทั้งหมดใน train และ valid |
| `is_complete` | เป็น `true` ทั้งหมดใน train และ valid |
| แถวในเขต blind test (`>= 2026-09-26`) | ไม่มีใน train และ valid |
| Primary key `(symbol, trade_date)` | ไม่ซ้ำ และไม่มีค่า null ในทั้งสอง split |

รวม **28/28 checks ผ่าน** บันทึกใน `data_readiness.json` → `checks`
(ระดับไฟล์ 4 ข้อ × 3 split และระดับค่า 8 ข้อ × 2 split ที่เปิดอ่านได้)

### test ถูกปิดผนึกอย่างไร

`load_split()` ใน `p02_data.py` ปฏิเสธ `test` ด้วย `SealedSplitError` — การปิดผนึกด้วยข้อตกลงอย่างเดียว
จะพังทันทีที่มีใครเพิ่มกราฟสักอัน จึงต้องทำให้ **เรียกไม่ได้ในระดับโค้ด**

ผลคือ check ระดับค่าของ test (interval, is_complete, blind test) ไม่ได้รันซ้ำใน Phase นี้
แต่**รับมาจาก release** ที่ผ่านการตรวจแล้ว บันทึกไว้ใน `data_readiness.json` →
`sealed_splits.test.inherited_checks` โดยอ้างอิง `split_quality.json` ของ artifact เดียวกัน
(`daily_interval_only`, `primary_key_unique`, `no_forbidden_columns`,
`chronological_windows`, `no_reserved_rows_in_outputs`, `both_symbols_in_each_split`
เป็น `true` ทั้งหมด และ checksum ของไฟล์ตรง จึงเป็นไฟล์เดียวกับที่ผ่าน check เหล่านั้นจริง)

ค่าจริงใน test จะถูกเปิดดูครั้งแรกที่ **Phase 10 เท่านั้น**

---

## 2. โครงสร้างช่องว่างระหว่างแถว (train)

`prev_gap_days` = จำนวนวันปฏิทินระหว่างแถวปัจจุบันกับแถวก่อนหน้าของ **symbol เดียวกัน**

| gap (วัน) | KBANK | ADVANC | ความหมาย |
|---:|---:|---:|---|
| 1 | 1,303 | 1,302 | วันทำการติดกัน |
| 2 | 31 | 32 | มีวันหยุดคั่น 1 วัน |
| 3 | 298 | 298 | ข้ามสุดสัปดาห์ |
| 4 | 49 | 50 | สุดสัปดาห์ + วันหยุด 1 วัน |
| 5 | 19 | 18 | สุดสัปดาห์ + วันหยุด 2 วัน |
| 6 | 1 | 1 | สงกรานต์ 2022 (แถวถัดไปคือ `2022-04-18`) |
| **รวม** | **1,701** | **1,701** | แถวแรกของแต่ละ symbol ไม่มี gap |

- ค่าเฉลี่ย 1.5026 วัน ค่ามัธยฐาน 1 วัน สูงสุด 6 วัน ทั้งสอง symbol
- สัดส่วนแถวที่ gap > 3 วัน = 4.06% ทั้งสอง symbol

> **ผลต่อการออกแบบ:** แถวไม่ได้ห่างเท่ากัน `lag` ทุกตัวใน Phase 5 จึงต้องนับเป็น
> **"แถวก่อนหน้า"** ไม่ใช่ "วันปฏิทินก่อนหน้า" และห้าม reindex เป็นปฏิทินรายวันแล้ว
> forward-fill เพราะจะสร้างแถวที่ไม่เคยมีการซื้อขายจริง

---

## 3. การกระจายของราคาและผลตอบแทน (train)

ช่วง `2016-08-25` ถึง `2023-08-25` · 1,702 แถวต่อ symbol

| สถิติของ `close` (บาท) | KBANK | ADVANC |
|---|---:|---:|
| mean | 159.15 | 192.47 |
| std | 39.46 | 19.75 |
| min | 70.75 | 142.00 |
| median | 152.00 | 191.50 |
| max | 242.00 | 240.00 |

| สถิติของ `close_t - close_(t-1)` (บาท) | KBANK | ADVANC |
|---|---:|---:|
| mean | −0.0370 | +0.0273 |
| std | 2.5954 | 2.5072 |
| min | −16.50 | −11.50 |
| max | +15.00 | +13.00 |

| ผลตอบแทนรายวัน (%) | KBANK | ADVANC |
|---|---:|---:|
| std | 1.8982 | 1.2728 |
| min | −14.78 | −6.22 |
| max | +17.08 | +6.63 |

**KBANK กับ ADVANC ต่างกันจริง** — KBANK มี std ของราคาเกือบ 2 เท่าของ ADVANC และ
ผลตอบแทนรายวันผันผวนกว่าราว 1.5 เท่า ขณะที่ **ขนาดของ delta ต่อวันกลับใกล้เคียงกันมาก**
(2.60 กับ 2.51 บาท) ความต่างจึงอยู่ที่ระดับราคา ไม่ใช่ขนาดการเคลื่อนไหวรายวัน

---

## 4. ราคาระดับ (level) กับส่วนต่าง (delta) มีพฤติกรรมต่างกันอย่างไร

| ตัวชี้วัด | KBANK | ADVANC |
|---|---:|---:|
| autocorrelation lag 1 ของ `close` | 0.9978 | 0.9919 |
| autocorrelation lag 1 ของ `delta` | 0.0173 | −0.0527 |
| ค่าเฉลี่ย `close` ครึ่งแรก → ครึ่งหลัง | 190.91 → 127.39 | 189.13 → 195.82 |
| ค่าเฉลี่ย `delta` ครึ่งแรก → ครึ่งหลัง | −0.0606 → −0.0135 | +0.0382 → +0.0165 |

- `close` มี autocorrelation เกือบ 1 และค่าเฉลี่ยเลื่อนตามเวลา (KBANK ตกจาก 190.91
  เหลือ 127.39 ในชุด train ชุดเดียว) — เป็น series ที่ระดับไม่นิ่ง
- `delta` มี autocorrelation แทบเป็นศูนย์ และค่าเฉลี่ยใกล้ 0 ในทั้งสองครึ่ง
- แปลว่า baseline "ทำนายเท่ากับราคาปิดเมื่อวาน" จะแข็งแรงมาก และ **Phase 4 ต้องพิสูจน์ให้ได้
  ด้วยตัวเลขจาก validation ว่าโมเดลชนะ baseline นี้จริง** ก่อนจะเลือก parameterization

---

## 5. Known limitations พร้อมตัวเลข

### 5.1 ช่วงราคาของแต่ละ split ต่างกัน

| Symbol | train | valid |
|---|---|---|
| KBANK | 70.75 – 242.00 | 119.00 – 164.00 |
| ADVANC | 142.00 – 240.00 | 195.00 – 304.00 |

**ข้อค้นพบที่สำคัญที่สุดของ Phase นี้:**

| Symbol | แถว valid ที่สูงกว่า max ของ train | สัดส่วน | `valid_max / train_max` |
|---|---:|---:|---:|
| KBANK | 0 / 289 | 0.0% | 0.678 |
| **ADVANC** | **113 / 312** | **36.2%** | **1.267** |

ราคาปิดของ ADVANC ใน valid สูงกว่าทุกค่าที่เคยเห็นใน train ถึง 36.2% ของแถว และจุดสูงสุด
สูงกว่า train max ถึง 26.7%

> **ผลต่อ Phase 4:** โมเดลที่ทำนาย **ระดับราคาโดยตรง** และ extrapolate ไม่ได้ โดยเฉพาะ
> Random Forest มีความเสี่ยงเมื่อ valid อยู่เหนือช่วง target ของ train เพราะ prediction ของมัน
> มาจากค่าเฉลี่ยใน leaf ส่วนการ parameterize แบบ **delta**
> (`close_(t-1) + model(features)`) ไม่มีเพดานระดับราคาแบบเดียวกัน เนื่องจากนำค่าที่โมเดลทำนาย
> ไปบวกกับราคาปิดก่อนหน้า
>
> นี่คือ **สมมติฐานที่ต้องทดสอบใน Phase 4 ไม่ใช่ข้อสรุป** — Phase 2 ให้ได้แค่เหตุผลว่า
> ทำไมต้องเตรียมทั้งสองแบบ การตัดสินต้องมาจากตัวเลข validation

### 5.2 valid ของสองหุ้นมีจำนวนแถวไม่เท่ากัน

ADVANC 312 แถว · KBANK 289 แถว · ต่างกัน 23 แถว — **มาจาก exclusion ที่ไม่สมมาตร
ของ dataset ไม่ใช่ข้อบกพร่องของการ split**

| ที่มา | จำนวน |
|---|---:|
| วันที่มีเฉพาะใน ADVANC | 24 |
| วันที่มีเฉพาะใน KBANK | 1 |
| อธิบายได้ด้วย `master_prices_v1.exclusions.jsonl` | 23 |
| ไม่อยู่ใน exclusion ledger (`2023-09-12`, `2023-10-11`) | 2 |

ในช่วง valid ledger บันทึก `PROVIDER_ZERO_VOLUME_UNRESOLVED` ไว้ KBANK 75 แถว
และ ADVANC 54 แถว อีก 2 วันที่ไม่อยู่ใน ledger มาจากแถว OHLC ผิดกฎ 4 แถวที่ถูก
quarantine ตั้งแต่ upstream ตาม `FINAL_REPORT_V1.md`

> **ผลต่อ Phase ถัดไป:** ห้าม join สอง symbol เข้าด้วยกันด้วย `trade_date` แล้วสมมติว่า
> แถวตรงกัน และห้ามสร้าง feature ที่อ้างอิงราคาของอีก symbol ในวันเดียวกัน เพราะ 25 วัน
> ในช่วง valid มีข้อมูลของ symbol เดียว

### 5.3 ข้อจำกัดอื่นที่ยอมรับแล้ว

- ไม่มีสถิติของ test ในเอกสารนี้โดยเจตนา จะปรากฏครั้งแรกใน Phase 10
- ไม่มีการรับประกันว่ามีแถวครบทุกวันทำการ ตามข้อ 2
- ตัดแถว OHLC ผิดกฎ 4 แถว และ zero-volume 145 แถว โดยไม่มี imputation

---

## 6. การตัดสินใจที่ Phase นี้ตอกหมุด

### 6.1 สร้าง 1 โมเดลต่อ symbol รวม 2 โมเดล ไม่ pool ข้าม symbol

**เหตุผล:**

1. ระดับราคาต่างกันคนละช่วง — KBANK ใน valid อยู่ที่ 119–164 ส่วน ADVANC อยู่ที่ 195–304
   โมเดลรวมจะต้องใช้ capacity ส่วนหนึ่งไปเรียน "นี่คือหุ้นตัวไหน" แทนที่จะเรียนกระบวนการราคา
2. ความผันผวนต่างกัน — std ของผลตอบแทนรายวัน KBANK 1.90% ADVANC 1.27%
3. แถวไม่ตรงกัน 25 วันในช่วง valid (ข้อ 5.2) การ pool จะทำให้ต้องตัดสินใจเรื่อง alignment
   ที่ไม่จำเป็น
4. ข้อมูล 1,702 แถวต่อ symbol เพียงพอสำหรับโมเดล tabular ขนาดนี้

### 6.2 EDA เต็มรูปแบบอ่าน train เท่านั้น · valid จำกัด diagnostic · test ปิดผนึก

การเลือก feature หลังจากเห็นกราฟของ valid หรือ test คือ leakage ที่ผ่านสมองคน
ซึ่ง automated test จับไม่ได้และย้อนกลับไม่ได้ valid จึงใช้เฉพาะ row count/asymmetry,
min/max ของ `close` และจำนวน/สัดส่วนแถวที่อยู่นอกช่วง train ตามรายการที่ลงทะเบียนไว้ก่อนรัน
ไม่มีกราฟหรือสถิติ mean/return/delta/volatility/autocorrelation จาก valid

---

## 7. สิ่งที่ Phase ถัดไปต้องรับไปทำต่อ

| Phase | สิ่งที่ต้องรับไป |
|---|---|
| 3 — Target | สร้าง target จาก master V1 ทั้งชุดก่อน apply boundary แถวแรกของ valid/test ต้องมี `close_(t-1)` · สถิติ delta ในข้อ 3 เป็นค่าอ้างอิงว่าคำนวณถูก |
| 4 — Baseline | baseline "ราคาปิดเมื่อวาน" จะแข็งแรงมากตามข้อ 4 · ตัวเลข extrapolation ในข้อ 5.1 เป็นเหตุผลหลักที่ต้องเทียบ level กับ delta ด้วยตัวเลขจริง |
| 5 — Feature | lag นับเป็นแถว ไม่ใช่วันปฏิทิน ตามข้อ 2 · `prev_gap_days` สูงสุด 6 วัน · ห้าม cross-symbol feature ตามข้อ 5.2 |
| 6 — Preprocess | scaler ต้อง fit บน train เท่านั้น และต้องรับได้ว่าค่าใน valid อยู่นอกช่วงของ train ตามข้อ 5.1 |
| 10 — Evaluate | เป็น Phase แรกที่เปิดดูค่าใน test ได้ |

---

## 8. Artifact ของ Phase นี้

```text
data/processed/task3/eda/<RUN_ID>/
├── run_manifest.json
├── data_readiness.json                        # checksum, schema, counts, checks, limitations, decisions
├── eda_train_summary.json                     # สถิติ train แยกตาม symbol
├── gap_distribution.json                      # ตาราง prev_gap_days แยกตาม symbol
└── plots/
    ├── close_history_train.png
    ├── close_distribution_train.png
    ├── daily_return_distribution_train.png
    ├── gap_distribution_train.png
    └── level_vs_delta_train.png
```

ทั้งหมดถูก `.gitignore` — รันคำสั่งนี้เพื่อสร้างใหม่

```bash
python -m src.task3.versions1.p02_data
```

เมื่อรันด้วย RUN_ID ใหม่ output ทุกไฟล์รวมทั้ง PNG **เหมือนเดิมทุก byte** เพราะ payload ไม่มี
`run_id` หรือเวลาอยู่ข้างใน และ figure ไม่ฝัง metadata ของเวลา ส่วน RUN_ID เดิมถูกปฏิเสธ
ก่อนเขียนไฟล์ใดเพื่อไม่ให้หลักฐานของ run ก่อนหน้าถูกเปลี่ยน
