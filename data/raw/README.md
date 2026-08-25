# Raw Data

เก็บข้อมูลดิบที่ได้จากแหล่งข้อมูลภายนอก เช่น ราคาหุ้นและ volume ของ KBANK, ADVANC หรือดัชนีตลาดที่ใช้เป็น feature

## กติกา

- เก็บข้อมูลตามต้นฉบับ ห้ามแก้ไขทับไฟล์เดิม
- ควรตั้งชื่อไฟล์ให้ระบุ symbol, interval และช่วงเวลา เช่น `KBANK_15min_2025-01-01_2025-03-31.csv`
- บันทึก source และเวลาที่ดาวน์โหลดไว้ใน metadata หรือเอกสารของการทดลอง
- หากต้อง clean หรือแปลงข้อมูล ให้สร้างไฟล์ใหม่ใน `data/processed/`

โดยทั่วไปข้อมูลดิบไม่ควรถูก commit เข้า Git หากไฟล์มีขนาดใหญ่ ให้ใช้วิธีเก็บไฟล์ที่ทีมตกลงร่วมกัน

## Yahoo daily ingestion

Phase 3 ใช้ configuration จาก `configs/default.yaml` และ `configs/symbols.yaml` แล้วรันจาก
repository root ด้วย Python 3.11:

```bash
python -m src.data_ingestion.fetch_yahoo_daily
```

ค่าเริ่มต้นเขียนข้อมูลลงโครงสร้างต่อไปนี้ โดยทุก run ใช้ UTC timestamp เป็น `run_id` และ
ปฏิเสธการเขียนทับ run เดิม:

```text
data/raw/yahoo_chart/1d/
├── KBANK/{run_id}/
│   ├── response.json
│   └── manifest.json
├── ADVANC/{run_id}/
│   ├── response.json
│   └── manifest.json
└── _runs/{run_id}/
    ├── manifest.json
    └── retrieval_log.jsonl
```

`response.json` เป็น response bytes จาก provider โดยไม่แปลงค่า ส่วน manifest บันทึก URL และ
request parameters, requested/actual coverage, row count, adjustment policy, retrieval time,
ขนาดไฟล์, SHA-256 checksum และสถานะ `ok`/`partial`/`error` ไฟล์ทั้งหมดอยู่ใต้กฎ `.gitignore`
และใช้ภายใน private coursework repository เท่านั้น

## Raw validation

Phase 4 รับ run manifest จาก Phase 3 แล้วสร้าง validation evidence โดยไม่แก้ raw response:

```bash
python -m src.data_ingestion.validate_yahoo_daily \
  --run-manifest data/raw/yahoo_chart/1d/_runs/{run_id}/manifest.json
```

Output อยู่ที่ `data/raw/validation/{validation_id}/` และประกอบด้วย
`validation_report.json`, `summary_statistics.json`, `coverage_matrix.json`,
`anomaly_ledger.jsonl` และ `quarantine.jsonl` ทุก validation run เป็น immutable เช่นเดียวกับ
raw ingestion และแถวใน quarantine ห้ามเข้าสู่ normalization
