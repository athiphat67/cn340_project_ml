# Task 3 v6 — Experiment Log

ตารางเดียวที่บันทึกทุกการรัน รวมรันที่ล้มเหลวหรือผลแย่ ห้ามลบแถว ถ้าผิดให้เพิ่มแถวใหม่อ้างอิงแถวเดิม

## วิธีกรอก

1. ก่อนรัน: กรอก `date`, `run_id`, `hypothesis`, `change`, `config`, `expected`
2. หลังรัน: กรอก `seeds`, `val_result`, `baseline`, `notes`, `decision`

| คอลัมน์ | ความหมาย |
|---|---|
| `date` | วันที่รัน `YYYY-MM-DD` |
| `run_id` | ชื่อโฟลเดอร์ใต้ `artifacts/task3/v6/` |
| `hypothesis` | H1–H5 หรือ `M0`/`M1`/`M2` ถ้าไม่ใช่ ablation |
| `change` | ตัวแปรเดียวที่เปลี่ยนจาก config อ้างอิง |
| `config` | path ของ config ที่ใช้ |
| `expected` | ผลที่คาดไว้ก่อนรัน |
| `seeds` | seed ที่ใช้ เช่น `0,1,2` |
| `val_result` | metric บน validation (mean ± std ข้าม seed) แยก KBANK / ADVANC |
| `baseline` | metric ของ baseline บนแถวเดียวกัน |
| `notes` | error case, สิ่งที่แปลก, สงสัย leakage |
| `decision` | `KEEP` / `DROP` / `NEW_HYPOTHESIS` / `RERUN` |

## Log

| date | run_id | hypothesis | change | config | expected | seeds | val_result | baseline | notes | decision |
|---|---|---|---|---|---|---|---|---|---|---|
| 2026-10-17 | v6-m0-20261017-a | M0 | — (ε = 1e-12) | `configs/m0.yaml` | ภาพครบ, population ตรง v5.3 | — | ไม่มี (ไม่เทรน) | — | population/L_t ตรงครบ · frame ที่ราคาไม่ขยับ (~1%) ได้ log power −27.6 โดดจากช่วงปกติ | `RERUN` แก้ ε |
| 2026-10-17 | v6-m0-20261017-b | M0 | ε 1e-12 → 1e-7 | `configs/m0.yaml` | frame ที่ไม่ขยับอยู่ที่ปลายล่างของช่วงปกติ | — | ไม่มี | — | ε = 1st percentile ของ frame ที่ขยับ (fold 1 train, input เท่านั้น) | `KEEP` |
| 2026-10-17 | v6-m0-20261017-c | M0 | แก้ป้ายแกน y ของรูปตัวอย่างเท่านั้น | `configs/m0.yaml` | ภาพเหมือน -b ทุก byte | — | ไม่มี | — | ภาพและ summary ตรงกับ -b (deterministic) | `KEEP` — run ที่ยอมรับ |
| 2026-10-17 | v6-m1-20261017-a | M1 | — (ไม่เทรน) | `configs/m1.yaml` | B0 จาก L_t ของ v6 ตรงกับ `B0_NO_CHANGE` ของ v5.3 ทุกแถว (740/หุ้น) · ตัวเลข RMSE ของ 13 โมเดลตรง `metrics.json` ของ M4 · เกณฑ์ D7 ข้อ 4 (MAE) น่าจะเป็นด่านที่ตกมากสุดเหมือน v5.3 | — | ไม่มี (ไม่เทรน) · B0 RMSE: KBANK 1.7515, ADVANC 3.1674 | v5.3 ทั้ง 13 โมเดลไม่ผ่านเกณฑ์ D7 vs B0 · ดีสุด ADVANC Ridge +0.44% ตกข้อ 2 | B0 ตรง v5.3 ทุกแถว · RMSE ทั้ง 14 ตรง `metrics.json` (ต่าง 0) · KBANK ไม่มีโมเดลไหนชนะ B0 | `KEEP` — run ที่ยอมรับ |
| 2026-10-17 | v6-m2-20261017-a | M2 | — (hybrid ตาม D9/D11 + ภาพอย่างเดียว + ตัวเลขอย่างเดียว, 4 fold × 3 seed) | `configs/m2.yaml` | ไม่คาดว่าจะชนะ B0 (v5.3: neural แพ้ B0 หนักสุด) · เป้า M2 คือ pipeline ครบวงจรและ deterministic · inner-val MSE ของโมเดลอาจใกล้เคียง ŷ = 0 | 340,341,342 | RMSE (mean ± std): KBANK hybrid 1.7519 ± 0.0025 · ภาพ 1.7576 ± 0.0064 · ตัวเลข 1.7522 ± 0.0078 · ADVANC hybrid 3.1841 ± 0.0117 · ภาพ 3.1903 ± 0.0122 · ตัวเลข 3.1613 ± 0.0070 | B0: KBANK 1.7515 · ADVANC 3.1674 | H1 ไม่ผ่าน · H5 ไม่ผ่าน (ทั้งสองหุ้น) · network หยุดที่ epoch เฉลี่ย 2–12 · ŷ ขยับ ~10% ของ std y · สหสัมพันธ์ ŷ–y ≈ 0 · ไม่ใช่บั๊ก (เทสต์สัญญาณสังเคราะห์ผ่าน) · คาดไว้ถูก | `KEEP` — config อ้างอิงของ M3 |
| 2026-10-17 | v6-m3-h6-20261017-a | H6 | ส่วนท้ายและ loss: regression MSE → HL-Gauss (100 bin ±5%, σ = 0.75 bin, ŷ = E[bin]) · ที่เหลือเหมือน M2 | `configs/m3_h6.yaml` | ไม่น่าชนะ hybrid ของ M2 อย่างชัดเจน (M2 ทุกโมเดล ≈ B0 และ std ข้าม seed 0.1–0.5% ใหญ่กว่าส่วนต่างที่น่าจะได้) · อาจทำให้ ŷ นิ่งใกล้ 0 มากกว่าเดิม เพราะ cross-entropy ถูกลงโทษน้อยกว่า MSE เมื่อทายค่ากลาง | 340,341,342 | RMSE hybrid: KBANK 1.7522 ± 0.0024 · ADVANC 3.1642 ± 0.0027 (ภาพอย่างเดียว 1.7514 / 3.1670 · ตัวเลขอย่างเดียว 1.7576 / 3.1565) | B0: KBANK 1.7515 · ADVANC 3.1674 · hybrid M2: 1.7519 / 3.1841 | ADVANC hybrid ผ่าน D7 ครบทั้ง vs B0 และ vs M2 · KBANK ไม่ผ่านทั้งคู่ · ŷ std ~4% ของ y · ผลเท่า drift คงที่ (+0.11%) ไม่ใช่หลักฐานว่าภาพช่วย · H5 ไม่ผ่านซ้ำทั้งสองหุ้น (ADVANC ตัวเลขอย่างเดียวดีกว่า) · เดาผิดบางส่วน: คาดว่าไม่ชนะ M2 ชัดเจน แต่ ADVANC ชนะ (จากการลดความแปรปรวน) | `KEEP` — รายงานผสม, ไม่ใช้เป็น config อ้างอิงใหม่ |
