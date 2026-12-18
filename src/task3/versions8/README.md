# Task 3 v8 — ทายราคาปิดพรุ่งนี้ด้วยข้อมูลถึงตอนราคาปิดวันนี้ + CNN ที่ทายความผันผวน

- **Status:** M0 (ออกแบบ) **DONE** 2026-10-20 · decision K01–K23 `LOCKED` ทั้งหมด ([DECISIONS](docs/DECISIONS.md)) · M1 (ข้อมูลและ feature store + test กันรั่ว) **DONE** 2026-10-20 (Opus review ไม่พบการรั่ว) ([รายงาน M1](docs/reports/02_M1_DATA_REPORT.md)) · M2 (walk-forward engine + R0) **DONE** 2026-10-20 ([รายงาน M2](docs/reports/03_M2_BASELINES.md)) · ถัดไป: อัปเดตอาจารย์ 2026-10-26 แล้ว M3 (v8.3)
- **Symbols:** KBANK, ADVANC
- **วันสำคัญ:** อัปเดตอาจารย์ 2026-10-26 · ล็อกโมเดล ≤ 2026-11-16 · ชุดทดสอบเปิดหลังตลาดปิด 2026-11-20
- **กฎสำหรับ agent:** [AGENTS.md](AGENTS.md)

## v8 คืออะไร (ย่อ)

- **โจทย์:** ทายราคาปิดทางการของวันซื้อขายถัดไป โดยใช้ข้อมูลได้ถึงตอนราคาปิดวันนี้ออก (cutoff A) · รายงานแยกอีกแบบที่ใช้ futures หลังหุ้นปิดได้ถึง 17:00 (cutoff B)
- **ตัวเทียบ:** ทายว่าไม่เปลี่ยน (ปรับปันผลแล้ว) · metric หลัก RMSE เป็นบาทรายหุ้น
- **การแบ่งข้อมูล:** expanding walk-forward + purge 5 วัน · เลือก config ในปี 2019–2022 · ตัดสินสมมติฐานในปี 2023–2025 ครั้งเดียว · ทดสอบจริงครั้งเดียวที่ 2026-09-07 → 11-20
- **CNN:** spectrogram → CNN ทาย**ความผันผวน**พรุ่งนี้ (เริ่มจาก HAR) แล้วส่งต่อให้ชั้นที่ทายราคา · มีตัวควบคุมเป็น return 5 นาทีดิบ
- **รอบ:** futures หลังปิด (v8.3) → ฝั่ง bid/offer (v8.0) → CNN 2 ชั้น (v8.2a) → เทรนรวมหลายหุ้น (v8.2c) → ภาพแบบอื่น (v8.2b) → กลับตัวมีเงื่อนไข (v8.1)

## เอกสาร

| ไฟล์ | เนื้อหา |
|---|---|
| [docs/01_RESEARCH_PLAN.md](docs/01_RESEARCH_PLAN.md) | คำถามวิจัย สิ่งที่รู้แล้ว หลักฐานจากงานวิจัย ขอบเขต ความเสี่ยง |
| [docs/02_HYPOTHESES.md](docs/02_HYPOTHESES.md) | สมมติฐานทุกข้อ + ทิศที่คาด + เกณฑ์ผ่าน · ครอบครัว Holm |
| [docs/03_PROTOCOL.md](docs/03_PROTOCOL.md) | label, ตัวเทียบ, walk-forward, metric, สถิติ, เกณฑ์เก็บ, ชุดทดสอบ |
| [docs/04_DATA_SPEC.md](docs/04_DATA_SPEC.md) | แหล่งข้อมูล เวลาที่รู้ค่า feature N0 และ input ของ CNN |
| [docs/05_LEAKAGE.md](docs/05_LEAKAGE.md) | ทะเบียนจุดรั่ว 19 ข้อ + test T1–T6 |
| [docs/06_EXPERIMENTS.md](docs/06_EXPERIMENTS.md) | การ์ดการทดลองทุกรอบ (input → process → output, architecture, training, tuning) |
| [docs/07_MILESTONES.md](docs/07_MILESTONES.md) | M0–M6 วันที่ เงื่อนไขจบ โมเดล Claude ต่องาน |
| [docs/DECISIONS.md](docs/DECISIONS.md) | ทะเบียน decision K01–K23 + คำถามเปิด |
| [docs/EXPERIMENT_LOG.md](docs/EXPERIMENT_LOG.md) | ทุกสเปกที่รัน |
| [docs/reports/](docs/reports/) | รายงาน data phase และรายงานต่อ milestone |

## โค้ด

| ที่อยู่ | สถานะ |
|---|---|
| `pipeline/load.py` | ตัวโหลดทุกแหล่ง + ตัวกันวันที่ (K07) + sha256 |
| `pipeline/bars.py` · `labels.py` · `features.py` · `splits.py` | แท่ง Δ นาที · origin/label/ปันผล · N0 + feature ต่อ cutoff · segment + purge |
| `pipeline/store.py` | สร้าง feature store → `data/final_data/task3-v8-feature-store/` |
| `pipeline/data_phase.py` | data phase ของชุด TradingView (ก่อน M0) |
| `checks/` | `m1_data_gates.py`, `v80_bid_offer_check.py`, `nn_numbers_check.py` (สคริปต์ครั้งเดียว) |
| `configs/m1.yaml` | แหล่งข้อมูล, วันที่ตัด, Δ, หุ้น |
| `tests/test_task3_v8_*.py` | leakage T1 T3 T5 T6, หน่วยย่อยของ pipeline, data phase, tick |

## ความสัมพันธ์กับ version ก่อน

- README ร่างเดิม (ก่อน M0) อยู่ใน git history · เนื้อหาถูกแยกไปไว้ใน `docs/` แล้ว
- v7 ยังรอ M3 หลังตลาดปิด 2026-11-20 · v8 ห้ามแตะโค้ด v7 (`git diff v7-m2-prereg -- src/task3/versions7/pipeline src/task3/versions7/configs src/task3/versions7/registries` ต้องว่าง)
- ตัวเลข v8 เทียบตรง ๆ กับ v6/v7 ไม่ได้ (คนละการแบ่งข้อมูลและคนละ feature)
