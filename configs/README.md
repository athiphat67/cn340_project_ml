# Configs

โฟลเดอร์นี้เก็บค่าตั้งต้นที่ใช้ร่วมกันใน pipeline เช่น หุ้น ช่วงเวลา ขนาดแท่งราคา feature และช่วงประเมินผล

## ไฟล์

- `default.yaml` — ค่าตั้งต้นของ pipeline
- `symbols.yaml` — รายชื่อหุ้นและข้อมูลเฉพาะของแต่ละหุ้น

## แนวทางการใช้

- เก็บค่าที่เปลี่ยนตามการทดลองไว้ใน config ไม่ hard-code ใน source code
- ระบุ configuration ที่ใช้ในผลการทดลองทุกครั้ง
- หากเปลี่ยน target, cutoff time หรือ data interval ต้องแจ้งทีม เพราะกระทบทุก task
- ห้ามใส่ API key หรือ secret ในไฟล์ YAML ให้เก็บไว้ใน `.env`

## ค่าที่ควรกำหนดร่วมกัน

```yaml
data:
  interval: "15min"
  cutoff_time: "16:00"
  timezone: "Asia/Bangkok"
```

รายละเอียดของ target และ feature ต้องสอดคล้องกับ data schema ที่ทีมประกาศใช้ร่วมกัน
