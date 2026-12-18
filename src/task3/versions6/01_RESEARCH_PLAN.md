# Task 3 v6 — Research Plan

- Status: `LOCKED` 2026-10-17 — ทุก decision ล็อกแล้ว ตาม [decision register](README.md#decision-register) · การเปลี่ยนหลังจากนี้ต้องบันทึกเป็น revision พร้อมเหตุผล

## 1. ที่มา

อาจารย์กำหนดให้ใช้ CNN กับ input แบบ spectrogram โดย output ต้องเป็นราคาปิดของวันซื้อขายถัดไป
โจทย์ควรแคบ วัดผลได้ และตอบได้แม้ผลเป็นลบ เพราะงานนี้เป็นงานวิชา ไม่ใช่การเสนอสถาปัตยกรรมใหม่

## 2. โจทย์วิจัยหลัก

> การแปลงข้อมูลราคาระหว่างวันเป็น spectrogram แล้วใช้ CNN ช่วยทำนาย **ราคาปิดของวันซื้อขายถัดไป**
> ของ KBANK และ ADVANC ได้ดีกว่า baseline หรือไม่ และองค์ประกอบใดของ input ที่มีผลจริง

## 3. สมมติฐานย่อย (ablation)

แต่ละข้อคือการทดลองหนึ่งชุดใน M3 เปลี่ยนตัวแปรทีละตัวจาก config อ้างอิงของ M2

| ID | สมมติฐาน | ตัวแปรที่เปลี่ยน | ตอบคำถาม |
|---|---|---|---|
**โมเดลอ้างอิง (D11 `LOCKED` 2026-10-17): hybrid** — สาขา CNN อ่าน spectrogram + สาขาตัวเลขรับ 7 features F0 ของ v5.3
(`overnight_gap`, `previous_day_return`, `return_5d`, `volatility_20d`, `open_to_cutoff_return`, `intraday_range`, `realized_volatility_per_bar`) รวมกันก่อนส่วนท้าย (D1a)
สูตร F0 copy มาจาก `versions5/pipeline/features_v52.py` ตามกติกา AGENTS.md §1 ห้าม import

เหตุผล: ภาพอย่างเดียวไม่เคยชนะ naive ใน 3 งานที่เทียบจริง (P8, P18, P22) ส่วนที่ชนะคือภาพ + ตัวเลข
ยังเป็นงาน "spectrogram → CNN" ตามที่อาจารย์กำหนด เพราะคำถามหลักคือ**ภาพเพิ่มอะไรให้ตัวเลข**

| ID | สมมติฐาน | ตัวแปรที่เปลี่ยนจาก hybrid | ตอบคำถาม |
|---|---|---|---|
| H1 | Hybrid ชนะ baseline (D6) | — (โมเดลอ้างอิงเอง) | วิธีนี้ใช้ได้ไหม |
| H2 | เพิ่ม channel volume ช่วยมากกว่าใช้ return อย่างเดียว | channel ของภาพ | ข้อมูลไหนในภาพมีประโยชน์ |
| H3 | ภาพหลายวันดีกว่าภาพ 1 วัน | ความยาวภาพ | ต้องดูย้อนหลังแค่ไหน |
| H4 | เทรนร่วมกับหุ้น peer ช่วยลด overfit | ข้อมูลเทรน | ข้อมูลน้อยเป็นปัญหาไหม |
| H5 | **ภาพเพิ่มข้อมูลจริง**: hybrid ชนะ "ตัวเลขอย่างเดียว" (ถอดสาขา CNN ออก ส่วนอื่นเหมือนเดิม) | ถอดสาขาภาพ | ภาพมีข้อมูลที่ F0 ไม่มีไหม — **คำถามหลักของ v6** |
| H6 | ส่วนท้ายแบบ HL-Gauss (classification บน bin + ค่าคาดหวัง) ดีกว่า regression MSE | ส่วนท้าย + loss (ตาม D1a) | มองเป้าหมายเป็นการกระจายแล้วดีกว่าไหม |

ทุกตารางผลรายงาน 3 แถวคู่กันเสมอ: **hybrid · ภาพอย่างเดียว (ถอดสาขาตัวเลข) · ตัวเลขอย่างเดียว** เทียบ B0
"ภาพอย่างเดียว" เป็นแถวรายงาน ไม่ใช่สมมติฐานแยก (ไม่เพิ่มจำนวนการทดสอบ)

## 4. Output (D1, D1a)

**D1 `LOCKED`:** ราคาปิดทางการ raw ของวันซื้อขายถัดไป `C_n(t)` หน่วยบาท
`n(t)` คือ session ถัดไปในปฏิทิน SET ไม่ใช่ t + 1 วันปฏิทิน ข้อมูลที่ใช้ได้หยุดที่ 15:59 ของ t
และ `L_t` คือราคาปิดของแท่ง 1m สุดท้ายที่สมบูรณ์ ณ cutoff (นิยามเดียวกับ v5.3 protocol §2)

**D1a `LOCKED` 2026-10-17:** CNN ทายค่าอะไร แล้วแปลงเป็นราคาอย่างไร

| | สเปก |
|---|---|
| **หลัก (R2)** | CNN ทาย `y = log(C_n(t) / L_t)` 1 ค่า · loss MSE บน y (สเกล y ด้วยสถิติจาก train ของแต่ละ fold เท่านั้น) · ราคา `p = L_t · exp(ŷ)` · `ŷ = 0` คือ B0 พอดี |
| **H6 (HL-Gauss)** | CNN ตัวเดียวกัน เปลี่ยนแค่ส่วนท้าย: softmax 100 bin กว้างเท่ากันบน y ∈ [−5%, +5%] · label = Gaussian รอบ y จริง σ = 0.75 × ความกว้าง bin แล้ว integrate ลงแต่ละ bin · loss cross-entropy · ทาย `ŷ = Σ p_k · c_k` แล้ว `p = L_t · exp(ŷ)` · y นอก ±5% (~0.5% ของวัน) ใช้ bin ริมสุดตอนเทรนเท่านั้น metric ใช้ราคาจริง · ไม่จูน σ ใน M3 |
| **ไม่ทำ** | R0 ทายราคาตรง · R3 one-hot ตาม tick · R4 โมเดล quantile แยก (ได้ช่วงราคาจากการกระจายของ H6 แทน) |
| **เหตุผล** | one-hot แพ้ MSE แต่ HL-Gauss ชนะ (P11, P12) · spectrogram CNN ใช้ regression (P6, P18) · ข้อมูลรายวันประมาณด้วยแบบต่อเนื่องได้ (P10) · bin บน log return เลี่ยงปัญหา tick ADVANC เปลี่ยน 0.50 → 1.00 · รายละเอียดใน [ticket 02](../../../.scratch/task3-v6/issues/02-research-regression-vs-classification.md) |
| **ข้อจำกัดที่รู้** | MSE บน log return ≠ RMSE บนราคาพอดี (วันที่ราคาสูงมีน้ำหนักมากกว่าใน price RMSE) · ผลต่างเล็ก ยอมรับได้ |

ทางเลือกที่พิจารณา (เก็บไว้เป็นประวัติ):

| ทาง | CNN ทาย | แปลงเป็นราคา | หมายเหตุ |
|---|---|---|---|
| R0 ราคาตรง | `C_n(t)` | `p = ŷ` | ภาพ spectrogram ไม่มีระดับราคา CNN จึงต้องเดาระดับเอง ไม่ควรใช้ |
| R1 ส่วนต่าง | `C_n(t) − L_t` | `p = L_t + ŷ` | = `T1_GAP` ของ v5.3 เทียบกับตาราง M4 ของ v5.3 ได้ตรง |
| R2 log return | `log(C_n(t) / L_t)` | `p = L_t·exp(ŷ)` | = `T3_LOG_RETURN` ไม่ขึ้นกับระดับราคา รวมหลายหุ้นได้ง่าย |
| R3 คลาสช่องราคา | ความน่าจะเป็นของ −K…+K ticks (รวมหางเป็นคลาส ≤−K, ≥+K) | `p = L_t + tick·E[k]` (ห้ามใช้ argmax) | ใช้ CNN แบบ classification ได้ แต่วันถัดไปกระจายกว้าง (ดูข้างล่าง) ต้องใช้ ~13 คลาสขึ้นไป และ v5.3 Hurdle (A10) ที่แยกวันนิ่ง/วันขยับก็ไม่ชนะ |
| R4 ราคา + ช่วง | quantile 10/50/90 | `p = L_t·exp(q50)` และช่วง `[q10, q90]` | ราคากลางเหมือน R2 แต่ได้ช่วงที่ spectrogram (ความผันผวน) น่าจะช่วยจริง |

ทุกทางต้องให้ผลสุดท้ายเป็นราคา และวัดด้วย price RMSE หน่วยบาท

**การกระจายของ `C_n(t) − L_t` หน่วย tick** (วัด 2026-10-17 บน development 1,122 วันต่อหุ้น · ข้อมูลสำรวจ ไม่ใช่ผลโมเดล)

ช่องราคา SET ขึ้นกับระดับราคา: 100–200 บาท = 0.50 · 200–400 บาท = 1.00
KBANK อยู่ช่วง 102–170.5 จึงใช้ 0.50 ตลอด · ADVANC 164.5–304 ข้ามเส้น 200 กลางช่วง (0.50 → 1.00)

| | 0 tick พอดี | \|k\| ≤ 1 | \|k\| ≤ 2 | \|k\| ≤ 4 | ช่วง | std (บาท) |
|---|---:|---:|---:|---:|---|---:|
| KBANK | 12.4% | 37.6% | 55.6% | 79.0% | −25 ถึง +20 | 2.04 |
| ADVANC | 14.5% | 41.9% | 63.5% | 84.1% | −17 ถึง +25 | 3.01 |

**ข้อสรุป:** วันถัดไป**ไม่ใช่**ปัญหา ±1 tick แบบ same-day ของ v5 (ที่ 0 tick ~40%, \|k\| ≤ 2 ~97%)
เป้าหมายเป็นตัวเลขไม่ต่อเนื่องจริง แต่มีหลายระดับและเรียงลำดับได้ จึงไม่ได้บังคับว่าต้องใช้ classification
เพราะ metric คือ price RMSE ค่าที่ดีที่สุดคือค่าคาดหวัง `E[k]` ซึ่งไม่จำเป็นต้องเป็นจำนวนเต็ม
หางยาว (±17–25 ticks) ส่วนหนึ่งอาจเป็นวัน XD — ตรวจใน M0

## 5. ข้อมูลที่มี

| ข้อมูล | ไฟล์ | ความละเอียด | ช่วง | ขนาด |
|---|---|---|---|---|
| KBANK, ADVANC (development) | `data/final_data/task3-v5-pit-snapshot/development/intraday_*.parquet` | 1m | 2021-01-04 – 2025-08-25 | ~1,124 วัน · median 257 แท่ง/วัน |
| KBANK, ADVANC (sealed) | `.../task3-v5-pit-snapshot/sealed/` | 1m | 2025-08-26 – 2026-09-04 | ห้ามโหลดจนถึง M5 |
| ราคาปิดทางการรายวัน | `.../task3-v5-pit-snapshot/development/official_daily.parquet` | 1d | ตาม development | ใช้ทำ label |
| วันที่ใช้ได้ | `.../task3-v5-pit-snapshot/development/eligible_dates.parquet` | — | — | ผ่าน DQ ของ v5 |
| Peer 18 ตัว (BBL, KTB, SCB, PTT, …) | `data/final_data/task3-v5-peer-snapshot-v52/development/*_1m.parquet` | 1m, 5m | ส่วนใหญ่ 2022 – 2025-08-25 | ~800 วัน/ตัว |
| KBANK, ADVANC, BBL, KTB | `data/final_data/task3-v3-pit-snapshot/*_10M_*.parquet` | 10m | 2017 – 2026-08 | ~2,100 วัน (ทับช่วง sealed — ต้องตัดเอง) |

ทุกไฟล์ intraday มี `open, high, low, close, volume, bar_end, is_complete, session`

**ข้อจำกัดหลัก:** ภาพละ 1 วัน = ~1,100 ภาพต่อหุ้น และ fold แรกของ v5.3 มี train แค่ ~377 วัน
น้อยมากสำหรับ CNN นี่คือเหตุผลของ H4

## 6. Input design space (D2–D5)

**D2 `LOCKED` 2026-10-17 — สัญญาณ**

| | สเปก |
|---|---|
| สัญญาณหลัก | log return ของ**ราคาปิดแท่ง 1 นาที** (`is_complete`, `bar_end <= 15:59`) ของวัน t · คิดเฉพาะภายใน session — ไม่มี return ข้ามพักเที่ยงหรือข้ามคืน |
| แถวบอกทิศทาง | แถวบนสุดของภาพ = ผลรวม log return ในช่วงเวลาของแต่ละ frame STFT (มีเครื่องหมาย) · spectrogram บอกแค่ขนาดการแกว่ง ไม่บอกขึ้น/ลง (P22) |
| ไม่ใช้ | ราคาดิบ (แนวโน้มกลบความถี่ต่ำ, P6) · แท่ง 5 นาที · ราคากลางแท่ง (H+L)/2 หรือ (H+L+C)/3 · deseasonalize · volume (= H2) |

**หลักฐานที่ใช้ตัดสิน** (วัด 2026-10-17 บน development · ข้อมูลสำรวจ ไม่ใช่ผลโมเดล · ตัวเลข KBANK / ADVANC)

| สัญญาณ | แท่ง/วัน (median) | % return = 0 | autocorr lag 1 |
|---|---:|---:|---:|
| ปิด 1 นาที | 240 / 226 | 64% / 65% | −0.44 / −0.44 |
| ปิด 5 นาที | 49 / 46 | 57% / 58% | −0.35 / −0.35 |
| ปิด 15 นาที | 17 / 16 | 50% / 50% | −0.26 / −0.27 |
| (H+L)/2 1 นาที | — | 57% / 53% | −0.36 / −0.40 |
| (H+L+C)/3 1 นาที | — | 40% / 41% | −0.36 / −0.40 |

autocorrelation −0.44 = **bid-ask bounce แรง** (หุ้น tick ใหญ่เทียบราคา) · รวมแท่งหรือใช้ราคากลางลด bounce ได้นิดเดียว แต่ 5 นาทีเหลือ ~49 จุด/วัน ความถี่ใน spectrogram 1 วันหยาบเกินไป · คอลัมน์ `spread` เป็น 0 ทั้งหมด ใช้หา mid bid/ask ไม่ได้
→ ยอมรับ bounce เป็นคุณสมบัติของข้อมูล · ความถี่สูงสุดของภาพจะเป็น bounce เป็นหลัก — ข้อค้นพบที่ต้องเขียนในรายงาน

**D3 `LOCKED` 2026-10-17 — ช่วงเวลาของภาพ**

| | สเปก |
|---|---|
| ความยาว | **240 นาทีซื้อขายสุดท้ายที่จบตรง 15:59** ของวัน t (ภาพ 1 วัน) · ข้อมูลล่าสุดอยู่ตำแหน่งเดียวกันทุกวัน |
| แกนเวลา | ตารางนาทีตามนาฬิกาภายในแต่ละ session · นาทีที่ไม่มีแท่ง = ใช้ราคาปิดก่อนหน้าใน session เดียวกัน (return 0) · ห้ามเติมย้อนกลับ |
| พักเที่ยง | ต่อช่วงเช้ากับช่วงบ่ายติดกัน ไม่มี return ข้ามพัก (D2) |
| นาทีไม่ครบ 240 | เติมศูนย์ทางซ้าย · นับและรายงานจำนวนวันที่ถูกเติม · ไม่ตัดวันทิ้ง (D6) |
| หลายวัน | H3 (ออกแบบตอน M3) |

**หลักฐาน** (development · KBANK / ADVANC): SET เปลี่ยนเวลาเปิดช่วงบ่ายจาก ~14:30 (2021–2023) เป็น 14:00 (2024–2025) → นาทีซื้อขายถึง 15:59 ~240 → ~270 นาที/วัน
240 นาทีจึงพอดีกับทั้งสองช่วง (2021–23 ครอบทั้งวัน · 2024+ ครอบบ่ายทั้งหมด + 120 นาทีท้ายของเช้า) · แท่งที่มีจริงต่อวัน median 240 / 226 (ADVANC มีนาทีไม่มีการซื้อขาย ~8%)
ข้อแลก: ปี 2024+ ภาพไม่เห็น 30 นาทีแรกของวัน — F0 (`open_to_cutoff_return`, `intraday_range`) ครอบส่วนนี้ในสาขาตัวเลข

**D4 `LOCKED` 2026-10-17 — การแปลงเป็นภาพ**

| | สเปก |
|---|---|
| Transform | **STFT** Hann window **32 นาที** hop **8 นาที** · เฉพาะ frame ที่อยู่ในข้อมูล 240 จุดทั้งหมด (ไม่เติมขอบ) → 27 frame · frame สุดท้ายคือ 15:28–15:59 |
| ค่าในภาพ | `log(|X|² + ε)` · **ε = 1e-7** ตั้งใน M0 ให้ frame ที่ราคาไม่ขยับเลย (~1% ของ frame) อยู่ที่ 1st percentile ของ frame ที่ขยับ แทนที่จะโดดไป −27.6 ([04_M0_REPORT.md](04_M0_REPORT.md) §4) · ตัด bin ความถี่ 0 (DC) → 16 แถวความถี่ (คาบ 32 → 2 นาที) |
| แถวทิศทาง (D2) | ผลรวม log return ใน 32 นาทีของแต่ละ frame → 1 แถว |
| ขนาดภาพ | **17 × 27** (16 ความถี่ + 1 ทิศทาง) |
| Normalize | standardize **รายแถว** (แต่ละความถี่และแถวทิศทาง) ด้วย mean/std ที่ fit บน inner-train ของ fold (D8) เท่านั้น · ภาพยังบอกระดับความผันผวนของวันนั้น |
| ไม่ใช้ | CWT (ต้องจัดการ cone of influence, P25) — เขียนเป็นงานในอนาคต ไม่เพิ่มเป็นสมมติฐาน · normalize รายภาพแบบ P1 |
| ข้อจำกัดที่รู้ | แถวคาบ 2 นาทีเป็น bid-ask bounce เป็นหลัก (D2) · normalize รวมทั้งชุดทำให้ภาพมีข้อมูลระดับความผันผวนซ้ำกับ `realized_volatility_per_bar` ใน F0 → ถ้า H5 ไม่ผ่าน อาจเพราะข้อมูลระดับซ้ำ ไม่ใช่รูปร่างไม่มีประโยชน์ ต้องเขียนในรายงาน |
| เหตุผล | STFT ไม่เติมขอบ = ไม่มี edge artifact ที่ขอบขวา (ข้อมูลล่าสุด) · 32/8 สมดุลเวลา/ความถี่ ขนาดใกล้ 20×20 ของ P18 · log power ตาม P6 |

**D5 `LOCKED` 2026-10-17 — หุ้นที่ใช้เทรน**

| | สเปก |
|---|---|
| โมเดลอ้างอิง | **โมเดลเดียวเทรนรวม KBANK + ADVANC** · สาขาตัวเลขเพิ่มตัวบอกหุ้น 1 ตัว (0/1) ต่อจาก F0 7 ตัว |
| วัดผล | แยกรายหุ้นตาม D7 บน 740 แถว/หุ้นเดิม |
| inner split (D8) | แบ่งตามวันที่ ทั้งสองหุ้นใช้ขอบเขตวันเดียวกัน |
| ตัวเทียบ (D6) | ตัวเลขอย่างเดียวและภาพอย่างเดียวเทรนรวมสองหุ้นเหมือนกัน |
| H4 | เพิ่มหุ้น peer 18 ตัวเข้า training เท่านั้น (ไม่วัดผลบน peer) |
| เหตุผล | target (log return), ภาพ (normalize รายแถว) และ F0 (`F0_V52_SCALE_FREE`) ไม่ขึ้นกับระดับราคา จึงรวมได้ตรง ๆ · ข้อมูลเทรนเพิ่มเป็น 2 เท่า (~600 → fold 1, ~1,500 → fold 4) · P1: transfer ชนะ 19/26 ประเทศ |
| ข้อจำกัดที่รู้ | กระบวนการเทรนต่างจาก v5.3 (แยกรายหุ้น) แต่แถววัดผลเหมือนกัน → เทียบตารางได้ · ถ้าสองหุ้นพฤติกรรมต่างกันมาก การรวมอาจแย่ลง |

## 7. Architecture (D9)

**D9 `LOCKED` 2026-10-17**

```text
ภาพ 1×17×27 ─ conv 3×3 pad 1 (8) → BN → LeakyReLU → maxpool 2×2    → 8×8×13
            ─ conv 3×3 pad 1 (16) → BN → LeakyReLU → maxpool 2×2   → 16×4×6 → flatten 384
ตัวเลข 8 (F0 7 ตัว + ตัวบอกหุ้น, standardize บน inner-train) → Dense 16 → LeakyReLU
concat 400 → Dense 32 → LeakyReLU → dropout 0.5 → ส่วนท้าย (D1a: Linear 1 · H6: Linear 100 + softmax)
```

| | สเปก |
|---|---|
| ขนาด | ~14,300 พารามิเตอร์ (ส่วนท้าย regression) |
| flatten | เก็บตำแหน่งเวลา — frame ล่าสุดต้องมีน้ำหนักต่างจาก frame ตอนเช้า (ไม่ใช้ global average pool) |
| Optimizer | AdamW lr 0.001, weight decay 0.0001, batch 64 |
| Epoch | สูงสุด 300 · early stopping patience 20 บน loss ของ inner-val (D8) · คืน weight ของ epoch ที่ดีที่สุด |
| Seed | 340, 341, 342 — ชุดเดียวกันทุก config (D7) |
| การรัน | CPU, `torch.use_deterministic_algorithms(True)`, `OMP_NUM_THREADS=1` · `torch==2.14.0` จาก `requirements_task3.txt` |
| ตัวเทียบ (D6) | ภาพอย่างเดียว = ถอดสาขาตัวเลข (concat 384) · ตัวเลขอย่างเดียว = ถอดสาขาภาพ (concat 16) · ส่วนอื่นเหมือนเดิม |
| ไม่ทำ | ค้นหา hyperparameter ใน M2/M3 · pretrained · augmentation (SpecAugment P4 = งานในอนาคต) |
| กติกา M2 | ถ้าเทรนไม่ขึ้น (loss inner-val ไม่ลด) แก้ได้เฉพาะบั๊ก ตัดสินจาก inner-val เท่านั้น · ห้ามปรับตามผล outer validation |
| เหตุผล | ข้อมูล 600–1,500 แถว → เล็กไว้ก่อน · CNN ลึกขึ้นแย่ลง (P18) · โมเดลใหญ่บนข้อมูลน้อย overfit ทันที (P14) · แม่แบบ block จาก P1 |

## 8. การวัดผล (D6–D8)

**D6 `LOCKED` 2026-10-17 — ตัวเทียบ**

| ตัวเทียบ | นิยาม | บทบาท |
|---|---|---|
| **B0** | `p = L_t` (ราคาปิดแท่ง 1m สุดท้ายที่สมบูรณ์ ณ 15:59) ไม่ fit | ตัดสิน H1 |
| **ตัวเลขอย่างเดียว** | network เดียวกับ hybrid ถอดสาขา CNN ออก เหลือ 7 features F0 · ส่วนท้าย, loss, early stopping, 3 seed เหมือนกันทุกอย่าง | ตัดสิน H5 |
| ภาพอย่างเดียว | network เดียวกับ hybrid ถอดสาขาตัวเลขออก | รายงานเท่านั้น |
| v5.3 M4 ทั้ง 13 โมเดล | **โหลด prediction ที่มีอยู่** `artifacts/task3/v5_3/v53-m4-20260927-c/m4_model_comparison/predictions.parquet` แล้ว join ด้วย (symbol, origin, target, fold) · ไม่ train ใหม่ · อ่านเป็นข้อมูล ไม่ import โค้ด v5.3 | รายงานเท่านั้น |

**Population:** ทุกโมเดลใช้ 1,118 คู่ origin/target และ 740 แถว OOF ต่อหุ้นเดียวกับ v5.3 (ตรวจด้วย `origin_target_pair_sha256` ใน `development_folds_v53.json`)
วันที่สร้างภาพหรือ feature ไม่ได้ = technical failure ที่ต้องรายงาน ห้ามตัดทิ้ง · ถ้า population ไม่ตรง v5.3 ห้ามนำตาราง v5.3 มาเทียบ
เหตุผลที่ตัวเลขอย่างเดียวเป็น network ไม่ใช่ Ridge: ต่างจาก hybrid แค่สาขาภาพ จึงวัดผลของภาพได้ตรง · Ridge อยู่ในตารางอ้างอิง v5.3 อยู่แล้ว

**D7 `LOCKED` 2026-10-17 — metric และเกณฑ์ตัดสิน**

| | สเปก |
|---|---|
| Metric หลัก | pooled row-level OOF **price RMSE หน่วยบาท** ต่อหุ้น (740 แถว/หุ้น) · ไม่เฉลี่ย RMSE ราย fold · ตัดสินแยก KBANK / ADVANC |
| Seed | ทุก config รัน **3 seed** (seed ชุดเดียวกันทุก config) · รายงาน mean ± std |
| เกณฑ์ "ชนะ" (ต้องผ่านครบ 5 ข้อ ต่อหุ้น) | 1. pooled RMSE เฉลี่ยข้าม seed ต่ำกว่าตัวเทียบ · 2. ชนะ ≥3/4 fold (RMSE ราย fold เฉลี่ยข้าม seed) · 3. ไม่มี fold แย่กว่าตัวเทียบเกิน 5% · 4. pooled MAE แย่กว่าตัวเทียบไม่เกิน 1% · 5. **ทุก seed** มี pooled RMSE ต่ำกว่าตัวเทียบ |
| ใช้กับ | H1: hybrid vs B0 · H5: hybrid vs ตัวเลขอย่างเดียว · H2–H4, H6: variant vs hybrid อ้างอิง |
| Secondary (รายงาน ไม่ตัดสิน) | MAE, median / P95 absolute error, mean signed error, ทิศทางของ `C_n(t) − L_t` บนวันที่ราคาขยับ, RMSE skill = 1 − RMSE/RMSE_B0, ผลราย fold · DM test และ block bootstrap ภายใน fold เป็นข้อมูลประกอบ |
| ห้าม | ปัดเศษ / clip / แทนค่าที่ทายไม่ได้ด้วย B0 · ตัดแถวเฉพาะโมเดลใดโมเดลหนึ่ง (prediction ที่ไม่ finite = technical failure) |
| เหตุผล | เกณฑ์ 1–4 = เกณฑ์ finalist ของ v5.3 M4 → บอกได้ตรง ๆ ว่า CNN ผ่านด่านเดียวกับที่ 13 โมเดลของ v5.3 ไม่ผ่านหรือไม่ · ข้อ 5 กันผลจาก seed เดียว (ปัญหาของ P18, P22) · MAE gate ไม่เป็นปัญหาเชิงโครงสร้างแล้วเพราะวันที่ราคาไม่ขยับมีแค่ 12–15% (v5.2 same-day มี ~40%) |

**D8 `LOCKED` 2026-10-17 — fold**

| | สเปก |
|---|---|
| Outer fold (วัดผล) | 4 purged expanding fold จาก `src/task3/versions5_3/registries/development_folds_v53.json` ตามเดิมทุกวัน · validation รวม 740 แถวต่อหุ้น = ชุดเดียวกับตาราง M4 ของ v5.3 |
| Inner split (early stopping) | 20% **ท้าย** ของ train แต่ละ fold ตามเวลา · ตัดวันรอยต่อออก 1 session (label ของวันสุดท้ายใน inner-train คือราคาปิดของวันแรกใน inner-val) |
| Fit อะไรบนอะไร | scaler / normalization ของภาพ / สเกล y fit บน inner-train เท่านั้น · early stopping ดู loss บน inner-val · **ไม่ refit** บน train เต็มหลังหยุด — โมเดลที่หยุดแล้วคือโมเดลที่ทาย outer validation |
| ห้าม | ใช้ outer validation เลือก epoch, hyperparameter หรือ seed |
| ข้อจำกัดที่รู้ | fold 1 เหลือ inner-train ~300 วัน · ไม่ refit = ทิ้งข้อมูล 20% ล่าสุดของแต่ละ fold (เลือกเพราะง่ายและไม่มีช่องรั่ว) · H4 (รวม peer) ช่วยเพิ่มข้อมูล |
| เหตุผล | เทียบกับ 13 โมเดลของ v5.3 M4 ได้ตรงแถวต่อแถว · CNN ต้องมี early stopping แต่ห้ามใช้ชุดวัดผล |

## 9. Paper ที่ต้องอ่าน

อ่านพอเข้าใจว่าคนอื่นทำอะไร วัดผลอย่างไร ไม่ต้องหาช่องว่างระดับโลก 5–8 เรื่องพอ

| # | งาน | อ่านเพื่อ | สถานะ |
|---|---|---|---|
| P1 | Jiang, Kelly & Xiu — *(Re-)Imag(in)ing Price Trends*, Journal of Finance (2023) | CNN บนภาพราคา, วิธีวัดผลที่เข้มงวด | อ่านแล้ว — บันทึกใน ticket 01 |
| P2 | Sezer & Ozbayoglu — time series → image + CNN for trading, Applied Soft Computing (2018) | แปลง time series เป็นภาพ | ข้าม — ภาพจาก indicator ไม่ใช่ spectrogram |
| P3 | Wang & Oates — imaging time series (GAF/MTF) for CNN (2015) | ทางเลือกการแปลงภาพอื่น นอกจาก spectrogram | ไม่จำเป็น — อาจารย์กำหนด spectrogram |
| P4 | Park et al. — SpecAugment (2019) | augmentation บน spectrogram ตอนข้อมูลน้อย | ยังไม่อ่าน |
| P5 | Corsi — HAR model for realized volatility (2009) | ทายความผันผวน — ใช้ถ้าเลือก R4 (ช่วงราคา) | ไม่จำเป็น — ไม่ทำ R4 |
| P6 | Jia, Gao & Deng — *Stock Market Prediction Based on Time-frequency Analysis and CNN*, J. Phys.: Conf. Ser. 2224 (2022) | STFT + CNN + regression ตรงโจทย์ที่สุด | อ่านแล้ว — สูตรตั้งต้นที่ดี แต่ไม่มี naive baseline · ticket 01 |
| P7 | Du, Fernandez-Reyes & Barucca — *Image Processing Tools for Financial Time Series Classification* (arXiv 2008.06042) | CWT scalogram + COI + CNN | อ่านแล้ว — ≈ ทายขึ้นตลอด (57.7% vs 56.8%) · ticket 01 |
| P8 | Kim & Kim — feature fusion LSTM-CNN, PLOS ONE (2019) | hybrid ภาพ + ตัวเลข (H5) | อ่านแล้ว — ภาพอย่างเดียวแพ้ naive · ticket 01 |
| P9 | Gil et al. — arXiv 2408.12408 | ตัวอย่างฝึกตรวจ leakage: wavelet denoising + ผลดีมาก | ยังไม่อ่าน |
| P10 | Hausman, Lo & MacKinlay — ordered probit, JFE (1992) / NBER w3888 | ราคาเป็นช่องที่มีลำดับ (D1a) | อ่านแล้ว — ticket 02 |
| P11 | Imani & White — distributional losses, ICML (2018) | regression ผ่าน classification + soft label (D1a) | อ่านแล้ว — ticket 02 |
| P12 | Farebrother et al. — *Stop Regressing*, ICML (2024) | ทำไม classification บางครั้งชนะ MSE (D1a) | อ่านแล้ว §1–5 — ticket 02 |
| P13 | Cao, Mirjalili & Raschka — CORAL (2020) | ordinal output ใน neural network (D1a) | ข้าม — HL-Gauss ครอบคลุมแล้ว |
| P14 | Komori — CNN + transfer learning, SSRN 3756702 | แท่งเทียน + Inception v3 | อ่านแล้ว — หลักฐานอ่อน (แพ้ baseline ง่ายตามตารางตัวเอง) |
| P15 | Jain et al. — CNN Trading System, IJARSCT (2025) | indicator → ภาพ 12×15 | อ่านแล้ว — ไม่มีผลเชิงตัวเลข |
| P16 | Zhang Wei — arXiv 2508.02356 (crypto) | CNN 1D หลายสเกล + attention | อ่านแล้ว — ไม่มีรายละเอียดพอตรวจ |
| P17 | Torrence & Compo — *A Practical Guide to Wavelet Analysis*, BAMS (1998) | CWT และ cone of influence (D4) | ยังไม่อ่าน — อ่านถ้าเลือก CWT |
| P18 | Zhao, Shen, Zhu & Yao — *Forecasting Wavelet Transformed Time Series with Attentive Neural Networks*, ICDM (2018) | scalogram CNN + regression **เทียบ naive** | อ่านแล้ว — CNN อย่างเดียวแพ้ naive ที่ 1 ขั้น · ticket 01 |
| P22 | Zeng, Kaur, Siddagangappa, Balch & Veloso — *From Pixels to Predictions: Spectrogram and Vision Transformer*, ICAIF (2023) | spectrogram + ตัวเลข (H5), CWT, ViT | อ่านแล้ว — หุ้น ≈ naive ≈ ตัวเลขอย่างเดียว · ticket 01 |
| P23 | Sim, Kim & Ahn — *Is Deep Learning for Image Recognition Applicable to Stock Market Prediction?*, Complexity (2019) | CNN บนภาพกราฟ 1 นาที | อ่านแล้ว — เลือก hyperparameter บน test, ไม่ใช้เป็นหลักฐาน |
| P24 | Zhang & Hua — *Major Issues in High-Frequency Financial Data Analysis: A Survey*, Mathematics (2025) | intraday seasonality, SNR ต่ำ (D2) | อ่านแล้ว §2, §3.2, §3.4 — ควร deseasonalize return |
| P25 | Chen, Gupta & Gupta — *Exploiting the Cone of Influence ... ERP/EEG Classification*, Brain Sciences (2022) | จัดการขอบภาพ CWT (D4) | อ่านแล้ว — ใส่ศูนย์นอก COI ดีขึ้นชัด แต่เป็น EEG |
| P26 | So & Xu — *Forecasting Intraday Volatility and Value-at-Risk with High-Frequency Data*, APFM (2013) | ความผันผวนระหว่างวันในตลาดเอเชีย (D2) | อ่านได้แค่ abstract · วัดข้อมูลเราเองแทน — ticket 01 |

แผนอ่านและตารางบันทึกอยู่ใน ticket [`.scratch/task3-v6/issues/01-research-reading-day.md`](../../../.scratch/task3-v6/issues/01-research-reading-day.md)

ระวังงานที่ทำ wavelet denoising ทั้ง series ก่อนแบ่ง train/test — ผลดีมากมักมาจาก leakage

ช่องว่างของเราอาจเล็ก เช่น "ตลาดไทย ข้อมูล 1 นาที เปรียบเทียบ spectrogram CNN กับ baseline อย่างเป็นธรรม"

## 10. อะไรนับเป็นข้อค้นพบ

- ตาราง ablation H1–H5 ครบทุกข้อ พร้อม mean ± std ข้าม seed
- คำอธิบายว่าทำไมได้ผลหรือไม่ได้ผล พร้อม error case (โมเดลพลาดในวันแบบไหน)
- ผลลบที่วัดอย่างเป็นธรรม มีค่าเท่ากับผลบวก

## 11. ความเสี่ยงที่รู้แล้ว

- **ข้อมูลน้อย** — ใน v5.3 โมเดล neural (GRU/TCN/MLP) แย่ที่สุดในตาราง เพราะ train ไม่กี่ร้อยวัน
- **ขอบขวาของภาพ** — STFT/CWT บิดเบือนปลาย window ซึ่งคือข้อมูลล่าสุดก่อน cutoff · CWT เรียกบริเวณนี้ว่า cone of influence (P7, P17)
- **มีงานเดียวที่เทียบ naive (P18) และ CNN บน scalogram อย่างเดียวแพ้ naive ที่ 1 ขั้น** — P6 ไม่มี "ราคาไม่เปลี่ยน", P7 ≈ "ทายขึ้นตลอด" · CNN อาจไม่ชนะ B0 และนั่นเป็นคำตอบที่มีค่า
- **ช่วงพักเที่ยงและข้ามคืน** — รอยต่อในสัญญาณ ทำให้เกิดความถี่ปลอมในภาพ
- **ฤดูกาลระหว่างวัน** — วัดแล้ว (development): ความผันผวนแทบคงที่ทั้งวัน พุ่งแค่ 15 นาทีแรก · deseasonalize ช่วยน้อย (ticket 01)
- **return 1 นาทีเป็นค่าไม่ต่อเนื่องและมี bid-ask bounce แรง** — ~64% ของแท่งราคาไม่ขยับ, autocorr lag 1 = −0.44 · รวมเป็น 5 นาทีไม่ช่วย (D2) · ความถี่สูงสุดของ spectrogram จะเป็น bounce
- **เวลาเปิดช่วงบ่ายเปลี่ยนในปี 2024** (14:30 → 14:00) → แก้ด้วยภาพ 240 นาทีท้ายที่จบ 15:59 (D3) · M0 ตรวจว่าวันไหนนาทีไม่ครบ
- **ชุดทดสอบเป็น reuse** — ผล M5 อ่อนกว่า untouched test ต้องรายงานตามจริง
- **ใช้เวลากับภาพมากเกินไป** — M2 ต้องทำแบบหยาบให้ครบวงจรก่อน
