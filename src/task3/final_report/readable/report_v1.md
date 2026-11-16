# Task 3 v1 — ทายราคาปิดวันนี้จากข้อมูลรายวัน: ไม่มีโมเดลไหนชนะ "ราคาปิดเมื่อวาน"

| รายการ | ค่า |
|---|---|
| หุ้น | KBANK, ADVANC (โมเดลแยกหุ้นละตัว) |
| สิ่งที่ทาย | ราคาปิดทางการ (raw) ของ **วันเดียวกัน** หน่วยบาท ทายตอน 15:45 ส่งก่อน 16:00 |
| ข้อมูล | ราคารายวัน Final Master V1 (Yahoo) 2016-08-25 – 2026-08-25 |
| สถานะ | ทำถึง Phase 9 · **ไม่เคยเปิด test** (Phase 9 ไม่ผ่านหนึ่งข้อ) |
| ช่วงทำงาน | 2026-08-26 – 2026-08-29 |
| แหล่งตัวเลข | [`PHASE_LOG.md`](../../versions1/PHASE_LOG.md) · [`MODEL_SELECTION.md`](../../versions1/MODEL_SELECTION.md) · [`ACCEPTANCE_CRITERIA.md`](../../versions1/ACCEPTANCE_CRITERIA.md) · [`EDA_REPORT.md`](../../versions1/EDA_REPORT.md) |


---

## 0. TL;DR

- **คำถาม**: ข้อมูลราคารายวันย้อนหลังช่วยทายราคาปิดวันนี้ได้ดีกว่าการทายว่า "ราคาปิดวันนี้ = ราคาปิดเมื่อวาน" (naive) หรือไม่
- **ผล**: ไม่ — Ridge, Random Forest, Gradient Boosting และ MLP ไม่มีตัวไหนผ่านเกณฑ์ที่ตั้งไว้ก่อนทดลอง ระบบจึงเลือก **naive** ตามกฎ
  (validation MAE: ADVANC 2.4071 บาท, KBANK 1.2993 บาท, skill 0)
- **ทำไม**: ณ 15:45 ยังไม่มีข้อมูลของวันนั้นเลย และส่วนต่างราคารายวันเกือบเป็นสัญญาณสุ่ม (autocorrelation ≈ 0) การเพิ่ม feature ทำให้แย่ลง
- **ข้อจำกัดหลัก**: test ไม่เคยถูกเปิด เพราะการตรวจ leakage ข้อ shuffled-target ไม่ผ่านบน ADVANC — ซึ่งน่าจะเป็นเกณฑ์ที่เข้มเกินจริง ไม่ใช่ leakage

## 1. ปัญหาและเป้าหมาย

- **โจทย์**: ทายราคาปิดทางการของ SET วันเดียวกัน ตอน 15:45 ส่งก่อน 16:00 (Asia/Bangkok)
- Phase 1 พบว่า **ณ 15:45 ยังไม่มีแท่งรายวันของวันที่กำลังทาย** feature ทุกตัวจึงมาจากวันก่อนหน้าเท่านั้น โจทย์จริงจึงกลายเป็น "ทายราคาปิดวันนี้จากข้อมูลถึงเมื่อวาน"
- **เกณฑ์ความสำเร็จ (ตั้งก่อนทดลอง, 2026-08-26)**: โมเดลต้องผ่าน 3 ประตูพร้อมกันต่อหุ้น
  1. สถิติ: circular moving-block bootstrap ของ (|e_naive| − |e_model|) 2,000 รอบ block 5 วัน seed 42 · ขอบล่าง CI 95% > 0
  2. ใช้ได้จริง: validation skill ≥ 2% เทียบ naive
  3. ความนิ่ง (บน 5 train fold): median skill ≥ 2% · บวกอย่างน้อย 4/5 fold · SD ข้าม seed ≤ 0.02
  - ถ้าไม่มีใครผ่าน → ใช้ naive (กฎนี้ล็อกไว้ก่อนเห็นผล)
- **ทำไมต้องใช้ ML**: ไม่จำเป็น — v1 ตั้งใจวัดว่า ML เพิ่มอะไรเหนือ naive ได้หรือไม่ ผล "naive ชนะ" นับเป็นคำตอบที่ถูกต้อง

## 2. ข้อมูล

| รายการ | ค่า |
|---|---|
| แหล่ง | Final Master V1 (Yahoo) |
| จำนวนแถว | 4,721 (KBANK 2,349 · ADVANC 2,372) |
| แถวที่ตัด | OHLC ผิดกฎ 4 แถว · volume เป็นศูนย์ 145 แถว · **ไม่เติมค่า ไม่ forward-fill** |
| หน่วยตัวอย่าง | 1 แถว = 1 หุ้น × 1 วันซื้อขาย |

**การแบ่งข้อมูล (ตามเวลา)**

| ชุด | ช่วง | แถว |
|---|---|---:|
| train | 2016-08-25 – 2023-08-25 | 3,404 |
| valid | 2023-08-26 – 2025-02-25 | 601 (KBANK 289 · ADVANC 312) |
| test (ปิดผนึก) | 2025-02-26 – 2026-08-25 | 716 |

**EDA ที่มีผลต่อการตัดสินใจ** (คำนวณจาก train เท่านั้น — [EDA_REPORT](../../versions1/EDA_REPORT.md))

| สิ่งที่พบ | ตัวเลข | ผลต่อการออกแบบ |
|---|---|---|
| ราคาระดับไม่นิ่ง | autocorr lag 1 ของราคาปิด 0.998 / 0.992 · KBANK ค่าเฉลี่ยตกจาก 190.9 เป็น 127.4 ใน train | naive จะแข็งแรงมาก |
| ส่วนต่างรายวันแทบสุ่ม | autocorr lag 1 ของ delta 0.017 (KBANK) / −0.053 (ADVANC) | ต้องเทียบ "ทายระดับ" กับ "ทายส่วนต่าง" |
| ADVANC ใน valid สูงกว่าที่ train เคยเห็น | 113/312 แถว (36.2%) สูงกว่า max ของ train | โมเดลต้นไม้ที่ทายระดับราคาตรงจะ extrapolate ไม่ได้ |
| สองหุ้นมีวันไม่ตรงกัน 25 วันใน valid | มาจากการตัด zero-volume ที่ไม่สมมาตร | ห้าม join สองหุ้นด้วยวันที่ · แยกโมเดลรายหุ้น |
| วันห่างไม่เท่ากัน | gap 1–6 วันปฏิทิน | lag นับเป็น "แถวก่อนหน้า" ไม่ใช่วันปฏิทิน |

ภาพประกอบ: [ราคาปิดใน train](../../versions1/eda_images/01_close_history_train.png) ·
[ภาพรวมการแบ่งข้อมูล](../../versions1/eda_images/13_split_overview_metadata.png) — ภาพทั้ง 14 ภาพใช้ train อย่างเดียว

## 3. การเตรียมข้อมูลและ feature

- ทะเบียน feature 22 ตัว สร้างจากแถวก่อนหน้าของหุ้นเดียวกันเท่านั้น · ตัด warm-up 21 แถวต่อหุ้น
- feature ซ้อนเป็นชุดสะสม F0 ⊂ F1 ⊂ … ⊂ F4 · F0 มีตัวเดียวคือ `close_lag_1`
- Ridge/MLP ใช้ `RobustScaler` · tree ส่งค่าตรง · ปฏิทินใช้ one-hot · **ทุกตัว fit บน fold-train เท่านั้น** (`Pipeline + ColumnTransformer`)
- test feature ไม่ถูกสร้างเลยจนกว่าจะถึง Phase 10

## 4. วิธีแบ่งข้อมูลและการกัน leakage

- แบ่งตามเวลา ไม่สุ่ม · test ถูกปิดผนึกในระดับโค้ด: `load_split()` ปฏิเสธ test ด้วย `SealedSplitError`
- valid ใช้ได้เฉพาะ diagnostic ที่ลงทะเบียนไว้ (จำนวนแถว, min/max, สัดส่วนนอกช่วง) ห้ามทำกราฟหรือสถิติอื่น
- การเลือกโมเดลใช้ **5 expanding fold ตามวันที่บน train** และอ่าน valid ได้ **ครั้งเดียวเป็น batch** หลัง freeze finalist
- Phase 9 ตรวจ: replay causal test, shuffled target, lag-copy, behavioral test และยืนยันว่า test ไม่ถูกแตะ

## 5. Baseline

| Baseline | สูตร | บทบาท |
|---|---|---|
| **Naive persistence** | ราคาปิดวันนี้ = ราคาปิดเมื่อวาน | ตัวเทียบหลัก + ตัวสำรองถ้าไม่มีโมเดลผ่าน |
| Drift | naive + ค่าเฉลี่ยการขยับในอดีต | ตรวจว่ามีแนวโน้มให้ใช้ไหม |
| Mean-delta | ค่าเฉลี่ยส่วนต่างของ train | ตรวจ bias |

## 6. โมเดลและการออกแบบการทดลอง

| ขั้น | ทำอะไร | ตัดสินอย่างไร |
|---|---|---|
| Phase 4 | ทายระดับราคา (level) เทียบทายส่วนต่าง (delta = ราคาปิดเมื่อวาน + โมเดล) | validation MAE |
| Phase 7 | screen ชุด feature F0–F4 ด้วย Ridge แล้วเทียบ Ridge / RF / GB / MLP | train folds เท่านั้น |
| Phase 8 | tune ไม่เกิน 12 config ต่อหุ้น จาก ≤ 2 family · freeze finalist ≤ 2 ตัว แล้วอ่าน valid ครั้งเดียว | 3 ประตูข้อ 1 |

- โมเดลสุ่ม (RF, GB, MLP) ใช้ seed 42/43/44 · MLP ใช้ `sklearn.neural_network.MLPRegressor` ตามที่ทีมตกลง
- เก็บทุก trial และ OOF prediction · Phase 7 รวม 30 trials (bundle screen 5 + model/seed 10 ต่อหุ้น)

## 7. Metric

- **หลัก**: MAE บนราคา (บาท) แยกหุ้น — เลือกเพราะตรงกับ "ผิดกี่บาทโดยเฉลี่ย" และไม่ถูกวันผิดใหญ่ไม่กี่วันลากไป
- **skill** = 1 − MAE_model / MAE_naive (บวก = ดีกว่า naive)
- รอง: RMSE, MAPE, R² (ไม่ใช้ตัดสิน เพราะ R² บนระดับราคาสูงได้จาก trend อย่างเดียว)

## 8. ผลลัพธ์

**ตารางหลัก — ผลที่ระบบเลือก (valid)**

| หุ้น | ที่เลือก | Valid MAE (บาท) | skill เทียบ naive |
|---|---|---:|---:|
| ADVANC | Naive persistence | 2.4071 | 0.0000 |
| KBANK | Naive persistence | 1.2993 | 0.0000 |

- **Level vs delta (Phase 4)**: ทายส่วนต่างดีกว่าทายระดับ — validation MAE ดีขึ้น 82.25% (ADVANC) และ 5.46% (KBANK)
  → **สิ่งนี้หมายความว่า** โมเดลที่ทายระดับราคาตรงพังเมื่อราคาออกนอกช่วง train (ADVANC) ดังนั้นทุกโมเดลต่อจากนี้ทาย delta
**Finalists (Phase 8)** — freeze ก่อนอ่าน valid ครั้งเดียว (2026-08-27 09:15:54)

| หุ้น | Finalist | train-CV median skill | fold บวก | Valid MAE | Valid skill | CI 95% ของ improvement | ผ่าน 3 ประตู |
|---|---|---:|---:|---:|---:|---|---|
| ADVANC | Ridge α=1000 | −0.0044 | 1/5 | 2.4301 | −0.96% | [−0.0393, −0.0072] | ไม่ผ่าน |
| ADVANC | MLP (64,32) | −0.0062 | 1/5 | 2.5752 | −6.99% | [−0.2741, −0.0688] | ไม่ผ่าน |
| KBANK | Ridge α=1000 | −0.0019 | 0/5 | 1.2999 | −0.05% | [−0.0030, +0.0017] | ไม่ผ่าน |
| KBANK | MLP (64,) | −0.0031 | 0/5 | 1.3013 | −0.15% | [−0.0087, +0.0049] | ไม่ผ่าน |

→ **สิ่งนี้หมายความว่า** บน ADVANC ทั้งสอง finalist **แย่กว่า naive อย่างมีนัยสำคัญ** (CI อยู่ใต้ศูนย์ทั้งช่วง) ส่วน KBANK เสมอ naive (CI คร่อมศูนย์)
ทั้งสี่ตัวตกทั้งสามประตู ระบบจึงเลือก naive ตามกฎที่ล็อกไว้ · Ridge ถูกเลือกที่ α สูงสุดในกริด (1000) = ทายส่วนต่างใกล้ศูนย์ ≈ naive

- Phase 4 (reference models บน `close_prev`), Phase 7 (train CV) และ Phase 8 (valid) ให้ skill ติดลบทั้งสามครั้งโดยอิสระต่อกัน —
  ตัวที่ดีที่สุดของ Phase 4 คือ Linear delta: skill −2.40% (ADVANC) และ −0.07% (KBANK)

## 9. Ablation

ชุด feature สะสม F0 → F4 คือ ablation ของ v1: **ยิ่งเพิ่ม feature ยิ่งแย่** และชุดที่ดีที่สุดคือ F0 ที่มี `close_lag_1` ตัวเดียว

| median train-fold skill (Ridge) | F0 | F1 | F2 | F3 | F4 |
|---|---:|---:|---:|---:|---:|
| ADVANC | **−0.0052** | −0.0089 | −0.0089 | −0.0385 | −0.0418 |
| KBANK | **−0.0048** | −0.0235 | −0.0258 | −0.0476 | −0.0777 |

Phase 7 เทียบ 4 family บน F0: ทุก family มี median fold skill ติดลบทุก seed · Ridge อันดับ 1 ทั้งสองหุ้น ตามด้วย MLP · RF/GB แย่กว่า

→ **สิ่งนี้หมายความว่า** ปัญหาไม่ใช่ "เลือก feature ผิด" แต่คือ "ข้อมูลรายวันของสองหุ้นไม่มีสัญญาณที่ใช้ได้" การวนกลับไปเพิ่ม feature แล้วรันบน valid เดิมจะเปลี่ยน valid ให้กลายเป็นชุดเทรนชุดที่สอง

## 10. Error analysis

ไม่ได้ทำ — error analysis ถูกวางไว้ใน Phase 10 ซึ่งไม่เคยเริ่ม สิ่งที่บอกได้จาก EDA คือส่วนต่างรายวันมี SD ราว 2.5–2.6 บาทและ autocorrelation ≈ 0
ความผิดพลาดของ naive จึงเท่ากับการขยับรายวันตามธรรมชาติ

## 11. Explainability

ไม่เกี่ยว — ไม่มีโมเดล ML ที่ถูกเลือก

## 12. ข้อจำกัด

1. **test ไม่เคยถูกเปิด**: Phase 9 ไม่ผ่านประตู shuffled-target ของ **ADVANC finalist ทั้งสองตัว** — โมเดลที่สับ target แล้วได้ MAE ต่ำกว่าโมเดลจริง
   (Ridge 2.4148 เทียบ 2.4301 บาท · MLP 2.4767 เทียบ 2.5752 บาท) ส่วน KBANK ผ่าน · ทั้งสี่ตัวที่สับ target ไม่มี skill บวกและ |delta correlation| ≤ 0.10
   ส่วนการตรวจอื่นของ Phase 9 ผ่านครบ (causal replay 22/22 feature, boundary 3,963 แถว, behavioral test ของ naive และ finalist)
   ปัญหาคือโค้ดตรวจแบบ "shuffled MAE ≥ unshuffled MAE" ไม่มีช่วงยอมรับ เมื่อโมเดลจริงไม่มีสัญญาณ ประตูนี้จะตกแบบสุ่ม → เป็นปัญหาของสเปกเกณฑ์ ไม่ใช่หลักฐาน leakage
   และไม่ได้แก้ย้อนหลังเพื่อไม่ให้ลดเกณฑ์หลังเห็นผล
2. **ชุดข้อมูลถูกแทนภายหลัง**: ตั้งแต่ 2026-08-29 ชุดข้อมูลหลักคือ `master-prices-v1-1` (4,858 แถว, SETSMART ตั้งแต่ 2021) ตัวเลขในรายงานนี้มาจาก V1 เดิม เทียบกับ v1.1 ตรง ๆ ไม่ได้
3. **test ของ v1 ไม่บริสุทธิ์แล้ว**: v2 (30 นาที) ใช้วันที่ทั้งหมด 313 วันใน test window ของ daily v1.1 ถ้าเปิด test ของ v1 ในอนาคต อ้างว่า untouched 100% ไม่ได้
4. **ข้อมูลรายวันอย่างเดียว**: ไม่เห็นการขยับของวันนั้นเลย ข้อสรุป "ไม่มีสัญญาณ" ใช้กับข้อมูลชนิดนี้เท่านั้น ไม่ใช่กับโจทย์ทั้งหมด

## 13. ข้อสรุปและงานต่อ

**คำตอบ**: ข้อมูลรายวันย้อนหลังไม่ช่วยทายราคาปิดวันนี้ได้ดีกว่า naive ภายใต้เกณฑ์ที่ตั้งไว้ก่อน — ผลนี้เป็น deliverable ไม่ใช่ความล้มเหลว

งานต่อที่ทำจริง:
1. **v2** — ใช้แท่ง 30 นาทีของวันนั้นเอง (ข้อมูลที่ v1 ไม่มี)
2. **v3** — เปลี่ยนเป้าเป็น "ส่วนต่างจากราคาล่าสุดก่อน cutoff" และใช้ walk-forward ที่มีการควบคุมเข้มขึ้น

ที่ยังค้าง: แก้สเปกประตู shuffled-target ให้มีช่วงยอมรับตามคู่มือ §9.2 ผ่านการแก้ protocol ที่บันทึกไว้ แล้วรัน Phase 9 ใหม่ — ถ้าต้องการเปิด test ของ v1

## 14. Reproducibility

```bash
.venv/bin/python -m src.task3.versions1.p02_data
.venv/bin/python -m src.task3.versions1.p04_baselines
.venv/bin/python -m src.task3.versions1.p07_train
.venv/bin/python -m src.task3.versions1.p08_tune
.venv/bin/python -m src.task3.versions1.p09_audit
```

- โค้ด: `src/task3/versions1/p00_config.py` – `p09_audit.py` · protocol ที่ล็อก: [`MODEL_DEVELOPMENT_GUIDE.md`](../../versions1/MODEL_DEVELOPMENT_GUIDE.md)
- run หลัก: Phase 4 `20260826T135434776969Z` · Phase 7 `20260827T080027710718Z` · Phase 8 `20260827T091539899271Z` · Phase 9 `20260827T114157417765Z`
- commit หลัก: `2cfd100` (Phase 4) · `e82efa9` (Phase 7) · `00c5c8a` (Phase 8) · `6103325` (Phase 9)
- artifact อยู่ใน `data/processed/task3/<phase>/<RUN_ID>/` (gitignored, ภายหลังย้ายไป `~/task3_embargo/v1_processed/`)
- seed 42 (และ 43/44 สำหรับโมเดลสุ่ม) · RUN_ID ใช้ซ้ำไม่ได้ (เขียนแบบ exclusive)

---

## Checklist ตามคู่มือ

| ข้อ | สถานะ |
|---|---|
| ย่อหน้าแรกบอกผล + baseline + so what | ✅ |
| test แยกตั้งแต่ต้น ใช้ครั้งเดียว | ✅ แยกในโค้ด (ยังไม่ได้ใช้) |
| preprocessing fit บน train/fold เท่านั้น | ✅ |
| split ตามเวลา | ✅ |
| trivial + simple baseline | ✅ naive, drift, mean-delta |
| เหตุผลของ metric | ✅ |
| mean ± std/CI หลาย fold/seed | ✅ bootstrap CI ของ finalist + SD ข้าม seed |
| statistical test | ✅ อยู่ในประตูข้อ 1 |
| ablation | ✅ bundle F0–F4 |
| error analysis | ❌ ไม่ได้ทำ (Phase 10 ไม่เริ่ม) |
| seed / data version / commit | ✅ |
