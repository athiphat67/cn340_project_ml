# Task 3 v5 — Revision 5.2: scale-free features and the T3 target

- Revision: `5.2-scale-free` supersedes `5.1-phase0`
- Status: `ACCEPTED_FOR_M2` — owner approval 2026-09-10 in current task
- Run: `artifacts/task3/v5_2/v52-20260910`
- Declared by: owner request, 2026-09-10 — "เปลี่ยน target เป็น T3 + จัดการ level feature, rerun M0 + M1 + M2"

## 1. สิ่งที่เปลี่ยนสองแกน

| แกน | 5.1 | 5.2 |
|---|---|---|
| Feature set | `F0_V5_MINIMAL` 8 ตัว มี raw price level 2 ตัว | `F0_V52_SCALE_FREE` 7 ตัว ไม่มี level เลย |
| Target | `T1_GAP` = `C_t - L_t` | `T3_LOG_RETURN` = `log(C_t / L_t)` |

### 1.1 Feature ที่เปลี่ยน

| เดิม | ใหม่ | เหตุผล |
|---|---|---|
| `cutoff_price`, `previous_official_close` | `overnight_gap` = `L_t / C_(t-1) - 1` | เก็บสิ่งที่ level สองตัวบอกร่วมกัน คือราคาวันนี้อยู่ตรงไหนเทียบราคาปิดเมื่อวาน โดยไม่พาระดับราคาเข้าโมเดล |
| `realized_volatility` = `sqrt(Σ r²)` | `realized_volatility_per_bar` = `sqrt(Σ r² / n)` | รูปเดิมโตตามจำนวนแท่ง ซึ่งอยู่ระหว่าง 120-279 ต่อ session จึงปน "วันนี้ยาวแค่ไหน" เข้าไปในฟีเจอร์ความผันผวน (`03_PROTOCOL.md` §9 limitation 1) |
| อีก 5 ตัว | ไม่เปลี่ยน | เป็นอัตราส่วนอยู่แล้ว |

`cutoff_price` ยังอยู่ในตารางในฐานะ **price anchor** สำหรับ inverse transform และ `B0`
แต่ไม่อยู่ใน `FEATURE_NAMES_V52` และไม่เคยถึงโมเดล มี test ล็อกไว้

## 2. หลักฐานที่ใช้ประกาศ — จาก development ล้วน

### 2.1 Level feature ทำให้ต้นไม้ extrapolate ไม่ได้

วัดบน population ที่ freeze แล้ว 1,119 วัน ไม่แตะ final test

| symbol | fold | ช่วง `cutoff_price` ตอน train | ช่วงตอน validate | validation ที่อยู่นอกช่วง |
|---|---|---|---|---:|
| ADVANC | 3 | [164.50, 240.00] | [196.00, **299.00**] | **35.7%** |
| ADVANC | 4 | [164.50, 299.00] | [261.00, 304.00] | 4.9% |
| KBANK | 1-4 | [102.00, 170.50] | อยู่ในช่วงทั้งหมด | 0.0% |

ExtraTrees ทำนายนอกช่วงที่ train เห็นไม่ได้โดยธรรมชาติ ทุกแถวนั้นถูกบีบเข้า leaf ที่ใกล้ที่สุด
ข้อบกพร่องนี้กระทบ ADVANC หนักและไม่กระทบ KBANK เลย

### 2.2 Target แบบ THB มี scale ลอยตามระดับราคา

| symbol | ราคาเฉลี่ย 2021 → 2025 | SD ของ gap (THB) | SD ของ log return |
|---|---|---:|---:|
| ADVANC | 183 → 285 | **1.73×** | 1.19× |
| KBANK | 130 → 158 ไม่เทรนด์ | 1.31× | 1.36× |

หลักฐานหนุน T3 ชัดสำหรับ ADVANC และ **เป็นกลางสำหรับ KBANK** ไม่เคลมเกินกว่านั้น

## 3. ผลหลัง rerun — population ไม่เปลี่ยน จึงเทียบตัวเลขข้ามรุ่นได้

`eligible_dates_sha256` ของ 5.2 เท่ากับของ 5.1 ทุกบิต แปลว่าให้คะแนนบนแถวเดียวกัน 741 แถวต่อ cell
gate `POPULATION_UNCHANGED` บังคับข้อนี้ ถ้าไม่ผ่านห้ามเทียบตัวเลขข้ามรุ่นเด็ดขาด

### 3.1 Scale-free feature ช่วยจริง และช่วยตรงที่หลักฐานทำนายไว้

pooled price RMSE บน 741 แถวเดียวกัน บวกคือดีขึ้น

| symbol | target | model | 5.1 | 5.2 | เปลี่ยน |
|---|---|---|---:|---:|---:|
| ADVANC | T1 | A0_RIDGE | 1.0486 | 1.0332 | **+1.47%** |
| ADVANC | T3 | A0_RIDGE | 1.0593 | 1.0338 | **+2.41%** |
| ADVANC | T3 | B2_OLS | 1.0610 | 1.0338 | **+2.56%** |
| KBANK | T1 | A1_EXTRATREES | 0.5110 | 0.5033 | +1.52% |
| KBANK | T1 | A0_RIDGE | 0.5020 | 0.5012 | +0.14% |

ADVANC ได้ประโยชน์มากที่สุดจากการถอด level ตรงกับที่ §2.1 ทำนาย ส่วน KBANK ได้จาก
การ normalise volatility เป็นหลัก ซึ่งเห็นชัดใน ExtraTrees

### 3.2 กฎเลือก target ที่ freeze ไว้ **ยังเลือก T1_GAP**

รัน `_select_targets` ตัวเดิมด้วย threshold ชุดเดิมบนฟีเจอร์ใหม่ ผลคือ T3 ไม่ผ่าน gate

| symbol | anchor | T3 ดีกว่า T1 | ชนะ fold | worst fold |
|---|---|---:|---:|---:|
| KBANK | A0_RIDGE | −0.26% | 2/4 | +0.68% |
| KBANK | A1_EXTRATREES | −0.30% | 1/4 | +0.96% |
| ADVANC | A0_RIDGE | −0.05% | 2/4 | +0.23% |
| ADVANC | A1_EXTRATREES | −0.46% | 1/4 | +0.87% |

**T3 จึงถูก freeze ในฐานะการตัดสินใจเชิงโครงสร้างที่เจ้าของงานประกาศ ไม่ใช่เพราะกฎเลือกให้**
บันทึกไว้ใน `registries/target_manifest_v52.json` ช่อง `disagreement_notice`
ใครอ่านผล 5.2 ต้องรู้ข้อนี้

### 3.3 สิ่งเดียวที่ชนะ B0 ได้ในโปรเจกต์นี้

| symbol | comparator | T1 | T2 | T3 |
|---|---|---:|---:|---:|
| ADVANC | `B1_TRAIN_MEAN` vs `B0` | −0.01% | +0.10% | **+0.11%** |
| KBANK | `B1_TRAIN_MEAN` vs `B0` | −0.38% | −0.41% | −0.40% |

ADVANC มี drift เล็ก ๆ จาก cutoff ถึงราคาปิด และ **drift นั้นรอดข้ามเทรนด์ราคาเฉพาะเมื่อ
เขียนเป็น return ไม่ใช่เขียนเป็นบาท** นี่คือหลักฐานเชิงวัดที่หนุน T3 มากที่สุดในรอบนี้
และเป็นผลที่ตกมาจากเหตุผลเรื่อง scale โดยตรง ไม่ได้หาเหตุผลย้อนหลัง

ขนาด +0.11% ห่างจาก gate 2% มาก จึงไม่เปลี่ยนคำตัดสินอะไร แต่ต้องรายงานเพราะเป็นครั้งแรก
ที่มีอะไรชนะ no-change ได้

### 3.4 M1 baselines บน T3

| symbol | B0 | B1_TRAIN_MEAN | B2_OLS_F0 |
|---|---:|---:|---:|
| KBANK | 0.4932 | 0.4952 (−0.40%) | 0.5026 (−1.89%) |
| ADVANC | 1.0296 | **1.0285 (+0.11%)** | 1.0338 (−0.41%) |

ยังไม่มี learned model ตัวไหนชนะ B0 ตาม `02_MILESTONES.md` §5 ถือว่า M1 ผ่านได้
แต่ห้ามอ้างว่ามี predictive signal

### 3.5 M2 ladder บน T3 — REJECT ทั้งหมดอีกครั้ง

| Experiment | KBANK ridge / trees | ADVANC ridge / trees | ชนะ B0 | Decision |
|---|---|---|---|---|
| `D1D_MKT_DAILY` | −1.45% / +0.14% | −0.23% / +0.16% | ไม่ | `REJECT` |
| `D2D_SECTOR_DAILY` | −0.22% / +0.16% | −0.64% / −1.52% | ไม่ | `REJECT` |
| `D3_LIQ` | −0.26% / +0.15% | +0.01% / −0.07% | ไม่ | `REJECT` |

champion ยังเป็น `EXP_M2_D0_PARENT` เหมือนรุ่น 5.1 การแก้ฟีเจอร์ยกระดับพื้นขึ้นมา
แต่ไม่เปลี่ยนคำตอบว่าข้อมูลชั้นที่ทดสอบได้ตอนนี้ไม่เพิ่ม signal

## 4. Impact analysis — หลักฐานอะไรของ 5.1 ยังใช้ได้

ทำตาม `02_MILESTONES.md` §2.3

| หลักฐาน 5.1 | สถานะ | เหตุผล |
|---|---|---|
| `DQ01`-`DQ10` และ session facts | **ยังใช้ได้** | กติกา eligibility ข้อ 1-5 ไม่เปลี่ยน และเป็นเรื่องคุณภาพข้อมูล ไม่ใช่ฟีเจอร์ |
| `registries/scoring_manifest.json` | **ยังใช้ได้** และเป็น reference ของ 5.2 | population เท่ากันทุกบิต |
| `registries/development_folds.json` | **ยังใช้ได้** | derive จาก population เดิม |
| `registries/data_source_contracts.json` | **ยังใช้ได้** | เป็นเรื่อง source ไม่ขึ้นกับ target/feature |
| `data/final_data/task3-v5-daily-snapshot` | **ยังใช้ได้** | ข้อมูลดิบ ไม่ขึ้นกับ revision |
| `registries/target_manifest.json` (T1) | **SUPERSEDED** | ถูกแทนด้วย `target_manifest_v52.json` แต่เก็บไว้เป็นประวัติ |
| `registries/baseline_reference_manifest.json` | **SUPERSEDED** | M1 ของ 5.2 สร้าง reference ใหม่บนฟีเจอร์และ target ใหม่ |
| ผล M0/M1/M2 ของ 5.1 ทั้งหมด | **SUPERSEDED ไม่ใช่ INVALIDATED** | ยังถูกต้องตามอินพุตของมันเอง และเป็นหลักฐานเปรียบเทียบใน §3.1 ห้ามลบ |
| `final test` | **ยังไม่ถูกแตะ** | ไม่มี stage ไหนอ่าน `sealed/` gate `FINAL_TEST_ISOLATION` ยืนยัน |

สิ่งที่สำคัญที่สุดคือ **final test ยังสะอาด** การเปลี่ยน revision ครั้งนี้จ่ายด้วย development
เท่านั้น ไม่ได้จ่ายด้วย holdout

## 5. ข้อจำกัดและความเสี่ยงที่ต้องบันทึก

1. **นับสมมติฐานเพิ่ม** รอบนี้เพิ่ม target decision ครั้งที่สองและ feature revision หนึ่งครั้ง
   ทับกับ 20 spec ของ v4 และ 194 สมมติฐานที่ไม่ได้นับของ v2/v3 ตัวเลข p หรือ CI ใด ๆ
   ที่รายงานต่อจากนี้ต้องอ่านโดยรู้ว่าไม่ได้ปรับ multiplicity
2. **เปลี่ยนสองอย่างพร้อมกัน** การถอด level กับการ normalise volatility อยู่ใน revision เดียว
   ผลของสองอย่างนี้จึงแยกกันไม่ได้ในรอบนี้ ถ้าต้องแยกให้ทำเป็น ablation ใน `M6`
3. **Tick size หายไป** ระดับราคาเป็นตัวกำหนด tick size ของ SET และ target คือ gap ที่วัดเป็น tick
   การถอด level ออกจึงถอดข้อมูล tick size ออกไปด้วย ทางแก้ที่ scale-free คือ `tick(L_t)/L_t`
   ซึ่งต้องใช้ตาราง tick ของ SET เลื่อนไปเป็นงานของ `M3`
4. **กฎไม่ได้เลือก T3** ดู §3.2 ถ้าเจ้าของงานต้องการให้ผลตามกฎ ต้องกลับไป T1 ซึ่งทำได้ด้วย
   `--target T1_GAP` โดยไม่ต้องแก้โค้ด

## 6. Reproduce

```bash
.venv/bin/python -m src.task3.versions5.pipeline.v52_runner --run-id <new-id>
```

อ่าน `configs/phase0_v52.yaml` ซึ่งต่างจาก `phase0.yaml` แค่ feature set, reference target
และ path ของ manifest ส่วน population, folds, metrics และ threshold เป็นค่าเดิมของ 5.1 ทั้งหมด

ไม่มีไฟล์ของ 5.1 ถูกแก้แม้แต่ไฟล์เดียว `code_digests()` เก็บ digest รายไฟล์ run ของ 5.1
จึงยังตรวจสอบย้อนได้
