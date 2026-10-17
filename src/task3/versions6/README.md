# Task 3 v6 — Spectrogram CNN

- Status: `M0` **DONE** (2026-10-17) — ภาพครบ 1,118 วัน/หุ้น, population ตรง v5.3 · M1 **DONE** (2026-10-17) — B0 + protocol ล็อก, v5.3 ทั้ง 13 โมเดลไม่ผ่านเกณฑ์ D7 เทียบ B0 · M2 **DONE** (2026-10-17) — วงจรครบ 36 โมเดล, hybrid ≈ B0 (KBANK −0.02%, ADVANC −0.53%), H1 และ H5 ไม่ผ่าน · M3 **DONE** (2026-10-17) — H1–H6 ครบ: H2, H3, H4 ไม่ผ่าน, H5 ไม่ผ่านทุกการเทียบ, H6 ผสม (ADVANC ผ่านแต่เท่ากับ drift) · [วิเคราะห์ผล](07_M3_ANALYSIS.md): ไม่มีตัวไหนดีกว่า B0 อย่างมีนัยสำคัญ ตัวที่ผ่าน D7 เป็นโชค · M4 **DONE** (2026-10-17) — ผล M3 ไม่คงอยู่ · บนหุ้นที่ไม่ได้เทรน hybrid แย่กว่า B0 · สัญญาณทายลำดับวันเล็กมาก (r ≈ 0.045) มาจาก F0 ไม่ใช่ภาพ · M5 — เปิดชุดทดสอบ (reuse) แล้ว ([10_M5_REPORT.md](10_M5_REPORT.md)): ไม่มีโมเดลไหนชนะ B0 · hybrid ชนะตัวเลขอย่างเดียวบน KBANK เท่านั้น · สัญญาณ F0 r ≈ 0.045 ผ่านแบบเฉียด · เหลือรายงาน/สไลด์
- Opened: `2026-10-17`
- Symbols: `KBANK`, `ADVANC` (เป้าหมาย) · peer 1m สำหรับเทรนร่วมตาม D5

## v6 คืออะไร

อาจารย์กำหนดวิธีมาให้: แปลงข้อมูลราคาระหว่างวันเป็น **spectrogram** แล้วใช้ **CNN** อ่านภาพนั้น
output ต้องเป็นราคาปิดของวันซื้อขายถัดไป v6 จึงไม่ได้ถามว่า "ควรใช้ CNN ไหม" แต่ถามว่า
**ภาพ spectrogram ช่วยทำนายราคาปิดของวันซื้อขายถัดไปได้ดีกว่า baseline หรือไม่ และองค์ประกอบใดของ input มีผล**

ผลลบ เช่น "spectrogram ไม่ช่วยเรื่องทิศทาง แต่ช่วยเรื่องความผันผวน" นับเป็นข้อค้นพบ ไม่ใช่ความล้มเหลว

## ลำดับอ่าน

```text
README.md              v6 คืออะไร ตอนนี้อยู่ตรงไหน (ไฟล์นี้)
   ↓
AGENTS.md              กติกาที่ห้ามละเมิด ทั้งคนและ agent
   ↓
01_RESEARCH_PLAN.md    โจทย์ สมมติฐาน H1–H5 ข้อมูล design space และ paper ที่ต้องอ่าน
   ↓
DESIGN_RATIONALE.md    ทำไมถึงเลือกแต่ละค่า/วิธี เป็นภาษาธรรมดา
   ↓
02_MILESTONES.md       M0–M5 พร้อมเกณฑ์จบ
   ↓
EXPERIMENT_LOG.md      ทุกการรัน: config, seed, ผล validation, ข้อสังเกต
   ↓
04_M0_REPORT.md        M0: ตรวจข้อมูลและสร้างภาพ
```

[03_PROTOCOL.md](03_PROTOCOL.md) (label, baseline, metric, fold ที่ล็อกแล้ว) เขียนใน M1
โค้ดอยู่ใน `pipeline/` (เริ่ม M0) และค่าที่เปลี่ยนได้อยู่ใน `configs/`

## Decision register

ทุกการตัดสินใจ design อยู่ที่นี่ที่เดียว รายละเอียดเหตุผลอยู่ใน [01_RESEARCH_PLAN.md](01_RESEARCH_PLAN.md)
ข้อเสนอเริ่มต้นมาจาก research ([ticket 01 สรุปท้ายวัน](../../../.scratch/task3-v6/issues/01-research-reading-day.md#สรุปท้ายวัน)) แล้วล็อกทีละข้อ 2026-10-17

| ID | เรื่อง | สถานะ | คำตอบ |
|---|---|---|---|
| D0 | วิธี (input → model) | `LOCKED` | spectrogram → CNN (อาจารย์กำหนด) |
| D1 | Output | `LOCKED` | ราคาปิดทางการ (raw) ของวันซื้อขายถัดไป `C_n(t)` หน่วยบาท — โจทย์บังคับ |
| D1a | CNN ทายค่าอะไร แล้วแปลงเป็นราคาอย่างไร | `LOCKED` | regression บน log return `log(C_n(t)/L_t)` loss MSE → `p = L_t·exp(ŷ)` · H6 = ส่วนท้าย HL-Gauss · สเปกใน [research plan §4](01_RESEARCH_PLAN.md#4-output-d1-d1a) |
| D2 | สัญญาณที่แปลงเป็นภาพ | `LOCKED` | log return ราคาปิดแท่ง 1m ภายใน session ของวัน t + แถวบนสุด = ผลรวม return ต่อ frame (มีเครื่องหมาย) · [research plan §6](01_RESEARCH_PLAN.md#6-input-design-space-d2d5) |
| D3 | ความยาวภาพ และการจัดการพักเที่ยง/ข้ามคืน | `LOCKED` | 240 นาทีซื้อขายสุดท้ายที่จบ 15:59 ของวัน t · ตารางนาทีตามนาฬิกา, นาทีไม่มีแท่ง = return 0 · ต่อเช้า-บ่าย ตัดพักเที่ยง · ขาด → เติมศูนย์ซ้าย · [research plan §6](01_RESEARCH_PLAN.md#6-input-design-space-d2d5) |
| D4 | วิธีแปลง (STFT / CWT) และพารามิเตอร์ | `LOCKED` | STFT Hann 32/8 นาทีไม่เติมขอบ · log power · ตัด DC → ภาพ 17×27 (16 ความถี่ + แถวทิศทาง) · standardize รายแถวความถี่ด้วยสถิติ inner-train · [research plan §6](01_RESEARCH_PLAN.md#6-input-design-space-d2d5) |
| D5 | หุ้นที่ใช้เทรน (เฉพาะเป้าหมาย / รวม peer) | `LOCKED` | โมเดลเดียวเทรนรวม KBANK + ADVANC (+ ตัวบอกหุ้นในสาขาตัวเลข) · วัดผลและตัดสินแยกรายหุ้น · รวม peer 18 ตัว = H4 · [research plan §6](01_RESEARCH_PLAN.md#6-input-design-space-d2d5) |
| D6 | Baseline ที่ต้องชนะ | `LOCKED` | ตัดสิน: B0 (H1), network ตัวเลขอย่างเดียว (H5) · รายงาน: ภาพอย่างเดียว, 13 โมเดลของ v5.3 M4 · ทุกโมเดลใช้ 1,118 คู่วันเดียวกับ v5.3 · [research plan §8](01_RESEARCH_PLAN.md#8-การวัดผล-d6d8) |
| D7 | Metric และเกณฑ์ตัดสิน | `LOCKED` | pooled price RMSE บาท รายหุ้น · เกณฑ์ 4 ข้อของ v5.3 บนค่าเฉลี่ย 3 seed + ทุก seed ต้องชนะ · [research plan §8](01_RESEARCH_PLAN.md#8-การวัดผล-d6d8) |
| D8 | Fold / validation scheme | `LOCKED` | 4 purged fold ของ v5.3 (validation = ชุดวัดผล) · early stopping ใช้ 20% ท้ายของ train แต่ละ fold · [research plan §8](01_RESEARCH_PLAN.md#8-การวัดผล-d6d8) |
| D9 | Architecture เริ่มต้น | `LOCKED` | CNN 2D 2 block (8, 16 ch) + สาขาตัวเลข 16 → concat → Dense 32 → dropout 0.5 → ส่วนท้าย · ~14.3k พารามิเตอร์ · AdamW, early stopping · ไม่จูน hyperparameter · [research plan §7](01_RESEARCH_PLAN.md#7-architecture-d9) |
| D11 | โมเดลอ้างอิงของ M2 (config ที่ M3 เปลี่ยนทีละตัว) | `LOCKED` | **hybrid**: CNN บน spectrogram + 7 features F0 ของ v5.3 รวมกันก่อนส่วนท้าย · รายงานคู่กับ "ภาพอย่างเดียว" และ "ตัวเลขอย่างเดียว" เสมอ · [research plan §3](01_RESEARCH_PLAN.md#3-สมมติฐานย่อย-ablation) |
| D10 | ชุดทดสอบสุดท้าย | `LOCKED` | ใช้ช่วง `2025-08-26`–`2026-09-04` ซ้ำ ต้องรายงานว่าเป็น **reuse** (v5.2 เปิดไปแล้ว) |

## ความสัมพันธ์กับ version ก่อน

- v6 เป็นงานใหม่ ไม่ import โค้ดจาก `versions5/` หรือ `versions5_3/` ถ้าจะใช้ซ้ำให้ copy มาแล้วตรวจใหม่ (ดู [AGENTS.md](AGENTS.md))
- ห้ามเทียบคะแนน v6 กับ v5.2/v5.3 ถ้า target ไม่ใช่ตัวเดียวกัน
- ข้อมูลใช้ snapshot เดิมที่ผ่าน validation แล้ว: `data/final_data/task3-v5-pit-snapshot/` และ
  `data/final_data/task3-v5-peer-snapshot-v52/`
