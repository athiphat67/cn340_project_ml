# Feature Construction

โฟลเดอร์นี้เก็บ implementation ของ feature 5 families ตาม machine-readable registry ที่
[`../../../docs/feature_registry.yaml`](../../../docs/feature_registry.yaml) สูตรและนิยามที่
ผูกมัดยังอยู่ใน [`../../../docs/03a_feature_registry_task3_v3.md`](../../../docs/03a_feature_registry_task3_v3.md)

## หน้าที่ของไฟล์

| ไฟล์ | Family | สถานะ | หน้าที่ |
|---|---|---|---|
| `registry.py` | ทุก family | ใช้งานได้ | นิยาม `FeatureContext`/`FeatureValue`, map feature id ไป function, ตรวจ cap/ban/symbol scope, ประกอบ FS0-FS3 และตรวจ edge timestamp |
| `f0.py` | F0 | ใช้งานได้ | 5 core intraday features เช่น open-to-L, recent return, range และ realized volatility |
| `f0c.py` | F0C | ใช้งานได้ | 6 context/control features เช่น day-of-week, bar count, lag และ XD state |
| `f1.py` | F1 | ใช้งานได้ | 21 technical features จาก intraday และ trailing daily history |
| `f2.py` | F2 | blocked | 8 peer/banking-relative features สำหรับ KBANK; รอ input I6/I7 ของ BBL/KTB ที่ approve และ pin แล้ว |
| `f3.py` | F3 | blocked | 5 wavelet features; รอ PyWavelets ที่ approve และ version-pin แล้ว |
| `__init__.py` | - | ใช้งานได้ | export `FeatureContext` และ `FeatureValue` |

## Flow

```text
sample.build_sample()
  |
  +-- compose_feature_set(registry, symbol, feature_set)
  |     +-- ตรวจ family cap
  |     +-- ตรวจ KBANK-only scope ของ F2
  |     +-- ตรวจ ban list และ blocked family
  |
  +-- สร้าง FeatureContext
  |     +-- visible bars หลังตัด cutoff
  |     +-- daily history ก่อน trade_date
  |     +-- L_lag_bars และ corporate-action state
  |
  +-- build_feature_values()
        +-- registered_functions() เลือก function ตาม feature id
        +-- แต่ละ function คืน FeatureValue(value, edge_ts)
        +-- assert_feature_edges() บังคับ edge_ts <= c_t
```

## Contract สำคัญ

- ห้ามเรียก feature ด้วย DataFrame ที่มี column เกิน contract
- intraday feature เห็นเฉพาะ bar ที่ `bar_end <= c_t`
- daily feature เห็น history ก่อน `trade_date` ไม่รวม close ของวันเป้าหมาย
- feature ที่คำนวณไม่ได้คืน `nan_value()` พร้อม information edge; imputation เกิดภายหลังใน
  `build/transforms.py`
- blocked feature คืน error ผ่าน `blocked_feature()` ไม่คืนค่าจำลองที่อาจถูกนำไปฝึกโมเดล
- registry file เป็น index สำหรับ validation; ถ้าขัดกับ normative document ให้หยุดและแก้
  registry โดยไม่แก้สูตรเงียบ ๆ

## Feature-set composition

`registry.compose_feature_set()` เป็นจุดเดียวที่เปลี่ยนชื่อ feature set เป็นรายชื่อ feature จริง
ตามลำดับใน registry จากนั้น `build_sample()` ใช้ลำดับเดียวกันสำหรับ sample schema, raw audit
frame และ build report จึงไม่ควรประกอบ feature list เองใน stage หรือ model code
