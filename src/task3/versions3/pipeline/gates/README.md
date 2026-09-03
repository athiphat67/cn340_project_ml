# Leakage Gates and Negative Controls

package นี้ตรวจว่า sample construction รักษา point-in-time contract และทำซ้ำได้ก่อนที่ stage
ถัดไปจะเปิด metric ของโมเดล `stages/audit.py` เป็นผู้จัดลำดับการรันและเขียนรายงาน

## หน้าที่ของไฟล์

| ไฟล์ | หน้าที่ |
|---|---|
| `leakage.py` | implementation ของ T10-G0 ถึง T10-G6, PS-G3 และ helper สำหรับ append/perturb/delete future data |
| `controls.py` | negative controls NC1-NC4, deterministic perturbation และ as-of window |
| `report.py` | `GateCheck`, `GateResult`, status/verdict, incident record และ `gate_report.json` builder |
| `__init__.py` | package marker |

## Gate map

| Gate | ตรวจอะไร | วิธีตรวจปัจจุบัน |
|---|---|---|
| T10-G0 Contract | pin, manifest, sidecar, schema, population และ seal metadata | เทียบ parent artifact กับ config/registry ปัจจุบัน |
| T10-G1 Cutoff | ไม่มี feature หรือ bar หลัง `c_t` | ตรวจ sample metadata และ per-feature edge frame |
| T10-G2 Invariance | ข้อมูลที่มองไม่เห็นต้องไม่เปลี่ยนอดีต | rebuild หลัง append sealed, perturb post-cutoff และ delete post-cutoff |
| T10-G3 Fit scope | preprocessing/model fit เฉพาะ training partition | audit ตรวจ 24 transform scopes (`M6_SCOPE`); M7 ตรวจ baseline; M9 ตรวจ candidate model/transform hash (`M9_SCOPE`) |
| T10-G4 Time split | fold/purge/embargo และ prediction population ถูกต้อง | audit ตรวจ registry; M7/M9 ตรวจ 510 unique OOF keys และจำนวนต่อ block |
| T10-G5 Target/fallback | `y`, `P`, `L` และ fallback identity ถูกต้อง | audit ตรวจ sample; M7/M9 ตรวจ fallback ของ prediction ทุกแถว |
| T10-G6 Reproducibility | input/config/code เดิมให้ bytes เดิม | rebuild ผ่าน writer แล้วเทียบ SHA-256 |
| PS-G3 | feature-label identity/correlation ผิดปกติ | soft stop ไม่ใช่ blocking pass/fail ปกติ |

## Negative controls

| Control | แนวคิด | สถานะปัจจุบัน |
|---|---|---|
| NC1 | ใส่ forbidden canary แล้ว schema/ban gate ต้องจับได้ | ใช้งานใน `audit` |
| NC2 | perturb future หลัง as-of แล้วอดีตก่อน as-of ต้องไม่เปลี่ยน | ใช้งานใน `audit` |
| NC3 | shifted-target control สำหรับ champion | gate ตรวจผล placebo 20 shifts ได้; รอ provisional champion ก่อนสร้าง run จริง |
| NC4 | domain controls สำหรับ F2/F3 | รอ blocked families เปิดใช้งาน |

## Audit flow

```text
parent build artifacts
  +-- direct checks ----------------------> G0/G1/G3/G4/G5/PS-G3/NC1
  |
bounded source input
  +-- exact replay -----------------------> G6
  +-- three invisible-data variants ------> G2
  +-- future perturbation after as-of ----> NC2
  |
all GateResult
  +-- report.build_report()
  +-- write gate_report + manifest
  +-- report.assert_all_pass()
```

รายงานถูกเขียนก่อน raise เมื่อ blocking gate fail เพื่อเก็บหลักฐานของ failure แต่
`metrics_opened` ต้องเป็น `false` ตลอด stage นี้

ฟังก์ชัน `gate_m7_fit_scope()`, `gate_m7_time_split()` และ
`gate_m7_target_and_fallback()` เป็น callable ของ scoring runner และรายงาน coverage
`M7_SCOPE`; ชุด `gate_m9_*()` ตรวจ candidate/model/transform ที่ coverage `M9_SCOPE` ส่วน stage
`audit` ยังทำงานกับ parent build โดยไม่เปิด OOF/metric ตามเดิม

## Status semantics

- `PASS` หมายถึง gate ที่ applicable ผ่านครบ
- `FAIL` หมายถึง blocking evidence ไม่ผ่านและ run เป็น invalid
- `NOT_APPLICABLE` ใช้เมื่อ prerequisite stage ยังมาไม่ถึง ไม่ได้แปลว่าผ่าน
- `SOFT_STOP` ต้องหยุดสืบสวนก่อนเดินหน้าต่อ แม้ไม่ถูกรวมเป็น blocking gate แบบเดียวกับ `FAIL`

รายละเอียดการ dispatch และ artifact อยู่ที่ [`../README.md`](../README.md)
