# Task 3 v3 — ทายส่วนต่างจากราคา 15:50 ถึงราคาปิด: ชนะ baseline บน RMSE ในช่วงพัฒนา แต่ MAE ไม่ชนะ และยังไม่เคยยืนยันบน test

| รายการ | ค่า |
|---|---|
| หุ้น | KBANK, ADVANC (โมเดล feature และการตัดสินแยกหุ้น) |
| สิ่งที่ทาย | ราคาปิดทางการ (raw) ของ **วันเดียวกัน** · cutoff 15:59 ส่งก่อน 16:00 |
| สิ่งที่โมเดลเรียน | closing gap = ราคาปิดทางการ − ราคาล่าสุดก่อน cutoff (แท่ง 10 นาทีที่ปิด 15:50) |
| ข้อมูล | แท่ง 10 นาที (MT5) + ราคาปิดทางการ `master-prices-v1-1` · BBL/KTB เป็นหุ้นเพื่อนของ KBANK |
| สถานะ | development เสร็จ · champion ถูก freeze · **ชุด sealed 242 วันไม่เคยถูกเปิด** |
| ช่วงทำงาน | 2026-09-01 – 2026-09-03 |
| แหล่งตัวเลข | [`final_report_v3.md`](../final_report_v3.md) · protocol ใน [`versions3/docs/`](../../versions3/docs/) |

---

## 0. TL;DR

- **คำถาม**: ข้อมูลระหว่างวันถึง 15:59 ทายส่วนต่างระหว่างราคาล่าสุดกับราคาปิดได้ดีกว่าการทายว่า "ราคาปิด = ราคาล่าสุด" (B0) หรือไม่
- **ผลในช่วงพัฒนา (510 วันต่อหุ้น)**: champion ลด squared error เทียบ B0 ได้
  **ADVANC Ridge 9.28%** (CI 95% [4.62, 14.24]) และ **KBANK Extra Trees 12.94%** ([7.62, 18.25]) และเป็นบวกทั้ง 3 fold
- **แต่**: MAE ไม่ชนะ — ADVANC 0.8850 เทียบ B0 0.8843 บาท, KBANK 0.3715 เทียบ 0.3608 บาท · โมเดลชนะ B0 รายวันเพียง 41–44% ของวัน
  ได้เปรียบเพราะลดวันที่ผิดใหญ่ ไม่ใช่เพราะแม่นขึ้นในวันทั่วไป
- **คำตัดสิน**: Go สำหรับขั้นยืนยันบนชุด sealed · **No-Go สำหรับใช้งานจริง** — ชุด sealed ไม่เคยเปิดและเส้นทาง production ยังไม่ได้สร้าง

## 1. ปัญหาและเป้าหมาย

- **โจทย์**: ณ 15:59 ทายราคาปิดทางการที่จะเกิดจากการจับคู่ ATC ราว 16:35–16:40
- **ทำไมยาก**: แท่ง 10 นาทีที่ใช้ได้แท่งสุดท้ายปิด 15:50 (แท่ง 15:50 ปิด 16:00 เลย cutoff) ช่วงที่ต้องทายจริงจึงยาว **45–50 นาที** และรวมการประมูลราคาปิดที่ไม่เห็น order book
- **เกณฑ์ (ลงทะเบียนก่อนเปิด OOF)** — candidate เป็น `DEV_ELIGIBLE` เมื่อครบทั้ง 4 ข้อ
  1. pooled R²_OS เทียบ B0 ≥ 2%
  2. ขอบล่าง CI 95% แบบ paired stationary bootstrap > 0
  3. R²_OS > 0 อย่างน้อย 2 จาก 3 fold
  4. ตัด fold ที่ดีที่สุดออกแล้ว pooled R²_OS ยัง > 0
- champion = ตัวที่ผ่านเกณฑ์และ RMSE ต่ำสุด · ถ้าไม่ผ่านบน sealed ให้ใช้ B0

## 2. ข้อมูล

| Input | ที่มา | บทบาท |
|---|---|---|
| แท่ง 10 นาที ADVANC, KBANK | snapshot point-in-time (MT5) | ข้อมูลก่อน cutoff |
| ราคาปิดรายวัน | `master_prices_v1_1.parquet` · SETSMART = Gold, Yahoo = Silver | label |
| ปันผล (corporate action) | ledger | ปรับ return ข้ามคืนวัน XD |
| ปฏิทินวันหยุด + ตารางเวลา session | registry ที่รู้ล่วงหน้า | คำนวณ cutoff โดยไม่ดูแท่งของวันนั้น |
| แท่ง 10 นาที BBL, KTB | snapshot point-in-time | feature หุ้นเพื่อน (KBANK เท่านั้น) |

**โซนข้อมูล**

```mermaid
gantt
    dateFormat YYYY-MM-DD
    axisFormat %Y
    section v3
    S0 Silver (train only)     :2017-04-07, 2020-12-30
    S1 Gold dev (walk-forward) :2021-01-04, 2025-08-25
    S2 sealed 242 วัน (ไม่เคยเปิด) :crit, 2025-08-26, 2026-08-25
```

| โซน | ช่วง | บทบาท |
|---|---|---|
| S0_SILVER_TRAIN | 2017-04-07 – 2020-12-30 | ข้อมูลเทรนของ Model A เท่านั้น |
| S1_GOLD_DEV | 2021-01-04 – 2025-08-25 | walk-forward train + OOF |
| S2_SEALED | 2025-08-26 – 2026-08-25 | ชุดยืนยัน 242 วัน — `SEALED_NEVER_OPENED` |

**สิ่งที่ต้องรู้เกี่ยวกับข้อมูล**
- แถว `closing_label` ในไฟล์ 10 นาทีเท่ากับราคาปิดทางการ **100%** — ถ้ากรองด้วย `.last()` หรือ `timestamp ≤ 16:00` โมเดลจะเห็นเฉลยทันที → ตัดด้วย `bar_end ≤ cutoff` ก่อนสร้าง feature และห้าม session นี้แบบ hard gate
- ตารางเวลา session เปลี่ยนวันที่ 2024-03-25 (regime A → B) · รายงานผลแยก regime
- tick ของ OOF: KBANK 0.50 บาททุกวัน · ADVANC 0.50 บาท 10 วัน และ 1.00 บาท 500 วัน

## 3. การเตรียมข้อมูลและ feature

| ชุด | สมาชิก | ADVANC | KBANK |
|---|---|---:|---:|
| FS0 | F0 (ราคาเปิด→origin, return 30 นาที, range, realized vol) + F0C (ปฏิทิน, คุณภาพข้อมูล) | 11 | 11 |
| FS1 | FS0 + F1 (return หลายช่วง, slope, z-score, vol รายวัน, closing gap ในอดีต) | **32 (champion)** | 32 |
| FS2 | FS1 + F2 หุ้นเพื่อน BBL/KTB | — | 40 |
| FS3 | + F3 wavelet `db2` ระดับ 2 บน 16 return ล่าสุด | 37 | **45 (champion)** |

- ไม่ forward-fill · ไม่ winsorize/clip · เติมค่าคงที่ที่ลงทะเบียนไว้เท่านั้น
- StandardScaler และ PCA fit ใหม่ใน training rows ของแต่ละ block
- feature ที่สร้างจาก closing gap ในอดีต (`f1_gap_*`) ใช้เฉพาะวัน ≤ t−1 — เป็นจุดเสี่ยง leakage สูงสุด
- ไม่ใช้ volume เพราะเป็นข้อมูลที่ broker รายงาน มีปัญหาสเกล

## 4. วิธีแบ่งข้อมูลและการกัน leakage

| Fold | ช่วง validation | ลักษณะ |
|---|---|---|
| F1 | 2023-07-17 – 2024-03-22 | regime A |
| F2 | 2024-03-25 – 2024-12-04 | ข้าม regime A → B |
| F3 | 2024-12-06 – 2025-08-25 | regime B |

- expanding walk-forward 3 fold × 170 วัน · แบ่งเป็น 24 fit block ต่อสเปก (block ละ 16–22 วัน) · fit ใหม่ทุก block
- embargo 22 วันทำการ (train จบก่อนวันทำนาย 23 วัน → ความเก่าของโมเดล 23–44 วัน ใกล้สภาพใช้งานจริง) · purge 0 เพราะ horizon เป็นวันเดียวกัน
- ตรวจทุก block: train จบก่อนวันทำนาย, ไม่มี key ซ้ำ, artifact ไม่เกินเวลา as-of, prediction รวมกันได้ 510 วันพอดี
- **การตรวจ leakage ที่ผ่าน**: cutoff assertion, feature ไม่เปลี่ยนเมื่อแก้ข้อมูลหลัง cutoff, fit-scope isolation, canary test
  และ **placebo NC3**: หมุน target ใน training block 20 แบบต่อหุ้น รวม 40 run — **ไม่มี run ไหนได้ R²_OS > 0**
- ทุกสเปกถูกนับใน validation ledger · เพดาน 20 สเปกต่อหุ้น · ไม่มีการค้น hyperparameter หลังเห็นผล

## 5. Baseline

| ID | สูตร | บทบาท |
|---|---|---|
| **B0_RW** | ราคาปิด = ราคาล่าสุดก่อน cutoff (gap = 0) | ตัวเทียบหลัก + ตัวสำรองในการใช้งาน |
| B1_DRIFT | ค่าเฉลี่ย gap ใน training block | มี drift ให้ใช้ไหม |
| B2_OLS_F0 | OLS บน 5 feature หลัก | ตัวเชิงเส้นง่าย ๆ |

## 6. โมเดลและการออกแบบการทดลอง

บันได 20 config (`C00`–`C19`): B0 → drift/OLS → Ridge บน FS0–FS3 → PCA+Ridge → SVR → Extra Trees → HistGradientBoosting → MLP (32,16)
- แต่ละ config มี Model A (ประวัติเต็ม Silver+Gold) และ Model B (Gold อย่างเดียว)
- ADVANC รัน 18 config (ไม่มีหุ้นเพื่อน) · KBANK รันครบ 20 · loss = MSE บน gap หน่วยบาท · seed มาจาก run identity + `base_seed=3403`

## 7. Metric

- **หลัก**: RMSE บนราคา (บาท) — เลือกเพราะโจทย์ต้องการลดวันที่ผิดใหญ่ (squared loss)
- **ตัวเทียบ**: R²_OS = 1 − SSE_model / SSE_B0 (บวก = ดีกว่า B0)
- รายงานคู่: MAE, P90/P95/max error, bias, ความแม่นใน tick (exact / ±1 / ±2 tick), ทิศทาง, coverage, fallback

## 8. ผลลัพธ์

![v3 main figure](figures/v3_main.png)

*ภาพ 1 — ซ้าย/กลาง: R²_OS ของ candidate สำคัญเทียบ B0 บน OOF 510 วันต่อหุ้น (แถบดำ = CI 95% paired stationary bootstrap 10,000 รอบ block 22 วัน ของ champion; MLP อยู่นอกสเกล)
ขวา: champion ดีกว่า B0 ใน RMSE แต่ MAE เท่าเดิม (ADVANC) หรือแย่กว่า (KBANK)*

**ตารางหลัก**

| หุ้น | โมเดล / feature / ประวัติ | RMSE (บาท) | R²_OS เทียบ B0 | CI 95% | ผล |
|---|---|---:|---:|---|---|
| ADVANC | B0 | 1.2430 | 0 | — | ตัวเทียบ |
| ADVANC | OLS / F0 / Gold | 1.2153 | 4.42% | | baseline |
| ADVANC | **Ridge α=10 / FS1 / Gold** | **1.1839** | **9.28%** | [4.62, 14.24] | **champion** |
| ADVANC | Extra Trees / FS3 | 1.1871 | 8.79% | | รองแชมป์ |
| ADVANC | MLP / FS3 | 1.7854 | −106.32% | | ไม่ผ่าน |
| KBANK | B0 | 0.5173 | 0 | — | ตัวเทียบ |
| KBANK | Ridge / FS1 / Full | 0.5008 | 6.30% | | ผ่านเกณฑ์ |
| KBANK | **Extra Trees 500 ต้น / FS3 / Full** | **0.4827** | **12.94%** | [7.62, 18.25] | **champion** |
| KBANK | Extra Trees (`sqrt`) | 0.4860 | 11.76% | | รองแชมป์ |
| KBANK | MLP / FS3 | 1.0142 | −284.30% | | ไม่ผ่าน |

**champion เทียบ B0 ทุกมิติ**

| | RMSE | MAE | Exact tick | ±1 tick | ±2 tick | ทิศทาง 3 คลาส |
|---|---:|---:|---:|---:|---:|---:|
| ADVANC B0 | 1.2430 | **0.8843** | 36.1% | 81.4% | **94.9%** | 36.1% |
| ADVANC champion | **1.1839** | 0.8850 | **38.6%** | **81.6%** | 94.7% | **40.8%** |
| KBANK B0 | 0.5173 | **0.3608** | **42.2%** | **88.2%** | 98.0% | 42.2% |
| KBANK champion | **0.4827** | 0.3715 | 41.6% | 87.5% | **98.2%** | **44.3%** |

→ **สิ่งนี้หมายความว่า** champion ชนะตาม metric ที่เลือกไว้ (squared loss) แต่ไม่ได้ "แม่นกว่าทุกด้าน" — ห้ามเปลี่ยนไปตัดสินด้วย MAE หลังเห็นผล แต่ต้องบอกผู้อ่านตรง ๆ

**รายละเอียดราย fold**: F3 อ่อนสุด (ADVANC 4.94%, KBANK 6.70%) แม้ยังบวก → ต้องจับตา regime drift

## 9. Ablation

| ตัวแปรที่เปลี่ยน | ADVANC | KBANK |
|---|---|---|
| เพิ่มหุ้นเพื่อน + wavelet (FS1 → FS3) | ไม่ช่วย (Ridge FS1 ดีสุด) | ช่วยเมื่อใช้ต้นไม้ (ET FS3 ดีสุด) |
| ประวัติเต็ม (A) เทียบ Gold อย่างเดียว (B) | B ดีกว่า | A ดีกว่า |
| MLP | แพ้ B0 ขาด (overfit, ชน `max_iter=500`) | แพ้ B0 ขาด |

→ ไม่มีสูตรเดียวที่ดีกับทั้งสองหุ้น — การแยกโมเดลรายหุ้นจึงจำเป็น

## 10. Error analysis

**5 วันที่ผิดมากที่สุด** (บาท)

| หุ้น | วัน | gap จริง | ทาย | error | B0 error |
|---|---|---:|---:|---:|---:|
| ADVANC | 2025-05-21 | +5.00 | −0.09 | 5.09 | 5.00 |
| ADVANC | 2024-10-03 | +4.00 | −0.02 | 4.01 | 4.00 |
| ADVANC | 2025-04-08 | +3.00 | −0.88 | 3.88 | 3.00 |
| KBANK | 2025-04-10 | −2.00 | +0.05 | 2.05 | 2.00 |
| KBANK | 2024-10-16 | −2.00 | −0.23 | 1.77 | 2.00 |

- **10% ของวันที่ผิดมากที่สุดสร้าง 55% (ADVANC) / 52% (KBANK) ของ squared error ทั้งหมด** · วันกลุ่มนั้น gap จริงเฉลี่ย 2.63 / 1.02 บาท (เทียบทั้งชุด 0.88 / 0.36)
- champion มี error ต่ำกว่า B0 เพียง **43.7% (ADVANC) / 40.6% (KBANK) ของวัน** แต่ชนะรวมเพราะลดขนาด error ในบางวันได้มาก
- วันที่ผิดมากเกิดเมื่อโมเดลทายใกล้ศูนย์หรือผิดทิศขณะที่ ATC ขยับแรง — ข้อมูลก่อน cutoff ไม่เห็นแรงประมูล

## 11. Explainability

| ADVANC (สัมประสิทธิ์ Ridge หลัง standardize) | ทิศ | KBANK (impurity importance ของ ET) |
|---|---|---|
| 1. `f1_ret_1b` return แท่งล่าสุด | ลบ (กลับตัว) | 1. `f3_wav_a2_last` wavelet ความถี่ต่ำ |
| 2. `f1_rv_6b` vol 60 นาทีล่าสุด | บวก | 2. `f1_ret_1b` return แท่งล่าสุด |
| 3. `f0_ret_open_L` เปิด→origin | บวก | 3. `f3_wav_a2_slope` |
| 4. `f1_loc_day` ตำแหน่งใน range วัน | ลบ | 4. `f1_dloc_22d` ตำแหน่งใน 22 วัน |

- ADVANC: ทุก 8 อันดับแรกเครื่องหมายเดียวกันทั้ง 24 block · KBANK: อันดับต้นอยู่ใน top 10 ทุก block
- **คำเตือน**: สัมประสิทธิ์และ impurity importance ไม่ใช่เหตุ-ผล และ impurity เอนเอียงไปหา feature ที่ correlate กัน — ใช้อธิบายพฤติกรรม ไม่ใช่ตัด feature

## 12. ข้อจำกัด

1. **ยังไม่มีหลักฐานนอก development** — S2_SEALED 242 วันไม่เคยเปิด
2. **ภายหลัง v4 วัดซ้ำบนช่วงเดียวกับ F3 ด้วยกติกาที่เข้มกว่า** (inner CV, เทียบ B1_DRIFT) และพบว่าโมเดลแบบ FS1 แพ้ baseline ใน F3 (ADVANC 1.3424 เทียบ 1.3191) — สัญญาณของ v3 ใน F3 อาจไม่ทนทาน (คนละ pipeline จึงเทียบตรงไม่ได้)
3. **MAE ไม่ชนะ B0** และวันที่ชนะ B0 น้อยกว่าครึ่ง
4. **tail risk สูง** — ครึ่งหนึ่งของ error มาจาก 10% ของวัน
5. **ช่วงบอด 45–50 นาที** และไม่มี order book/ความไม่สมดุลของการประมูล
6. **ข้อมูล 10 นาทีมาจาก broker (MT5)** ไม่ใช่ feed ทางการของ SET · cutoff ใช้เวลาของแท่ง ไม่ใช่เวลาที่ข้อมูลมาถึงจริง
7. **การนับการทดสอบ**: [validation ledger](../../versions3/records/validation_ledger.jsonl) มี 158 แถว = 79 run ที่เริ่ม (STARTED) + 79 ผล: NOT_SUPPORTED 43 · DEV_ELIGIBLE 14 · INCONCLUSIVE 11 · PASS 10 · INVALID 1
   — เมื่อรวม ledger ของ v2 (สมมติฐาน 8 + screen สัญญาณ 28) จำนวนสิ่งที่ถูกทดสอบจริงสูงกว่า "20 สเปกต่อหุ้น" มาก และไม่ได้ปรับ p ข้ามทั้งหมด
8. **cutoff ไม่ตรงกันทั้ง repo**: v3 ใช้ 15:59 แต่ README/config ระดับโปรเจกต์ยังเป็น 15:45
9. **governance incident ที่เปิดเผยแล้ว**: อ่าน metadata ปันผลข้าม loader ที่จำกัด และรัน NC3 หลัง freeze (ไม่มีราคา sealed รั่ว)
10. ผลใช้ได้กับ KBANK/ADVANC ในช่วงนี้เท่านั้น ห้ามใช้เป็นคำสั่งซื้อขายจริง

## 13. ข้อสรุปและงานต่อ

**คำตอบ**: ในช่วงพัฒนา ใช่ — ข้อมูลระหว่างวันถึง 15:59 ลด squared error เทียบ B0 ได้ 9–13% อย่างมีนัยสำคัญ
แต่ข้อได้เปรียบอยู่ในวันที่ ATC ขยับใหญ่ ไม่ใช่วันทั่วไป และยังไม่เคยผ่านชุดยืนยัน

งานต่อที่คุ้มที่สุด (ตามที่ v3 เสนอ):
1. `confirm-predict` / `confirm-score` แล้วเปิด S2 ครั้งเดียว (ไม่ได้ทำ — v4 เลือกสร้างกระบวนการใหม่แทน)
2. ลดช่วงบอดด้วยแท่ง 1 นาที (v4 ทำ)
3. ศึกษาความทนทานต่อ tail และ regime ด้วย loss/metric ที่ลงทะเบียนก่อน

## 14. Reproducibility

```bash
python -m src.task3.versions3.pipeline build --config src/task3/versions3/configs/frozen_task3_v3.yaml
python -m src.task3.versions3.pipeline audit --config src/task3/versions3/configs/frozen_task3_v3.yaml --parent-run-id <BUILD_RUN_ID>
python -m src.task3.versions3.pipeline develop --config src/task3/versions3/configs/frozen_task3_v3.yaml \
  --parent-run-id <AUDIT_RUN_ID> --symbol ADVANC --config-id C08 --model-variant B --actor <NAME> --reason "<why>"
```

- input, registry, code และ environment ถูก pin ด้วย SHA-256 ใน [`frozen_task3_v3.yaml`](../../versions3/configs/frozen_task3_v3.yaml) · environment lock `requirements-lock-task3-v3.txt`
- champion runs: `20260903T033851Z-develop-8e6b70e7` (ADVANC C08/B) · `20260903T052046Z-develop-8015c346` (KBANK C15/A)
- freeze record: `versions3/records/freeze_record.yaml` · commit freeze `5839cba` · NC3 `65656f2`
- เวลารัน: ADVANC 3.4 วินาที · KBANK 60.6 วินาที (24 block, เครื่อง development)

---

## Checklist ตามคู่มือ

| ข้อ | สถานะ |
|---|---|
| ย่อหน้าแรกบอกผล + baseline + so what | ✅ |
| test แยกและใช้ครั้งเดียว | ⚠️ แยกแล้วแต่ยังไม่ใช้ |
| preprocessing fit ใน block | ✅ |
| split ตามเวลา + embargo | ✅ |
| feature มีอยู่จริง ณ เวลาทำนาย | ✅ perturbation + canary test |
| trivial + simple baseline | ✅ B0, B1, B2 |
| เหตุผลของ metric | ✅ (และเปิดเผย trade-off กับ MAE) |
| CI จาก bootstrap | ✅ |
| multiple comparisons | ⚠️ นับใน ledger แต่ไม่ได้ปรับ p |
| ablation | ✅ feature set × history × family |
| error analysis | ✅ วันผิดมากที่สุด + สัดส่วน SSE |
| explainability + คำเตือน | ✅ |
| negative control (placebo) | ✅ NC3 40 run |
