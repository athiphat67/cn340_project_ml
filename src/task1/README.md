# Task 1 — Even/Odd Classification

งานนี้ใช้ทำนายว่าราคาหุ้นเป้าหมายเป็นเลขคู่หรือเลขคี่

## ขอบเขต

- รองรับ KBANK และ ADVANC
- เป็นปัญหา binary classification
- ต้องกำหนดวิธีแปลงราคาทศนิยมเป็นหน่วยที่ใช้ตัดสินคู่/คี่ให้ชัดเจนก่อน train

## โมเดลที่ทดลองได้

- Baseline เช่น Logistic Regression
- Tree-based model เช่น Random Forest หรือ Gradient Boosting
- ANN ตาม requirement ของโปรเจกต์

## การประเมินผล

รายงานอย่างน้อย Accuracy, F1-score และ confusion matrix โดยแบ่งข้อมูลตามลำดับเวลา

ห้ามสร้าง feature จากราคาหลังเวลาที่กำหนดให้ทำ prediction
