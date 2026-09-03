# Sample Construction

package `build` เปลี่ยนข้อมูลที่โหลดและตรวจ pin แล้วให้เป็น sample แบบ point-in-time โดยไม่อ่าน
หรือเขียนไฟล์เอง `stages/build.py` เป็นผู้เตรียม input และเรียก `sample.build_sample()`

## หน้าที่ของไฟล์

| ไฟล์ | หน้าที่ | รับจาก/ส่งต่อไป |
|---|---|---|
| `cutoff.py` | สร้าง `DayCutoff`, หา `c_t`, ตัด bar หลัง cutoff และตรวจ grid/OHLC/session | รับ raw day bars และ schedule ส่ง visible bars ให้ origin/features |
| `origin.py` | หา forecast origin `tau*`, ราคา `L` และ `L_lag_bars` | รับ visible bars ส่ง `ForecastOrigin` ให้ sample/completeness |
| `completeness.py` | คำนวณ expected bars, circuit breaker, fallback layer และ spine diagnostics | รับ cutoff/origin/policy ส่ง `CompletenessVerdict` |
| `sample.py` | orchestrator เดียวของ construction: corporate action, history, feature, imputation, target และ report | ถูกเรียกโดย build stage และ audit replay |
| `target.py` | decimal-safe rounding, `y = P - L`, tick utilities และ label join | ถูกเรียกเป็นขั้นสุดท้ายของ sample construction |
| `transforms.py` | constant imputation, train-only standardization/PCA และ fit-scope guard | build ใช้ imputation; gates ตรวจ fit scope; stage develop ในอนาคตใช้ scaler/PCA |
| [`features/`](features/) | สูตร feature, registry validation และ feature-set composition | รับ `FeatureContext` ส่ง `FeatureValue` |

## Flow ภายใน `build_sample()`

```text
bars + labels + CA events + registries + policy
  |
  +-- compose_feature_set()
  +-- corporate_actions()
  +-- day_states()
  |     +-- day_cutoff()
  |     +-- available_bars()
  |     +-- forecast_origin()
  +-- daily_series()
  +-- eligible_days()
  |
  +-- for each trade_date
  |     +-- FeatureContext
  |     +-- build_feature_values()
  |     +-- completeness_verdict()
  |     +-- assert feature_edge_ts <= c_t
  |
  +-- impute_constants()
  +-- join_label()
  +-- SAMPLE_FRAME.validate()
  +-- _build_report()
  |
  +-- SampleBuild(sample, features, report)
```

`SampleBuild.sample` เป็น model-ready frame ส่วน `SampleBuild.features` เก็บ raw feature,
edge timestamp และ imputation mask เพื่อให้ audit ตรวจย้อนหลังได้

## Cutoff ถึง origin

1. `day_cutoff()` ใช้ `SessionSchedule` หา
   `c_t = min(15:59, scheduled_close - 10 minutes)` และตรวจ short session
2. `available_bars()` เรียก `drop_after_cutoff()` ก่อนรัน availability gates
3. `forecast_origin()` เลือก bar ล่าสุดที่อนุญาตเป็น `tau*` และ `L`
4. ถ้า origin ล้าหลังเกิน policy หรือ bars ไม่ครบ `completeness_verdict()` เลือก fallback
5. feature ทุกตัวต้องมี `edge_ts <= c_t`

ลำดับนี้ห้ามสลับ เพราะการตรวจ bar ก่อนตัด post-cutoff row อาจทำให้ข้อมูลอนาคตมีผลต่อ verdict

## Feature และ target boundary

- feature สร้างจาก visible intraday bars, daily history ก่อนวันปัจจุบัน และ corporate action ที่มี
  information edge ชัดเจน
- missing feature ถูกเติมด้วย constant ที่ประกาศใน `transforms.py`; mask ถูกเก็บแยก
- `P` และ `y` ยังไม่อยู่ใน row ระหว่าง feature construction
- `target.join_label()` เพิ่ม official close `P`, label source และ `y = P - L` หลัง feature เสร็จ
- `schemas.SAMPLE_FRAME` และ ban list ตรวจ frame ก่อนคืนออกจาก builder

## ผู้เรียก

```text
stages/build.py --------+
                        +--> build_sample()
stages/audit.py replay -+
```

การมี builder ตัวเดียวทำให้ T10-G2, T10-G6 และ NC2 ทดสอบ implementation เดียวกับที่สร้าง
artifact จริง

ดูสูตร feature ที่ [`features/README.md`](features/README.md) และ flow ทั้ง stage ที่
[`../README.md`](../README.md)
