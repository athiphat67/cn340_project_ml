# Contributing

เอกสารนี้อธิบายวิธีทำงานร่วมกันในโปรเจกต์ ตั้งแต่การเตรียมเครื่อง การสร้าง branch การทดลองโมเดล ไปจนถึงการ review และ merge Pull Request ทุกคนควรอ่านเอกสารนี้ก่อนเริ่มแก้ repository

README อธิบายว่าโปรเจกต์ทำอะไร ส่วนเอกสารนี้อธิบายว่าทีมควรเปลี่ยนแปลงโปรเจกต์อย่างไร

## 1. เตรียมเครื่อง

โปรเจกต์ใช้ Python 3.11 และควรทำงานภายใน virtual environment เสมอ ทำตามขั้นตอนใน [Quick Start](README.md#quick-start) เพื่อติดตั้ง shared dependencies หรือ dependencies ของ task ที่รับผิดชอบ

ก่อนเริ่มงาน ให้ตรวจสอบว่า:

- ใช้ Python 3.11
- เปิดใช้งาน `.venv` แล้ว
- ติดตั้ง dependencies จากไฟล์ requirements ของ repository
- คำสั่งตรวจสอบ environment ใน Quick Start ทำงานสำเร็จ

ห้ามอาศัย package ที่ติดตั้งเฉพาะในเครื่องของตนเอง หากโค้ดต้องใช้ dependency ใหม่ ต้องบันทึก dependency นั้นลงในไฟล์ requirements ที่เหมาะสม

## 2. ขอบเขตของการเปลี่ยนแปลง

โค้ดเฉพาะ task อยู่ในโฟลเดอร์ต่อไปนี้:

- `src/task1/` — archived coursework; not part of the active prediction runtime
- `src/task2/` — Up/Down Classification
- `src/task3/` — Price Regression

ไฟล์หรือแนวคิดต่อไปนี้เป็นส่วนกลางและอาจกระทบทุก task:

- `requirements.txt` และ Python version
- `.gitignore`
- ไฟล์ใน `configs/`
- data schema และ preprocessing ที่ใช้ร่วมกัน
- shared features หรือ shared source code
- target definition
- train/validation/test protocol
- metric และ evaluation protocol

แจ้งทีมก่อนเปลี่ยนส่วนกลาง โดยเฉพาะ target, schema, split, metric หรือ dependency การเปลี่ยนแปลงเหล่านี้ต้องอธิบายผลกระทบใน Pull Request

หนึ่ง branch และหนึ่ง Pull Request ควรแก้ปัญหาหลักเพียงเรื่องเดียว หลีกเลี่ยงการรวม refactor, formatting และ experiment ที่ไม่เกี่ยวข้องไว้ใน PR เดียวกัน

## 3. Git workflow

ห้ามพัฒนาโดยตรงบน `main` ให้เริ่มงานจาก `main` ล่าสุดและสร้าง branch ใหม่:

```bash
git switch main
git pull --ff-only origin main
git switch -c feature/task2-logistic-baseline
```

ระหว่างทำงาน ให้ commit เป็นช่วงเล็ก ๆ ที่อธิบายได้ ก่อนเปิด Pull Request ให้อัปเดต branch ด้วย `main` ล่าสุด:

```bash
git fetch origin
git merge origin/main
```

หากเกิด conflict ให้แก้และทดสอบงานทั้งหมดอีกครั้ง จากนั้น push branch:

```bash
git push -u origin feature/task2-logistic-baseline
```

กติกาหลัก:

- ห้าม push โดยตรงเข้า `main`
- ห้าม force-push โดยไม่แจ้งผู้ที่กำลังทำงานบน branch เดียวกัน
- ห้ามแก้หรือลบงานของผู้อื่นเพื่อทำให้ branch ของตนเองผ่าน
- หากพบการเปลี่ยนแปลงที่ไม่เกี่ยวข้องใน working tree ให้แยกออกจาก commit ของตนเอง
- อย่าเก็บ branch เปิดไว้นานเกินจำเป็น เพราะจะเพิ่มโอกาสเกิด merge conflict

## 4. การตั้งชื่อ branch

ใช้รูปแบบ:

```text
{type}/{scope}-{short-description}
```

ประเภท branch ที่ใช้:

| Type | ใช้เมื่อ |
|---|---|
| `feature` | เพิ่มความสามารถที่ตั้งใจนำไปใช้งาน |
| `experiment` | ทดลอง model, feature หรือ parameter |
| `fix` | แก้ bug หรือผลลัพธ์ที่ไม่ถูกต้อง |
| `test` | เพิ่มหรือแก้ automated test |
| `docs` | แก้เอกสารเท่านั้น |
| `chore` | ดูแล dependency, tooling หรือโครงสร้าง repository |

ตัวอย่าง:

```text
feature/task2-logistic-baseline
experiment/task3-random-forest
fix/task2-target-shift
test/task2-leakage-check
docs/setup-guide
chore/update-dependencies
```

ใช้ตัวพิมพ์เล็กและคั่นคำด้วย `-` หลีกเลี่ยงชื่อกว้าง ๆ เช่น `test`, `new-code` หรือชื่อบุคคลเพียงอย่างเดียว

## 5. การเขียน commit

ใช้รูปแบบ Conventional Commits แบบย่อ:

```text
type(scope): short description
```

ตัวอย่าง:

```text
feat(task2): add logistic regression baseline
experiment(task3): compare random forest parameters
fix(task2): shift target to the next trading day
test(task2): cover empty validation window
docs: clarify Python setup
chore: update shared dependencies
```

แนวทางเขียน commit:

- หนึ่ง commit ควรแทนหนึ่ง logical change
- ใช้ข้อความสั้นและระบุสิ่งที่เปลี่ยนจริง
- แนะนำให้ใช้ภาษาอังกฤษในหัวข้อ commit เพื่อให้ค้นหาได้สม่ำเสมอ
- หลีกเลี่ยงข้อความ เช่น `update`, `fix code`, `work` หรือ `final`
- ไม่รวม formatting หรือไฟล์ที่ไม่เกี่ยวข้องกับงาน
- ตรวจสอบ `git diff` และ `git status` ก่อน commit

## 6. แนวทางการเขียนโค้ด

- หลีกเลี่ยงการ hard-code symbol, path และค่าของการทดลอง
- แยกขั้นตอน load, feature, target, train, evaluate และ predict ออกจากกัน
- โค้ดที่ใช้จริงต้องเรียกจาก script หรือ Python module ได้ ไม่ควรอยู่ใน notebook อย่างเดียว
- ตั้งชื่อ function, class และตัวแปรให้บอกหน้าที่
- function ที่มี logic สำคัญควรมี docstring
- กำหนด random seed ให้ขั้นตอนที่มี randomness
- หลีกเลี่ยงการคัดลอก shared logic ไปหลาย task หากควรใช้ implementation เดียวกัน
- อย่าจับ exception แล้วละทิ้งโดยไม่รายงานสาเหตุ
- ข้อความ error ควรช่วยให้ผู้ใช้รู้ว่า input หรือขั้นตอนใดผิด
- ลบ debug code และ output ชั่วคราวก่อนเปิด Pull Request

หากมีการเพิ่ม formatter, linter หรือ type checker ในอนาคต ให้บันทึกคำสั่งมาตรฐานไว้ในเอกสารนี้และใช้ configuration เดียวกันทั้งทีม

## 7. กติกา Machine Learning

ความถูกต้องของการทดลองสำคัญกว่าคะแนนที่สูงแต่ตรวจสอบไม่ได้ ทุกการเปลี่ยนแปลงต้องรักษากติกาต่อไปนี้:

- แบ่ง train, validation และ test ตามลำดับเวลา
- ห้ามใช้ random split กับข้อมูล time series
- fit scaler, encoder, imputer และ preprocessing ด้วย train set เท่านั้น
- rolling หรือ expanding feature ต้องใช้เฉพาะข้อมูลที่มีอยู่ ณ เวลาทำนาย
- target ต้องตรงกับเวลาอนาคตที่ต้องการทำนายและต้องไม่ปะปนอยู่ใน feature
- validation set ใช้เลือก feature, model และ hyperparameter
- test set ใช้รายงานผลครั้งสุดท้าย ห้ามใช้ปรับ model
- เปรียบเทียบ model กับ baseline ที่เหมาะสม
- ใช้ metric ตามที่ทีมกำหนดและอธิบายวิธีคำนวณให้ชัดเจน
- บันทึก task, symbol, feature, ช่วงข้อมูล, split, seed, model, parameter และ metric ของการทดลอง
- หากผลดีขึ้นอย่างผิดปกติ ให้ตรวจ data leakage ก่อนสรุปว่า model ดีขึ้น

การเปลี่ยน target definition, cutoff, split หรือ metric ถือเป็นการเปลี่ยน protocol ต้องได้รับความเห็นชอบจากทีมและอัปเดตเอกสารที่เกี่ยวข้อง

## 8. Secret, data และ model artifacts

- ห้าม commit `.env`, API key, token, password หรือ credential ทุกชนิด
- `.env.example` เก็บเฉพาะชื่อ environment variable และค่าตัวอย่างที่ไม่เป็นความลับ
- ห้ามใช้ `git add -f` เพื่อบังคับเพิ่มไฟล์ที่ `.gitignore` ป้องกันไว้โดยไม่ตกลงกับทีม
- ห้าม commit raw data, processed data, generated predictions หรือ trained model โดยไม่มีกติกาที่ทีมยอมรับร่วมกัน
- ผลการทดลองที่ merge ควรประกอบด้วย reusable code, configuration และสรุปผลขนาดเล็ก ไม่ใช่ model หรือ output ขนาดใหญ่
- ตรวจสอบ license และข้อจำกัดของแหล่งข้อมูลก่อนแบ่งปันไฟล์

หากเผลอ commit secret ให้หยุดใช้ secret นั้น แจ้งทีม และ revoke หรือ rotate ทันที การลบไฟล์จาก commit ล่าสุดไม่สามารถลบ secret ออกจาก Git history ที่ถูก push ไปแล้ว

## 9. การเพิ่ม dependency

ก่อนเพิ่ม package ใหม่ ให้ตรวจสอบว่า standard library หรือ dependency ที่มีอยู่แล้วทำงานนั้นได้หรือไม่ หากจำเป็นต้องเพิ่ม:

1. ระบุว่าเป็น shared dependency หรือใช้เฉพาะ task
2. เพิ่ม shared dependency ใน `requirements.txt`
3. เพิ่ม dependency เฉพาะ active task ใน `requirements_task2.txt` หรือ `requirements_task3.txt`; Task 1 requirements are archival only.
4. สร้าง virtual environment ใหม่และทดสอบติดตั้งจากไฟล์ requirements
5. อธิบายใน Pull Request ว่า package นี้ใช้ทำอะไร
6. ตรวจสอบว่าไม่ทำให้ task อื่นติดตั้งหรือ import ไม่ได้

หลีกเลี่ยงการเพิ่มหลาย library ที่ทำหน้าที่เดียวกันโดยไม่มีเหตุผล และไม่เพิ่ม ANN framework จนกว่าทีมจะตกลงเลือก framework ร่วมกัน

## 10. การทดลองและผลลัพธ์

การทดลองต้องมีข้อมูลเพียงพอให้เพื่อนทำซ้ำได้ อย่างน้อยให้บันทึก:

- จุดประสงค์หรือสมมติฐานของการทดลอง
- task และ symbol
- commit หรือ code version
- feature และ preprocessing
- train/validation/test period
- random seed
- model และ hyperparameters
- metric ของ baseline และ candidate model
- ข้อจำกัดหรือสิ่งที่ยังไม่ตรวจสอบ

ไม่ควรเลือก model จาก run ที่ดีที่สุดเพียงครั้งเดียวโดยไม่ตรวจสอบความเสถียร หาก experiment ยังไม่พร้อมใช้งาน ให้ระบุอย่างชัดเจนว่าเป็น exploratory work

## 11. ตรวจสอบก่อนเปิด Pull Request

ก่อน push และเปิด PR ให้ตรวจอย่างน้อย:

- [ ] Branch เริ่มจากหรืออัปเดตด้วย `main` ล่าสุดแล้ว
- [ ] งานใน PR มีขอบเขตหลักเพียงเรื่องเดียว
- [ ] Environment ติดตั้งจาก requirements ได้
- [ ] Code หรือ notebook ที่เปลี่ยนสามารถรันได้
- [ ] ไม่มี secret, dataset, model หรือไฟล์ชั่วคราวหลุดเข้ามา
- [ ] ตรวจสอบ time split และ data leakage แล้ว
- [ ] เพิ่มหรืออัปเดต test ตามความเหมาะสม
- [ ] อัปเดตเอกสารเมื่อ behavior หรือวิธีใช้งานเปลี่ยน
- [ ] `git diff --check` ผ่าน
- [ ] ตรวจสอบรายการไฟล์ด้วย `git status`

เมื่อ repository มี automated test suite แล้ว ต้องรัน test suite ทั้งหมดก่อนเปิด PR และเพิ่มคำสั่งที่ใช้ลงในคำอธิบาย PR

## 12. รูปแบบ Pull Request

ชื่อ PR ควรสรุปผลลัพธ์ของงานและใช้รูปแบบเดียวกับ commit เช่น:

```text
feat(task2): add logistic regression baseline
```

คำอธิบาย PR ควรใช้โครงสร้างต่อไปนี้:

```markdown
## Summary

เปลี่ยนอะไรและทำไม

## Scope

Task, symbol และส่วนอื่นที่ได้รับผลกระทบ

## How to test

คำสั่งและขั้นตอนที่ใช้ตรวจสอบ

## Results

Metric, baseline, split และช่วงข้อมูลที่ใช้

## Leakage check

Feature, preprocessing และ split ป้องกันการเห็นข้อมูลอนาคตอย่างไร

## Known limitations

ข้อจำกัด สิ่งที่ยังไม่ได้ทดสอบ หรือ follow-up work
```

PR ที่แก้เฉพาะเอกสารไม่จำเป็นต้องรายงาน model metric แต่ต้องระบุไฟล์ที่เปลี่ยนและวิธีตรวจสอบ

## 13. การ review

ทุก Pull Request ต้องมี reviewer อย่างน้อยหนึ่งคนอนุมัติก่อน merge ผู้เขียน PR ควรตอบคำถามหรือแก้ไข review comment ก่อนขออนุมัติรอบสุดท้าย

Reviewer ควรตรวจตามลำดับ:

1. ความถูกต้องและความเสี่ยงของ data leakage
2. ความสามารถในการทำซ้ำ
3. target, split, preprocessing และ metric
4. ผลกระทบต่อ task หรือ shared code อื่น
5. test และวิธีตรวจสอบ
6. ความอ่านง่ายและความซับซ้อนที่ไม่จำเป็น
7. performance หากเกี่ยวข้องกับการใช้งานจริง

Review comment ควรระบุให้ชัดว่าเป็นสิ่งที่ต้องแก้ก่อน merge คำถาม หรือคำแนะนำที่ไม่ blocking

## 14. การ merge

- ทุกการเปลี่ยนแปลงเข้า `main` ผ่าน Pull Request
- ต้องมี reviewer อนุมัติอย่างน้อยหนึ่งคน
- ใช้ **Squash and merge** เพื่อให้หนึ่ง PR เป็นหนึ่ง commit ที่อ่านเข้าใจได้บน `main`
- ตั้งชื่อ squash commit ให้สื่อความหมายก่อนยืนยัน merge
- ลบ branch หลัง merge เมื่อไม่มีงานอื่นใช้งานอยู่
- ห้าม merge PR ที่ test ไม่ผ่าน มี conflict หรือยังมี unresolved review comment

หลัง merge ผู้ที่ทำงานบน branch อื่นควรอัปเดตจาก `main` ก่อนทำงานต่อ

## 15. Definition of Done

งานถือว่าเสร็จเมื่อ:

- ทำ objective ที่ระบุไว้ครบ
- มีวิธีรันและตรวจสอบที่ชัดเจน
- ผลการทดลองมี metadata ที่จำเป็นและสามารถทำซ้ำได้
- ไม่ทำให้ task อื่นเสียโดยไม่มีการอธิบาย
- ไม่มี secret หรือ artifact ที่ไม่ควร commit
- มี test ตามระดับความเสี่ยงของการเปลี่ยนแปลง
- เอกสารสอดคล้องกับ behavior ล่าสุด
- ผ่าน review และ merge เข้า `main` แล้ว

หากงานยังขาดข้อใด ให้ระบุเป็น known limitation หรือ follow-up task อย่างชัดเจน ไม่ควรซ่อนข้อจำกัดเพื่อให้ PR ดูเสร็จสมบูรณ์
