# Task 1 — Even/Odd Classification

งานนี้ใช้ทำนายว่าราคาหุ้นเป้าหมายเป็นเลขคู่หรือเลขคี่

## ขอบเขต

- รองรับ KBANK และ ADVANC
- เป็นปัญหา binary classification
- ทำนาย official raw closing price ของวันเดียวกับ prediction
- สร้าง prediction เวลา `15:45` และต้องเสร็จก่อน `16:00` ตาม `Asia/Bangkok`

## นิยาม target

แปลง raw closing price เป็นจำนวนช่องราคาตาม tick size ทางการของ SET แล้วจำแนกคู่/คี่:

```text
tick_index = raw_close / official_SET_tick_size(raw_close)
tick_index mod 2 = 0 → Even
tick_index mod 2 = 1 → Odd
```

ต้องคำนวณแบบ decimal โดยไม่สูญเสีย precision และ `tick_index` ต้องเป็นจำนวนเต็ม ห้ามปัดราคาเพื่อบังคับสร้าง label

## โมเดลที่ทดลองได้

- Baseline เช่น Logistic Regression
- Tree-based model เช่น Random Forest หรือ Gradient Boosting
- ANN ตาม requirement ของโปรเจกต์

## การประเมินผล

รายงานอย่างน้อย Accuracy, F1-score และ confusion matrix โดยแบ่งข้อมูลตามลำดับเวลา

ก่อน train ต้องรายงานจำนวน `Even`/`Odd`; หากเหลือเพียงคลาสเดียวให้หยุดและตรวจนิยาม tick หรือข้อมูลก่อน ห้ามสรุปว่าโมเดลใช้งานได้จาก accuracy ของคลาสเดียว

ห้ามใช้ official close ของวันเป้าหมายหรือข้อมูลหลัง `prediction_at` เป็น feature และใช้ได้เฉพาะ bar ที่ปิดสมบูรณ์แล้ว
