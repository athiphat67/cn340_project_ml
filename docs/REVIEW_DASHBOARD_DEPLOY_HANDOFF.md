# CN340 Review Dashboard — Deploy Handoff

วันที่บันทึก: 12 พฤศจิกายน 2026 · เวลาอ้างอิง Asia/Bangkok

## เป้าหมายของ Owner

ส่งต่อหน้า Dashboard ให้เพื่อนดู Overview, Stocks, Metrics และประวัติ Candidate ที่เลือกแล้ว โดยให้ผลบนหน้า deploy ตรงกับ Local database ผู้ใช้ทั่วไปดูข้อมูลอย่างเดียว ส่วน Fetch, Predict, Readiness และเครื่องมือ Workbench ใช้งานบนเครื่องเดิม

Owner ต้องการให้ Local database และ Supabase sync กัน เพื่อให้ข้อมูล Candidate, Actual และ Metrics ที่ deploy สอดคล้องกับ Local การเลือกวิธี sync, ความถี่ และทิศทางการเขียนต้องตรวจจากการใช้งานจริงก่อนสรุป; ขณะนี้ Local เป็นที่ทำงานและบันทึกผลหลัก ไม่ควรสมมติว่ามี two-way sync แล้ว

## สิ่งที่มีอยู่และหลักฐานล่าสุด

- Local Workbench มี Fetch → Predict → บันทึก attempt → เลือก Candidate และหน้า Metrics ผ่าน Local API. Candidate เลือกด้วยผู้ใช้; `candidate_at` อ้างเวลา output พร้อมแหล่งเวลา และ `recorded_at` แยกเวลาที่บันทึกการเลือก
- วันที่ 12 พ.ย. 2026 Local API อ่านกลับ Candidate ครบ 8 slots ทั้งเช้าและบ่าย รอบเช้า Task 3 ใช้ v9.2 `huber_lite`; รอบบ่าย Task 3 ใช้ v9 `hgb`. รอบบ่าย run `fd9b830b-0eb2-41c1-bc1f-275cf1bce80d` ผ่าน 4/4 และบันทึกก่อน 13:00 ICT. เป็น Local Preview ไม่ใช่หลักฐาน verified LIVE หรือ Hosted delivery
- Acceptance ล่าสุดรายงาน Actual ปิดสำหรับข้อมูลวันที่ 9–11 พ.ย. และตรวจ Metrics API/Dashboard สำหรับ cohort นั้นแล้ว; สี่รายการ replay เช้าวันที่ 9 อยู่ใน descriptive metrics ตามอนุมัติ แต่หลักฐาน release/snapshot เดิมไม่ครบ ต้องรักษาป้ายนี้และจำนวน sample ไว้ ตรวจ Actual ของวันที่ 12 ตามเวลาที่ข้อมูลจริงพร้อม ไม่สมมติว่ามีแล้ว
- XD ledger มีหลักฐานตามช่วงที่ระบุใน Acceptance; ไม่ใช่ระบบ polling ประกาศ SET อัตโนมัติ
- เคยทดสอบ Hosted sync แบบควบคุม รวม retry/readback และ restart recovery. Migration 022 และ `workbench_sync.py` ปัจจุบัน mirror **runs, attempts, selection events**; ยังไม่ mirror outcomes/evaluations. การเลือก Candidate ไม่ได้ sync อัตโนมัติ และรายงานระบุว่า Hosted write gate ปกติปิดอยู่ ต้องตรวจสถานะจริงอีกครั้งก่อนใช้งาน
- เช้าวันที่ 12 มี Local Preview จริงภายหลัง checkpoint ที่ยังระบุว่า v9.2 morning รอรันครั้งแรก; อย่านำข้อความ checkpoint เก่ามาอ้างว่าไม่เคยมี run นี้
- Fetch บ่ายรอบแรกคืนข้อมูล KBANK ของวันเป้าหมายไม่ครบ แม้สถานะงานรวม PASS; Fetch ซ้ำได้แท่งจริง 12:29–12:30. ยังพิสูจน์ไม่ได้ว่า Provider เผยแพร่ช้าหรือ Fetch แรกได้ข้อมูลไม่ครบ

## ขอบเขต Review Dashboard

1. ใช้หน้า Overview, Stocks และ Metrics เดิมเท่าที่เหมาะสม เพิ่มหรือแยกประวัติ **selected Candidate** แบบอ่านอย่างเดียวตามวัน รอบ หุ้น และ task พร้อมผล เวลา output สถานะ replay/evidence และ Actual ที่มีจริง
2. หน้า deploy ต้องไม่เปิด Fetch, Predict, Candidate selection, Readiness หรือ Workbench mutation แก่เพื่อน ตรวจทั้ง navigation, deep link และ API ฝั่ง server; การซ่อนปุ่มอย่างเดียวไม่ใช่การจำกัดสิทธิ์
3. แสดงเวลาอัปเดตล่าสุดและสถานะ pending/provisional/final ตามข้อมูลจริง ไม่สร้าง Actual หรือคะแนนให้ครบ และไม่แสดง Candidate ที่เลือกแล้วเป็นหลักฐานว่าระบบส่งข้อความให้อาจารย์โดยอัตโนมัติ
4. Overview/Stocks ใช้ข้อมูลตลาดที่มีอยู่; หากต้องการราคาสด ต้องตกลงแหล่งและการอัปเดตแยกจากงาน Review นี้

## งานต่อ: Local → Supabase → หน้า deploy

- ตรวจ Local API, schema, Hosted project และสถานะ sync จริงแบบ read-only ก่อนออกแบบจากโค้ดล่าสุด. อย่าถือเอกสาร checkpoint เก่าเป็นสถานะ runtime ปัจจุบัน
- Reuse outbox/envelope/retry/readback และ Migration 022 เท่าที่รองรับ; ออกแบบส่วนที่ขาดเพื่อให้ selected attempts, selection revisions, Actual/outcome revisions และข้อมูลที่ Metrics ใช้ปรากฏตรงกับ Local โดยรักษา ID, provenance, finality และเวลาจริง. จะ sync evaluation revisions หรือสร้าง read model จากข้อมูลที่ sync แล้ว ให้เลือกวิธีเล็กที่สุดที่พิสูจน์ผลตรงกันได้
- ให้หน้า Metrics ใช้กติกาเดียวกับ Local รวม replay ที่ทีมอนุมัติ, pending ที่ไม่นับผิด, sample count, baseline และ paired samples. อย่าแทน `/api/workbench/evaluations` ด้วย `/api/metrics` เดิมโดยสมมติว่าสูตร/cohort เหมือนกัน
- ตรวจสิทธิ์อ่านและการเผยแพร่ข้อมูลที่จำเป็นเท่านั้น; ไม่ส่ง service-role key, credentials หรือ endpoints ที่สั่งงานได้ไปยัง browser. จัดการ migration และ Hosted write ตาม target project และการอนุมัติที่ใช้กับการกระทำนั้น
- กำหนดวิธี refresh และรายงานสถานะ sync สำเร็จ/ค้าง/ล้มเหลว รวม retry หลัง offline หรือ restart; ถ้าเป็นการ sync เป็นช่วง ให้แสดงเวลาข้อมูลล่าสุดและอย่าอ้างว่า realtime

## เกณฑ์ส่งต่อเพื่อ deploy

- เปรียบเทียบ Local กับ Hosted/read-only API และหน้า deploy สำหรับวันเดียวกัน ทั้ง Candidate IDs/values/times, Actual/finality, สถานะ pending/replay และ Metrics รายวัน/สะสม รวม N และ baseline บนชุดตัวอย่างเดียวกัน
- ตรวจการเลือก Candidate เปลี่ยน revision, Actual ใหม่หรือ final revision, retry ซ้ำ, restart และการกลับมา sync หลัง offline โดยไม่สร้างข้อมูลซ้ำหรือแก้ประวัติเงียบ ๆ
- ตรวจหน้า Overview/Stocks/Metrics/History บน desktop และ mobile รวม deep link; ทดสอบว่าเพื่อนเรียก mutation/Fetch/Predict endpoints ไม่ได้จริง
- ตรวจ target Hosting, access protection, configuration, migration status, secrets, source availability และขั้นตอน rollback ก่อน deploy. การ deploy/Hosted mutation เป็นการกระทำแยกจากเอกสารนี้
- Working tree มีไฟล์แก้ไขและ untracked จำนวนมากจากงานก่อนหน้า รวมโค้ด, migrations และ model artifacts; review และจัดชุดส่งมอบโดยรักษางานที่ไม่เกี่ยวข้อง. รายงานระบุว่า full repository CI เคยหยุดที่ missing imports; targeted tests ที่ผ่านไม่ได้หมายความว่า full CI ผ่าน

## จุดเริ่มตรวจ

- [Acceptance Report](LOCAL_FIRST_ACCEPTANCE_2026_11_11.md) — ใช้ 12 November closure update เป็นจุดตั้งต้น; checkpoint เก่าอาจถูก supersede
- [Final Spec](LOCAL_FIRST_PREDICTION_FINAL_SPEC.md) และ [XD ledger](XD_LEDGER_VERIFICATION.md)
- [Sync implementation](../src/live_fetcher/operations/workbench_sync.py), [Migration 022](../supabase/migrations/022_local_first_sync_envelopes.sql), [Local evaluation](../src/live_fetcher/operations/workbench_evaluation.py)
- [Dashboard](../public/dashboard/app.js), [Local server](../src/live_fetcher/operations/server.py), [Deployment notes](LIVE_FETCHER_DEPLOYMENT.md)

เอกสารนี้เป็น handoff ตามหลักฐาน ณ เวลาที่บันทึก ไม่ได้ยืนยันว่ามีการ deploy, เปิด sync อัตโนมัติ หรือทำให้ Hosted Metrics ตรงกับ Local แล้ว

## Implementation update — 12 พฤศจิกายน 2026

- **Phase 1 complete:** migrations 023–024 are applied to the approved Hosted project. Local sync envelopes now include outcomes and reviewed market bars as well as prediction history. The selected 9–12 Nov records were delivered and checked against Local; Candidate IDs, metrics/coverage, and six supported 12 Nov intraday charts matched.
- **Phase 2 code prepared, not deployed:** the existing dashboard switches to a read-only review mode on non-local hosts. Edit `public/dashboard/deploy_config.js` to choose the published modules; the current allowlist is Overview, Stocks, Metrics, and Candidate history. Direct links to other views fall back to an allowed view.
- Review mode reads Candidate revisions, Actual/finality, Local-First metrics, and synced market bars from `/api/review`. It does not call Local Workbench APIs. The review endpoint rejects POST; Fetch is retired (410); Predict requires the private fetch secret and remains disabled for the two-round runtime. The local dashboard keeps its existing Workbench flow.
- Verification: 47 targeted review/sync/evaluation tests pass; route allowlist, Python/JavaScript syntax, and `git diff --check` pass. Direct Hosted readback matched Local metrics/coverage and Candidate event IDs; six chart-symbol payloads matched for 12 Nov.
- Vercel was not deployed. The static browser smoke test used a local static server, so it verified navigation, hidden views, and read-only controls; its `/api/review` call had no API backend. A post-deploy browser check against the configured Vercel Functions is still needed before sharing the URL. No automatic sync schedule or realtime freshness is implied.
