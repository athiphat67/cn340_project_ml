# Task 3 v7 — Experiment Log

กติกาเดียวกับ [v6](../versions6/EXPERIMENT_LOG.md): บันทึกทุกการรัน รวมรันที่ล้มเหลวหรือผลแย่ ห้ามลบแถว ถ้าผิดให้เพิ่มแถวใหม่อ้างอิงแถวเดิม
กรอก `date` `run_id` `hypothesis` `change` `config` `expected` ก่อนรัน · กรอก `seeds` `val_result` `baseline` `notes` `decision` หลังรัน

| date | run_id | hypothesis | change | config | expected | seeds | val_result | baseline | notes | decision |
|---|---|---|---|---|---|---|---|---|---|---|
| 2026-10-18 | v7-m0-20261018-a | M0 | — (รันแรก) | `configs/m0.yaml` | population ตรง v5.3 1,118 วัน · ราคาปิดทางการ = ราคาแท่ง ATC · ราคาร่วงวัน XD ≈ D (median ratio ใกล้ 1) · B0+XD ลด RMSE · autocorr lag 1: raw ติดลบ, V-A/V-C เป็นบวก · corr(atc_jump, y_adj) ติดลบ | — | ไม่มี (ไม่เทรน) | B0 RMSE: KBANK 2.0091, ADVANC 2.9610 บาท | population/ATC/ledger ตรงครบ · **ไม่ตรงที่คาด:** ราคาร่วงวัน XD median ratio 0.53 (CI 0.13–0.91) ไม่ใช่ ~1 → B0+XD KBANK −0.28%, ADVANC +0.56% · V-C autocorr ติดลบ (−0.18) ไม่ใช่บวก · ธง KBANK 2024-04-22 · atc_jump corr −0.10 ตรงที่คาด | `KEEP` — run ที่ยอมรับ |
| 2026-10-18 | v7-m0-20261018-b | M0 | รันซ้ำโค้ดและ config เดิม | `configs/m0.yaml` | ภาพและตารางตรง -a ทุก byte | — | ไม่มี | — | ภาพ 6 ไฟล์ · dataset · xd_price_check ตรง · summary ต่างที่ run_id อย่างเดียว (deterministic) | `KEEP` |
