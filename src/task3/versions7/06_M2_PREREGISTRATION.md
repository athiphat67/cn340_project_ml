# Task 3 v7 — M2 Pre-registration

- Status: `LOCKED` 2026-10-18 · ล็อกด้วย commit ที่เพิ่มไฟล์นี้ และ tag `v7-m2-prereg` · หลักฐานเวลาคือเวลาที่ GitHub รับ push (E16: M2-c)
- run: `v7-m2-20261018-a` · โค้ด: [pipeline/m2.py](pipeline/m2.py), [pipeline/m3.py](pipeline/m3.py) · config: [configs/m2.yaml](configs/m2.yaml), [configs/m3.yaml](configs/m3.yaml) · test `tests/test_task3_v7_m2_m3.py` (รวม test ของ v7 = 46 ข้อผ่าน)
- ตั้งแต่ commit นี้ห้ามแก้โค้ด, config, น้ำหนัก, λ, ρ, variant และ seed จนกว่า M3 จะจบ ยกเว้นแก้บั๊กผ่าน §10 ก่อนเปิดชุดวัดผล

## 1. สิ่งที่จะวัด

ราคาปิดทางการของ KBANK และ ADVANC ของ target `2026-09-07` → `2026-11-20` (origin `2026-09-04` → `2026-11-19`) ราว 54 วัน/หุ้น · วันสิ้นสุดตายตัว (E10) · เปิดข้อมูลครั้งเดียวหลังตลาดปิด 2026-11-20 และให้คะแนนครั้งเดียว

## 2. โมเดลที่แช่แข็ง

เทรนบนทุก origin ถึง 2026-09-03 (pre2021 + dev + reuse, label สุดท้าย 2026-09-04) · 4,549 แถว (KBANK 2,275, ADVANC 2,274) · inner-val = 20% ท้ายตามวันที่ (910 แถว เริ่ม 2024-10-15) ตัด 1 session · scaler และ normalization fit บน inner-train · early stopping บน inner-val · ไม่ refit (E9-b)

| ขั้น | โมเดล | λ (E15) | `mean_train(ŷ_ens)` |
|---|---|---:|---:|
| 0 | B0 `p = C_t` | — | — |
| 1 | B0 + XD | — | — |
| 2 | drift (ค่าเฉลี่ย `y_adj` ของแถวเทรน: KBANK 0.000270, ADVANC 0.000490) | — | — |
| 3 | F0-linear (OLS บนทุกแถวเทรน) | 0.2 | 0.000380 |
| 4 | ภาพอย่างเดียว V-C | 0.2 | 0.000597 |
| **5** | **hybrid V-C (โมเดลหลัก)** | **0.2** | 0.000796 |
| sens. | hybrid V-A | 0.2 | 0.000695 |
| sens. | hybrid raw | 0.2 | 0.000580 |
| sens. | hybrid V-C ไม่ตัดปันผลใน label | 0.2 | 0.000703 |
| sens. | ρ = 0.9 กับขั้น 1 และขั้น 5 | — | — |

**ราคาที่ทาย:** `p = C_t · exp(λ · (ŷ_ens − mean_train)) − ρ · D_{t+1}` · ŷ_ens = เฉลี่ย 10 seed (340–349) · ρ = 1.0 · `D` นับเฉพาะเหตุการณ์ที่ประกาศก่อนวัน t (E3)

**ปันผลในช่วงวัดผล:** KBANK XD 2026-09-09 ปันผลระหว่างกาล 2.00 บาท ประกาศ 2026-08-27 · ADVANC ไม่มี

## 3. น้ำหนักและไฟล์ที่ล็อก

| ไฟล์ | SHA-256 |
|---|---|
| `registries/m2_final_models.pt` (น้ำหนัก 50 เครือข่าย + scaler + OLS + λ + mean_train, commit ด้วย `git add -f`) | `c8d5610d80438bf7b9895bf1273026cb43dc74ff128fe1b9643866336e410874` |
| `registries/xd_ledger.csv` | `76c0c08b88fe4b5244979208f6bd9b5fe4475c2817b11d8029982385f07e6552` |
| `configs/m3.yaml` | `db68ab5ab05277af083bbf700cd1ebd19a5f618301ce32cf80c66a359586c1e8` |
| `configs/m2.yaml` | `5cd25958da962c3e8256a6b381af9030e8c0d7eabba9902681ec6e776e305caa` |
| `pipeline/m3.py` | `f4d6d4e16cbccb018db40bd8ad10fa5d8365a34fb94ae6e372799610bcd617ea` |
| `pipeline/m2.py` | `269ab0ca1fd8f316e84e91492f34ef6502cc4047fb87757022f4150270b37417` |
| `pipeline/m1.py` | `eb44edd4a425a139979befaa1d2c1f7c14dc1bcd231f8c017efaae4e4d07d16d` |
| `pipeline/m0.py` | `7edb55b47e0176073116bb5abfdf3db3b0ce6faae3bdc1b377503317edb8dba8` |
| `pipeline/features.py` | `8a2154a95b8c2d3d83e9f97844d9d13f0257b41130bf04dab27cbc5987f65e3f` |
| `pipeline/images.py` | `43899b080dc3e49f82b4fd22796b3c5e3abb6ec38f40f7761f9066a1f342f9d6` |
| `pipeline/model.py` | `c008a3f818b0f45a1dfec0ccb600772dda9a477b99c9effa5149d26c2053c8ad` |
| `pipeline/xd.py` | `c91c847564704d1c31e0c4a096597df108611970ac1ea679beaa189c105fc4f9` |

**ตรวจแล้ว:**
- เทรนซ้ำทั้งชุดไปที่ path อื่นได้ไฟล์ SHA-256 เท่ากันทุก byte
- `predict_state` บนแถวเทรนให้ค่าเฉลี่ยเท่ากับ `mean_train` ที่เก็บไว้ทุกโมเดล
- `m3.py` เช็ก SHA-256 ของน้ำหนักก่อนรัน ถ้าไม่ตรงจะหยุด

## 4. ข้อมูลที่จะดาวน์โหลด (หลังตลาดปิด 2026-11-20 เท่านั้น)

เจ้าของเป็นคนดาวน์โหลด เพราะ Claude เข้า SETSMART ไม่ได้ ใช้แหล่งเดียวกับ snapshot ของ v5 ดังนี้

| ไฟล์ | แหล่ง | รูปแบบ |
|---|---|---|
| `data/raw/task3-v7-m3/intraday_KBANK.parquet`, `intraday_ADVANC.parquet` | MetaTrader 5 M1 export ของ KBANK / ADVANC แล้ว normalize แบบเดียวกับ `data/final_data/master_dataset_1min_&_5min/1m/` | column contract 26 คอลัมน์ของ master dataset · ต้องมีอย่างน้อย `timestamp`, `bar_end`, `trade_date`, OHLC, `session` (`morning` / `afternoon` / `closing_label`), `is_complete` · ครอบ 2026-09-07 ถึง 2026-11-20 |
| `data/raw/task3-v7-m3/official_daily.parquet` | SETSMART EOD (`src/data_ingestion/fetch_setsmart_eod.py` + `normalize_setsmart_eod.py`) | schema `official_daily` (`symbol`, `trade_date`, `close`, …) ของทั้งสองหุ้น ครอบช่วงเดียวกัน |

ก่อนรันอะไร ให้บันทึกแหล่ง เวลาที่ดาวน์โหลด และ SHA-256 ของทั้ง 3 ไฟล์ใน EXPERIMENT_LOG · `m3.py` บันทึก SHA-256 ซ้ำใน `m3_summary.json`

## 5. คำสั่งที่จะรันใน M3 (ครั้งเดียว)

```bash
git diff v7-m2-prereg -- src/task3/versions7/pipeline src/task3/versions7/configs src/task3/versions7/registries
OMP_NUM_THREADS=1 .venv/bin/python -m src.task3.versions7.pipeline.m3 \
  --config src/task3/versions7/configs/m3.yaml --run-id v7-m3-20261120-a
```

คำสั่งแรกต้องว่าง · `m3.py` ไม่ยอมรันก่อน 2026-11-20 16:40 เวลากรุงเทพ

## 6. กฎที่ล็อกไว้ใน `m3.py`

1. **population:** กฎ E13-c (ปฏิทินรายวันกับ 1m ตรงกัน และ close ของแท่ง ATC = ราคาปิดทางการทั้งวัน t และ t+1) บน origin 2026-09-04 → 2026-11-19 · วันที่ไม่ผ่านไม่ใช้และรายงาน ห้ามซ่อมค่า · **ใช้เฉพาะวันที่ผ่านทั้งสองหุ้น** เพื่อให้อนุกรม E11-b มีหนึ่งค่าต่อวัน
2. **feature, ภาพ, label:** โค้ดเดียวกับ M0 (`build_dataset`, `build_images`) · ประวัติราคาปิดรายวันจาก development + sealed
3. **ตาราง decomposition:** ทุกแถวของ README ต่อหุ้น + pooled · RMSE บาท, skill เทียบ B0 และ B0+XD, DM p, bootstrap 95% CI, วันชนะ/แพ้, % gain จาก top-7 วัน · ขั้น 6 = hybrid เทียบ F0-linear
4. **H1 (descriptive):** B0+XD เทียบ B0 พร้อมจำนวนเหตุการณ์ XD · ไม่อยู่ใน Holm (E11-a)
5. **H2:** hybrid V-C + XD < B0 + XD · **H3:** hybrid V-C + XD < F0-linear + XD · squared log error เฉลี่ยสองหุ้นรายวัน · DM ด้านเดียว Newey–West lag 3 + HLN, t_{n−1} · **Holm α = 0.05 บน H2, H3** · bootstrap block 5 วัน 10,000 ครั้ง seed 340 (E11-b, E11-c)
6. **คำตัดสิน E12:** λ ของ hybrid = 0 → "ไม่มีข้อมูล" · ขั้น 5 แย่กว่าขั้น 1 (RMSE บาท) ในหุ้นใดหุ้นหนึ่ง → "ทำร้าย" · ไม่แย่กว่าทั้งสองหุ้น → "ไม่ทำร้าย" · H2 หรือ H3 ผ่าน Holm → "ค้นพบ" (รายงานเพิ่ม)
7. **`atc_jump`:** corr กับ `y_adj` ต่อหุ้นและ pooled พร้อม CI (exploratory, E6-b)

## 7. ผลที่คาด (ประกาศล่วงหน้า)

- **H2, H3: คาดว่า null** (E12-b) · บน dev λ × ŷ ของ CNN แกว่งราว 0.0001 แทบเท่ากับ B0+XD และ hybrid แพ้ F0-linear 0.15% ([05_M1_REPORT.md](05_M1_REPORT.md))
- **คำตัดสิน E12:** "ไม่ทำร้าย" หรือ "ทำร้าย" ก็ได้ เพราะส่วนต่างระหว่างขั้น 5 กับขั้น 1 เล็กมาก (บน dev ไม่ถึง 0.1%)
- **H1:** มี XD เพียงครั้งเดียว (KBANK 2026-09-09) ผลจึงขึ้นกับวันเดียว
- **power:** ราว 54 วัน × 2 หุ้น ตรวจจับ effect เล็กกว่า ~1% ไม่ได้ (README)

## 8. H1 บนช่วง reuse (E10-c)

ρ = 1 ไม่ได้ fit จึงรายงานบน reuse ได้ · 250 origin/หุ้น (2025-08-25 → 2026-09-03) ผ่านกฎ E13-c ครบ ไม่มีวันถูกตัด

| | KBANK | ADVANC | pooled (log) |
|---|---:|---:|---:|
| เหตุการณ์ XD | 2 | 2 | 4 |
| RMSE B0 | 2.4595 | 4.7527 | 0.012806 |
| RMSE B0 + XD | 2.4837 | 4.4651 | 0.012533 |
| ส่วนต่าง | −0.99% | **+6.05%** | +2.1% |

ทิศทางเหมือน dev (KBANK แย่ลง, ADVANC ดีขึ้น) แต่ขนาดใหญ่กว่าเพราะ ADVANC มีปันผลก้อนใหญ่ในช่วงนี้ · ไม่มีโมเดลใดถูกให้คะแนนบน reuse

## 9. ที่ M2 เลือกเองเพราะสเปกไม่ได้ระบุ

1. **population ของ reuse และชุดวัดผลใช้กฎ E13-c** (dev ใช้ population ของ v5.3 ที่ล็อกไว้แล้ว)
2. **ชุดวัดผลใช้เฉพาะวันที่ผ่านทั้งสองหุ้น** (§6 ข้อ 1)
3. **F0-linear และ drift fit บนทุกแถวเทรน** ไม่ใช้ inner-split เพราะไม่มี early stopping (เหมือน M1 ที่ใช้ train ทั้ง fold)
4. **`mean_train` เฉลี่ยทุกแถวเทรนของสองหุ้นรวมกัน** (เหมือน M1)
5. **origin 2025-08-25** ซึ่งอยู่ระหว่าง dev กับ reuse และ v5.3 ไม่ได้ใช้ (target อยู่ใน sealed) รวมเข้าเป็นแถวเทรน
6. **ไฟล์ใหม่ชนะไฟล์เก่า** ถ้าวันที่ซ้ำกัน ส่วนประวัติก่อนช่วงวัดผลอ่านจาก development + sealed

## 10. Smoke test และสิ่งที่เห็นก่อนล็อก

- `m3.py --smoke` รันบน origin 2026-06-15 → 2026-09-03 ของ reuse (56 วัน) ตรวจแล้วว่ารันจบ ได้ 112 แถว ทุกค่า finite และตารางครบ 33 แถว · reuse เป็นแถวเทรนของโมเดลสุดท้าย ผลจึงไม่มีความหมายและไม่บันทึก (E10-c) · หน้าจอแสดงบรรทัดคำตัดสิน E12 ของ smoke ออกมาหนึ่งบรรทัด ไม่ได้ใช้ตัดสินอะไร และไม่มีตัวเลขอื่นของโมเดลบน reuse ถูกเปิดดู
- ข้อมูลราคาตั้งแต่ 2026-09-05 ยังไม่ได้ดาวน์โหลดหรือเปิด · เหตุการณ์ที่เห็นราคา KBANK 16 ต.ค. โดยไม่ตั้งใจ (EXPERIMENT_LOG) เกิดก่อน M1 และไม่มีค่าใดถูกเลือกจากมัน

## 11. Amendment

(ว่าง · ถ้าเจอบั๊กในโค้ดให้คะแนนก่อน M3 ให้เพิ่มที่นี่: บั๊กคืออะไร แก้อย่างไร commit ไหน · ห้ามแตะน้ำหนัก λ ρ variant seed)
