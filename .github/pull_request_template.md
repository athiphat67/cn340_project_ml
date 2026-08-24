## Summary

<!-- อธิบายสั้น ๆ ว่า PR นี้เปลี่ยนอะไรและทำไม -->

## Scope

<!-- ระบุ task, symbol และ shared components ที่ได้รับผลกระทบ หากไม่เกี่ยวข้องให้ใส่ N/A -->

- Task:
- Symbol:
- Shared components:

## How to test

<!-- ใส่คำสั่งและขั้นตอนที่ reviewer ใช้ตรวจสอบได้จริง -->

```bash
# Add test commands here
```

## Results

<!--
สำหรับ ML experiment ให้ระบุ baseline, metric, split, ช่วงข้อมูล และ seed
สำหรับ PR ที่ไม่เปลี่ยนผลโมเดล ให้ระบุ N/A พร้อมเหตุผล
-->

| Item | Value |
|---|---|
| Baseline | |
| Candidate | |
| Metric | |
| Data split/period | |
| Random seed | |

## Leakage check

<!-- เลือก N/A ได้สำหรับ PR ที่ไม่เกี่ยวข้องกับข้อมูลหรือการทดลอง พร้อมอธิบายเหตุผลด้านล่าง -->

- [ ] แบ่ง train, validation และ test ตามลำดับเวลา
- [ ] fit preprocessing ด้วย train set เท่านั้น
- [ ] feature ใช้เฉพาะข้อมูลที่มีอยู่ ณ เวลาทำนาย
- [ ] ไม่ใช้ test set เลือก feature, model หรือ hyperparameter
- [ ] N/A — PR นี้ไม่เปลี่ยนข้อมูล feature target หรือ evaluation

คำอธิบายเพิ่มเติม:

## Known limitations

<!-- ระบุข้อจำกัด สิ่งที่ยังไม่ได้ทดสอบ หรือ follow-up work; หากไม่มีให้ใส่ None -->

## Related work

<!-- ใส่ issue หรือ PR ที่เกี่ยวข้อง เช่น Closes #123; หากไม่มีให้ใส่ None -->

## Checklist

- [ ] PR นี้มีขอบเขตหลักเพียงเรื่องเดียว
- [ ] Branch อัปเดตด้วย `main` ล่าสุดแล้ว
- [ ] ติดตั้ง dependencies จากไฟล์ requirements ได้
- [ ] รันคำสั่งตรวจสอบที่ระบุไว้แล้ว
- [ ] เพิ่มหรืออัปเดต test ตามระดับความเสี่ยงของการเปลี่ยนแปลง
- [ ] อัปเดตเอกสารเมื่อ behavior หรือวิธีใช้งานเปลี่ยน
- [ ] ตรวจสอบ `git diff --check` และ `git status` แล้ว
- [ ] ไม่มี secret, dataset, trained model หรือไฟล์ชั่วคราวหลุดเข้ามา
- [ ] อ่านและปฏิบัติตาม `CONTRIBUTING.md` แล้ว
