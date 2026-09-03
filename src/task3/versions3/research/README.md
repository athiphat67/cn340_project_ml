# Task 3 v3 Research Notes

โฟลเดอร์นี้เก็บหลักฐานวิจัยและคลังแนวคิดที่ใช้ประกอบการเขียน protocol เอกสารเหล่านี้ช่วยตอบว่า
เหตุผลหรือทางเลือกมาจากไหน แต่ไม่ใช่กฎที่ pipeline ต้องทำตามโดยตรง

## หน้าที่ของไฟล์

| ไฟล์ | เนื้อหา | ใช้เมื่อ |
|---|---|---|
| `section2_economic_mechanism_research.md` | กลไกเศรษฐศาสตร์และ microstructure ที่สนับสนุนโจทย์ | ตรวจ rationale ของ prediction setup |
| `section9_12_methodology_research.md` | งานวิจัยด้าน inference, leakage, model comparison และ reproducibility | ตรวจที่มาของ protocol หัวข้อ 9-12 |
| `alternative_feature_extraction_quant_kbank_advanc.md` | feature candidates และวิธีสกัดทางเลือก | สำรวจ feature ใหม่หรืออธิบายเหตุผลที่ยังไม่เลือก |

## Relationship กับ protocol

```text
primary research / alternative ideas
                 |
                 v
          research notes
                 |
       review + team decision
                 |
                 v
       docs/02, 03, 03a, 03b
                 |
                 v
              pipeline
```

ข้อความใน research note ไม่เปลี่ยน feature, split, metric หรือ model ladder โดยอัตโนมัติ
ข้อเสนอจะมีผลต่อ implementation ก็ต่อเมื่อผ่าน review แล้วถูกบันทึกใน normative document และ
registry/config ที่เกี่ยวข้อง

เริ่มจาก [`../docs/00_INDEX.md`](../docs/00_INDEX.md) เพื่อดู source of truth ปัจจุบัน
