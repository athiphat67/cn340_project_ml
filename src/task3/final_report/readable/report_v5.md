# Task 3 v5 (v5.2) — Ridge ที่ย่อคำทายเข้าหาราคา 15:59 ชนะ baseline บน final test ทั้งสองหุ้น แต่ชนะน้อยมาก (0.6–0.8%)

| รายการ | ค่า |
|---|---|
| หุ้น | KBANK, ADVANC (ตัดสินแยกหุ้น) |
| สิ่งที่ทาย | ราคาปิดทางการ (raw) ของ **วันเดียวกัน** จากข้อมูลถึง 15:59 ส่งก่อน 16:00 |
| ระบบสุดท้าย | Ridge บน log return (T3) · 11 feature จากหุ้นตัวเองเท่านั้น · ย่อคำทาย 10% (λ = 0.10) · ไม่ refit |
| ข้อมูล | แท่ง 1 นาที + ราคาปิดทางการ `master-prices-v1-2` · dev 2021-01-04 – 2025-08-25 · final 2025-08-26 – 2026-09-04 |
| สถานะ | ครบ M0–M7 · **final test เปิดครั้งเดียวแล้ว (2026-09-11)** — ห้ามรันซ้ำหรือจูนบนช่วงนี้ |
| ช่วงทำงาน | 2026-09-10 – 2026-09-11 |
| แหล่งตัวเลข | [`final_report_v5.md`](../final_report_v5.md) · [`versions5/20_M7_FINAL_REPORT.md`](../../versions5/20_M7_FINAL_REPORT.md) และรายงาน milestone 04–19 |

---

## 0. TL;DR

- **คำถาม**: จากข้อมูลถึง 15:59 ทายราคาปิดวันนี้ได้แม่นกว่า "ราคาปิด = ราคา 15:59" (B0) อย่างสม่ำเสมอไหม
- **ผล final test (250 วันต่อหุ้น, อ่านครั้งเดียว)**: RMSE ดีกว่า B0 **+0.83% (KBANK: 0.6835 เทียบ 0.6892 บาท)** และ **+0.61% (ADVANC: 1.2414 เทียบ 1.2490 บาท)**
  · OOS R² = 0.017 / 0.012 · ผ่าน technical gate 17/17 ไม่มี fallback หรือวันที่หาย
- **so what**: ได้เปรียบจริงแต่เล็ก — ชนะเพราะวันที่ราคาขยับ (ทิศทางถูก 69% / 59% ของวันขยับ) ขณะที่วันที่ราคาไม่ขยับ (~35–38%) B0 ถูกเป๊ะ
  MAE จึงแย่กว่า B0 เล็กน้อย (KBANK +0.05%, ADVANC +0.55%)
- **ข้อจำกัดหลัก**: การเลือก Ridge + shrinkage ได้รับอิทธิพลจากผล development (M5 เป็นข้อยกเว้นที่อนุมัติหลัง M4 ไม่มี finalist) และ final test ไม่มีช่วงความเชื่อมั่นในรายงาน

## 1. ปัญหาและเป้าหมาย

- **เริ่มใหม่ทั้งหมด**: ไม่นำผล/อันดับของ v1–v4 มาเลือกอะไรใน v5 · reuse โค้ดได้เฉพาะส่วนที่ audit ใหม่
- **เดินทีละขั้น (champion–challenger)**: target → แหล่งข้อมูล → ตระกูล feature → โมเดล → tuning → robustness → freeze → final test ครั้งเดียว
- **เกณฑ์ผ่าน (ทุกขั้นตั้งแต่ M4)** ต่อหุ้น เทียบ B0:
  1. pooled RMSE ต่ำกว่า B0
  2. ชนะ ≥ 3 จาก 4 fold
  3. ไม่มี fold แย่ลงเกิน 5%
  4. **MAE แย่ลงไม่เกิน 1%**
- final test ไม่มีเกณฑ์ผ่าน — รายงานตามจริง

## 2. ข้อมูล

| รายการ | ค่า |
|---|---|
| feature source | แท่ง 1 นาที KBANK/ADVANC (`data/final_data/master_dataset_1min_&_5min/1m/`) · `bar_end = timestamp + 1 นาที` |
| label | ราคาปิดทางการ raw จาก `master_prices_v1_2.parquet` |
| ตรวจคุณภาพ DQ01–DQ10 | **ผ่านครบ** · 1,124 session → 1,119 ผ่าน · แท่ง 586,746 · OHLC ผิด 0 · ซ้ำ 0 · NaN 0 |
| หลักฐานข้ามแหล่ง | แท่ง closing-label ตรงราคาปิดทางการ **2,220/2,220 วัน** |
| วันที่ถูกตัด (5) | 4 วัน feed ล่ม + 2025-03-28 ตลาดหยุดจากแผ่นดินไหว (ราคาปิดเกิดตั้งแต่ 14:07) |

- **กฎตัดวันใช้เฉพาะสิ่งที่รู้ ณ 15:59** (origin เก่าเกิน 15 นาที, แท่งแรกช้าเกิน 30 นาที, ช่องว่างภายในเกิน 30 นาที, แท่งก่อน cutoff < 30)
  การกระทบยอด volume รายวันใช้อธิบายเท่านั้น ห้ามใช้ตัดวัน (เพราะเป็นข้อมูลหลังปิด)

**ลักษณะเป้าหมาย** (gap = ราคาปิด − ราคา 15:59)

| | KBANK | ADVANC |
|---|---:|---:|
| SD ของ gap (บาท) | 0.535 | 0.991 |
| gap = 0 พอดี | 40.5% | 36.7% |
| ภายใน ±1 tick | 88.5% | 89.1% |
| SD ของ gap หน่วย tick | 1.069 | 1.131 |

→ **สิ่งนี้หมายความว่า** หุ้นสองตัวยากพอ ๆ กันเมื่อวัดเป็น tick (ความต่างเป็นบาท 1.85 เท่ามาจากขนาด tick) และนี่คือปัญหา ±1 tick ไม่ใช่การทายทิศทางปกติ

## 3. การเตรียมข้อมูลและ feature

**ระบบสุดท้ายใช้ 11 feature** (ทุกตัวไม่มีหน่วยราคา — revision 5.2 ถอด `cutoff_price` และ `previous_official_close` ออก)

| กลุ่ม | feature |
|---|---|
| F0 (7) | `overnight_gap` (L_t/C_{t−1} − 1) · `previous_day_return` · `return_5d` · `volatility_20d` · `open_to_cutoff_return` · `intraday_range` · `realized_volatility_per_bar` |
| F1 momentum/reversal (4) | `opening30_return` · `last30m_return` · `close_position_20d` · `cutoff_position_in_session_range` |

- scaler/pipeline ใหม่ทุก fold fit เฉพาะ training rows · ไม่ impute · ไม่ clip/ปัด
- เหตุผลของ scale-free: ADVANC fold 3 มี validation 35.7% อยู่นอกช่วงราคาที่ train เคยเห็น

## 4. วิธีแบ่งข้อมูลและการกัน leakage

```mermaid
gantt
    dateFormat YYYY-MM-DD
    axisFormat %Y
    section v5.2
    fold 1 valid :2022-08-05, 2023-05-11
    fold 2 valid :2023-05-12, 2024-02-08
    fold 3 valid :2024-02-09, 2024-11-13
    fold 4 valid :2024-11-14, 2025-08-25
    final test 250 วัน (ครั้งเดียว) :crit, 2025-08-26, 2026-09-04
```

| fold | train | validation | แถว train / valid |
|---:|---|---|---:|
| 1 | 2021-01-04 → 2022-08-04 | 2022-08-05 → 2023-05-11 | 378 / 186 |
| 2 | → 2023-05-11 | 2023-05-12 → 2024-02-08 | 564 / 185 |
| 3 | → 2024-02-08 | 2024-02-09 → 2024-11-13 | 749 / 185 |
| 4 | → 2024-11-13 | 2024-11-14 → 2025-08-25 | 934 / 185 |

- expanding · ไม่สุ่ม · purge 0 (feature จบที่ cutoff, label เป็นวันเดียวกัน) · metric เป็น pooled row-level (741 แถวต่อหุ้น) ไม่ใช่ค่าเฉลี่ยราย fold
- ทุก candidate และ baseline ใช้วันเดียวกัน (intersection ของสองหุ้น)
- **ตรวจ leakage บนข้อมูลจริง 1,119 แถวต่อหุ้น — ผ่านทั้งหมด**: feature จากตารางเต็มเท่ากับตารางที่ตัดหลัง 15:59 ทุกค่า · คูณราคาหลัง cutoff ×1000 แล้ว feature ไม่เปลี่ยน · บวก 100 บาทให้ราคาปิดวันนั้นแล้ว feature ไม่เปลี่ยน
- ชุด final แยกเป็นไฟล์ `sealed/` loader ปกติอ่านไม่ได้ · ตอน M7 ทำนายก่อนแล้วปิด artifact (hash) ก่อน join label

## 5. Baseline

| ID | สูตร | บทบาท |
|---|---|---|
| **B0_NO_CHANGE** | ราคาปิด = ราคา 15:59 | ตัวเทียบหลัก |
| B1_TRAIN_MEAN | ค่าเฉลี่ย target ของ train | constant |
| B2_OLS_F0 | OLS บน F0 | เชิงเส้นพื้นฐาน |
| A0 Ridge / A1 ExtraTrees | anchor สำหรับเลือก target และ screen ข้อมูล/feature | |

## 6. โมเดลและการออกแบบการทดลอง

| ขั้น | คำถาม | ผล |
|---|---|---|
| M0 target | T0 ราคา · T1 gap · T2 simple return · T3 log return | ไม่มีตัวไหนชนะ T1 ≥ 2% → กฎแนะนำ T1 แต่ owner เลือก **T3** เป็นการตัดสินเชิงโครงสร้าง (บันทึกเป็น disagreement) |
| M2 ข้อมูล | + ตลาด (ตะกร้า 11 หุ้น) · + sector · + หุ้นเพื่อน | REJECT ทั้งหมด · ADVANC ไม่มีหุ้นเพื่อนที่ใช้ได้ → **D0 หุ้นตัวเองเท่านั้น** |
| M3 feature | + F1 momentum · + F2 volatility · + F3 activity | **F1 PROMOTE** (+2.3–3.6% เหนือ F0, ชนะ B0 ทั้งสอง anchor) · F2/F3 REJECT |
| M4 โมเดล | 13 procedure: Ridge, DT, ET, RF, XGB, LGBM, CatBoost, MLP 1–2 ชั้น, hurdle, flat MLP, GRU, TCN | **ไม่มี finalist** — ทุกตัวตก MAE gate |
| M5 tuning (ข้อยกเว้น) | Ridge/ET + nested inner CV + shrinkage λ เข้าหา B0 | **Ridge ผ่านทั้งสองหุ้น** |
| M6 robustness | target sensitivity, ถอด feature ทีละตัว, เพื่อนบ้านของ α/λ, regime | FREEZE_ELIGIBLE ทั้งสองหุ้น |
| M7 | final test ครั้งเดียว | ดู §8 |

**Shrinkage (M5)**: `ราคาที่ทาย = L_t + λ × (ราคาจากโมเดล − L_t)` · λ ∈ {0, 0.05, 0.10, 0.25, 0.50, 0.75, 1}
· เลือก α และ λ ใน inner CV 3 block ของแต่ละ outer fold เท่านั้น · ค่าสุดท้าย: KBANK α = 10, ADVANC α = 100, λ = 0.10 ทั้งคู่

## 7. Metric

- **หลัก**: pooled price RMSE (บาท) ต่อหุ้น — ให้น้ำหนักวันที่ผิดใหญ่
- **ประตู MAE ≤ 1%**: กันโมเดลที่ชนะ RMSE ด้วยการเสียวันนิ่งจำนวนมาก
- รอง: MAE, median/P95 error, ทิศทาง, zero-move accuracy, OOS R² = 1 − SSE/SSE_B0, MAE หน่วย tick

## 8. ผลลัพธ์

![v5 main figure](figures/v5_main.png)

*ภาพ 1 — ซ้าย: RMSE ดีกว่า B0 กี่ % ในสามขั้น (dev 741 วัน/หุ้น; แถบดำ = CI 95% conditional block bootstrap ของ M5; final test ไม่มี CI)
ขวา: MAE แย่กว่า B0 กี่ % — Ridge ที่ไม่ย่อแย่กว่า B0 6–7% จึงตกประตู 1%; การย่อ λ = 0.10 แลก RMSE gain บางส่วนเพื่อให้ MAE ปลอดภัย*

**ผลหลัก — final test (M7, one-time)**

| หุ้น | วัน | RMSE candidate | RMSE B0 | ดีขึ้น | OOS R² | MAE candidate | MAE B0 |
|---|---:|---:|---:|---:|---:|---:|---:|
| KBANK | 250 | **0.683479** | 0.689202 | +0.830% | 0.0165 | 0.506235 | **0.506000** |
| ADVANC | 250 | **1.241437** | 1.249000 | +0.606% | 0.0121 | 0.892892 | **0.888000** |

**จาก development สู่ final**

| หุ้น | Ridge ไม่ย่อ (M4, dev) | Ridge + ย่อ (M5, dev) [CI 95%] | final test |
|---|---:|---|---:|
| KBANK | +0.48% (MAE +7.38%) | +0.33% [+0.15, +0.54] (MAE +0.69%) | +0.83% |
| ADVANC | +2.06% (MAE +5.92%) | +0.54% [+0.28, +0.80] (MAE +0.53%) | +0.61% |

→ **สิ่งนี้หมายความว่า** ขนาดของ gain บน final ใกล้กับที่ M5 ประเมินไว้ (ไม่ได้ดีเกินจริงแบบที่มักเกิดเมื่อมี leakage) แต่เล็กพอที่ต้องไม่อ้างว่า "แม่นกว่ามาก"

## 9. Ablation (M6, บน dev)

| หุ้น | การเปลี่ยน | RMSE เทียบ pinned M5 | ยังผ่าน B0 gate |
|---|---|---:|---|
| KBANK | ถอด F1 ทั้งหมด | −0.367% | ไม่ผ่าน |
| KBANK | ถอด `cutoff_position_in_session_range` | −0.311% | ไม่ผ่าน |
| KBANK | ถอด `close_position_20d` | +0.001% | ผ่าน |
| ADVANC | ถอด F1 ทั้งหมด | −0.541% | ไม่ผ่าน |
| ADVANC | ถอด `close_position_20d` / `cutoff_position` | −0.21% | ผ่าน |
| ทั้งสอง | เปลี่ยน target เป็น T0/T1 | — | M5 เลือก B0 ทุก fold |
| ทั้งสอง | เพิ่ม λ หนึ่งขั้น | +0.39% / +0.54% | ตก MAE gate (+1.7% / +1.1%) |

→ ข้อได้เปรียบทั้งหมดมาจาก F1 (โดยเฉพาะตำแหน่งราคาใน range ของวัน) และไม่มีการเปลี่ยนแปลงใดดีกว่า pinned ≥ 1%

## 10. Error analysis (final test)

| หุ้น | ชนิดวัน | วัน | RMSE candidate | RMSE B0 | ทิศทางถูก |
|---|---|---:|---:|---:|---:|
| KBANK | ขยับ | 163 | **0.8464** | 0.8535 | 68.7% |
| KBANK | ไม่ขยับ | 87 | 0.0162 | **0.0000** | — |
| ADVANC | ขยับ | 156 | **1.5713** | 1.5811 | 59.0% |
| ADVANC | ไม่ขยับ | 94 | 0.0351 | **0.0000** | — |
| ADVANC | ขาลง | 78 | 1.4529 | **1.4500** | 43.6% |

- candidate ชนะ B0 ทุก slice ของปี (2025, 2026), ทุกระดับความผันผวน และทุกช่วงราคา ยกเว้น **ADVANC วันขาลง** (แพ้ ~0.2%)
- zero-move accuracy ของ candidate = 0% โดยโครงสร้าง (คำทายต่อเนื่องแทบไม่เคยเท่ากับ L_t พอดี)

## 11. Explainability

feature 11 ตัวของ Ridge · การถอดทีละตัวใน M6 เป็นตัวบอก "โมเดลพึ่งอะไร" (ไม่ใช่เหตุ-ผล): ตัวที่ถอดแล้วแย่ที่สุดคือ F1 ทั้งกลุ่ม และ `cutoff_position_in_session_range` ของ KBANK

## 12. ข้อจำกัด

1. **การเลือกไม่เป็นอิสระทั้งหมด**: M5 ถูกเปิดเป็นข้อยกเว้นหลังเห็นว่า M4 ไม่มี finalist และ shrinkage ถูกออกแบบจากผล M4 — แม้ M5/M6 จะ nested ถูกต้อง ผลจึงไม่ใช่การยืนยันอิสระ
2. **final test ช่วงเดียว 250 วัน** และ **ไม่มี CI/การทดสอบทางสถิติ** ของผล final ในรายงาน — คำว่า "สม่ำเสมอ" ต้องอ่านอย่างระวัง
3. **T3 ไม่ได้ชนะตามกฎ** — owner เลือกเป็นโครงสร้าง ขณะที่กฎแนะนำ T1 · revision 5.2 เปลี่ยน target และ feature พร้อมกัน แยกผลไม่ได้
4. ตะกร้าตลาดใน M2 เป็น proxy 11 หุ้นน้ำหนักเท่า ไม่ใช่ดัชนี SET · ADVANC ไม่มีหุ้นเพื่อนที่ใช้ได้
5. replay ในเครื่อง ≤ 0.0016 วินาที แต่ไม่รวมเวลาข้อมูลมาถึงจริง — ไม่ใช่การรับประกัน latency สด
6. same-seed reproduction ยืนยันว่าโค้ด deterministic ไม่ใช่ความนิ่งทางสถิติ
7. **ช่วง final นี้ใช้แล้ว** — v6 และ v7 นำกลับมาใช้ (reuse) จึงไม่ใช่ untouched อีกต่อไป

## 13. ข้อสรุปและงานต่อ

**คำตอบ**: ใช่ ใน final window นี้ — ระบบที่ freeze ไว้ชนะ B0 บน RMSE ทั้งสองหุ้น แต่ gain เล็ก (0.6–0.8%) และแลกกับ MAE ที่แย่ลงเล็กน้อย
การย่อคำทายเข้าหา B0 คือสิ่งที่ทำให้โมเดลผ่านประตู MAE

งานต่อที่เกิดขึ้นจริง:
- **v5.3**: ใช้ workflow เดิมทั้งหมดแต่เปลี่ยนเป้าเป็น **ราคาปิดวันซื้อขายถัดไป** → [report_v5_3.md](report_v5_3.md)
- package deploy ของ v5.2 Ridge อยู่ที่ [`deployment/README.md`](../../deployment/README.md)

## 14. Reproducibility

| ขั้น | run หลัก | ทำซ้ำ |
|---|---|---|
| Data readiness | `dq-20260910T0215` | DQ01–DQ10 PASS |
| M2 / M3 / M4 | `m2-intraday-run-c` · `m3-feature-run-a` · `m4-model-run-a` (20260910) | run คู่ตรงทุกบิต |
| M5 / M6 | `m5-tuning-run-a` · `m6-robustness-run-a` (20260911) | ตรงทุกบิต |
| MF | `mf-freeze-dry-run-a/-b-20260911` | 17/17 gate |
| M7 | `final-test-v52-untouched` | ครั้งเดียว ไม่มี deviation |

- frozen manifest SHA-256 `08211b07…` · model bundle `artifacts/task3/v5_2/m5-tuning-run-a-20260911/calibrated_models.joblib` (`1e06d291…`)
- implementation commit `b5d709e` · environment Python 3.11.15, NumPy 2.4.6, pandas 3.0.5, sklearn 1.9.0
- torch/xgboost/lightgbm/catboost ต้องตั้ง `OMP_NUM_THREADS=1` ก่อน import

---

## Checklist ตามคู่มือ

| ข้อ | สถานะ |
|---|---|
| ย่อหน้าแรกบอกผล + baseline + so what | ✅ |
| test แยกและใช้ครั้งเดียว | ✅ M7 + hash ก่อน join label |
| fit preprocessing ใน fold | ✅ |
| feature มีจริง ณ 15:59 | ✅ perturbation บนข้อมูลจริง |
| trivial + simple baseline | ✅ |
| เหตุผลของ metric + ประตู MAE | ✅ |
| CI | ⚠️ มีใน M5 (dev) · ไม่มีบน final test |
| multiple comparisons | ⚠️ ไม่ได้ปรับข้ามทุก milestone |
| ablation | ✅ M6 |
| error analysis + slice | ✅ M7 |
| reproducibility | ✅ run คู่ตรงทุกบิต |
