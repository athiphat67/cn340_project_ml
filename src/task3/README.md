# Task 3 — Price Regression

งานนี้ใช้ทำนายราคาหุ้นเป้าหมายในเวลาที่ทีมกำหนด

## ขอบเขต

- รองรับ KBANK และ ADVANC
- เป็นปัญหา regression
- target time และหน่วยราคาต้องระบุไว้ใน config และรายงานผล

## โมเดลที่ทดลองได้

- Baseline เช่น Linear Regression
- Tree-based model เช่น Random Forest หรือ Gradient Boosting
- ANN สำหรับ regression

## การประเมินผล

ใช้ MAE เป็น metric หลัก และรายงาน RMSE, MAPE หรือ R² เป็น metric ประกอบตามความเหมาะสม

ควรแสดงกราฟราคาจริงเทียบกับราคาที่โมเดลทำนาย และบันทึก prediction พร้อม model version ใน `data/predictions/`
