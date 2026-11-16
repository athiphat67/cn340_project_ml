# Task 3 — Versioned Price Regression

Task 3 ทำนายราคาปิด raw ของ `KBANK` และ `ADVANC` โดยแยก protocol ตาม dataset version:

- [`versions1/README.md`](versions1/README.md) — daily `1d` experiment เดิม
- [`versions2/MODEL_DEVELOPMENT_GUIDE_30M.md`](versions2/MODEL_DEVELOPMENT_GUIDE_30M.md) —
  30-minute experiment `task3-30m-v2` (protocol · source of truth)
- [`versions2/PHASE_LOG_30M.md`](versions2/PHASE_LOG_30M.md) — ผลของแต่ละ phase ใน V2
  (RUN_ID และ checksum ของ artifact ที่ถูก `.gitignore`)
- [`versions3/README.md`](versions3/README.md) — point-in-time `task3-v3`, governed walk-forward,
  baseline และ candidate pipeline ปัจจุบัน
- [`versions5/20_M7_FINAL_REPORT.md`](versions5/20_M7_FINAL_REPORT.md) — ผล final evaluation ของ v5.2
  ที่ทำนายราคาปิดวันเดียวกัน
- [`versions5_3/02_MILESTONES.md`](versions5_3/02_MILESTONES.md) — สถานะ v5.3
  ที่ทำนายราคาปิดวันซื้อขายถัดไป; M4 ไม่มี ML finalist ผ่านเกณฑ์
- [`versions6/README.md`](versions6/README.md) — v6 spectrogram CNN ทายราคาปิดวันซื้อขายถัดไป (อาจารย์กำหนดวิธี);
  M-PRE เสร็จ: research 16 paper และล็อก decision D0–D11 ครบ · ถัดไป M0
- [`deployment/README.md`](deployment/README.md) — แพ็กทำนาย v5.2 Ridge, v5.3 B0 baseline และ v5.3 provisional Ridge
  สำหรับทีม deploy พร้อม input contract และวิธีรัน

## Results embargo (v4 in progress)

ระหว่างพัฒนา v4 ผล test ของ v1/v2/v3 ถูก embargo ไม่ให้ agent อ่าน — กันไม่ให้ design ของ v4
ถูก tune ตามผลที่วัดบน test set ไปแล้ว รายการไฟล์และขอบเขตอยู่ใน `AGENTS.md` หัวข้อ
"Task 3 v4 results embargo" artifact ของ v1-v3 ย้ายไป `~/task3_embargo/` นอก repo แล้ว

code, protocol docs, configs และ registries ยังอ่านได้ตามปกติ (เป็น method ไม่ใช่ผลลัพธ์)

## Version boundary

V2 ใช้ 30-minute bars ที่พร้อมใช้ก่อน cutoff `15:45` และใช้ official daily close เป็น target
แยกจาก V1 อย่างเด็ดขาด ห้ามนำ model, split, baseline, MASE scale หรือผลลัพธ์ข้าม version มาใช้

ที่เวลา `15:45` V2 มีข้อมูลของวันเดียวกันบางส่วนแล้ว โดยต้องตัดสิน availability ด้วย
`bar_end` ไม่ใช่เพียง `trade_date` แท่งที่ปิดหลัง cutoff ห้ามใช้เป็น feature

รายละเอียด scope, target, split, leakage gates, trial budget และ sealed test อยู่ใน guide ของ V2
ซึ่งเป็น source of truth ของ experiment นี้
