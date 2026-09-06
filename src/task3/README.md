# Task 3 — Price Regression

งานนี้ใช้ทำนาย official raw closing price ของหุ้นในวันเดียวกับ prediction

## ขอบเขต

- รองรับ KBANK และ ADVANC
- เป็นปัญหา regression
- target คือ raw/unadjusted closing price หน่วยบาท
- สร้าง prediction เวลา `15:45` และต้องเสร็จก่อน `16:00` ตาม `Asia/Bangkok`
- ใช้ได้เฉพาะ feature และ bar ที่พร้อมจริง ณ `prediction_at`

## โมเดลที่ทดลองได้

- Baseline เช่น Linear Regression
- Tree-based model เช่น Random Forest หรือ Gradient Boosting
- ANN สำหรับ regression

## การประเมินผล

ใช้ MAE เป็น metric หลัก และรายงาน RMSE, MAPE หรือ R² เป็น metric ประกอบตามความเหมาะสม

ควรแสดงกราฟราคาจริงเทียบกับราคาที่โมเดลทำนาย และบันทึก prediction พร้อม model version ใน `data/predictions/`
