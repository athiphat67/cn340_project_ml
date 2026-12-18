# CN340 Review Dashboard — Deploy Handoff

วันที่จัดทำครั้งแรก: 12 พฤศจิกายน 2026 · เวลาอ้างอิง Asia/Bangkok

## Production ล่าสุด — 14 พฤศจิกายน 2026

ส่วนนี้เป็นสถานะปัจจุบันและ supersede ข้อความ deployment/evaluation ที่เก่ากว่าในเอกสาร; sections ที่ลงวันที่ด้านล่างเก็บไว้เป็นประวัติการทำงาน

- **Deployment:** Production เป็น `READY` ที่ [https://cn340-project-ml.vercel.app](https://cn340-project-ml.vercel.app) — Vercel deployment `dpl_2xWLab5QJxeQK2vpWzudDxaHG1YA` (`cn340-project-itdx2h8uw-richgithub.vercel.app`). Deploy โดยตรงจาก Vercel CLI ด้วยไฟล์ runtime ใน working tree; Vercel ไม่มี Git source SHA สำหรับ deployment นี้. ไม่มี commit หรือ push จากรอบนี้
- **การเข้าถึงและตรวจหลัง deploy:** หน้า Production และ `GET /api/review` ตอบ HTTP 200 โดยไม่ต้องล็อกอิน. เปิด Metrics ใน browser หลัง deploy และตรวจ API สำหรับช่วง 15 ต.ค.–14 พ.ย.; API ระบุ source data ล่าสุด 14 พ.ย. 2026 เวลา 16:09 ICT. หน้าเป็น read-only review; ไม่ใช่ระบบ sync แบบ realtime
- **Coverage:** เลือกครบ 40/40 slots; Actual final 40, provisional 0, waiting for actual 0 และ unselected 0. มี 36 slots ที่ prediction evidence ครบ; อีก 4 slots เป็น replay ที่ release/snapshot evidence ไม่ครบ แต่รวมคำนวณตามกติกาที่อนุมัติ (replay included 4/4)
- **Task 3 เทียบ baseline:** ADVANC paired N=10, captured anchors 4, reconstructed retrospective anchors 6, unavailable 0 — model MAE 1.232 THB / RMSE 2.100 เทียบ baseline MAE 1.200 / RMSE 2.098. KBANK paired N=10, captured 4, reconstructed 6, unavailable 0 — model MAE 1.864 / RMSE 3.189 เทียบ baseline MAE 2.100 / RMSE 3.240. รวมสองหุ้น paired N=20 และ retrospective anchors 12
- **ข้อจำกัดของผล:** N=10 ต่อหุ้นยังเป็นผลเชิงพรรณนาและต่ำกว่าคำแนะนำ 30 samples ที่ evaluator แสดง; 4 replay slots ยังขาด release/snapshot evidence แม้ถูกนับใน metric. การ refresh Local → Supabase เป็นแบบ explicit/on-demand; เวลา source ด้านบนคือเวลาของข้อมูลล่าสุด ไม่ใช่คำรับรองว่า mirror เพิ่ง sync
- **Build และ checks:** Vercel Cloud Build สำเร็จและ Production READY; builder ใช้ Python 3.12 และ uv 0.13.5. Pre-deploy targeted suite ผ่าน 64 tests และ 4 subtests; `node --check` และ `git diff --check` ผ่าน. ไม่ได้รัน full repository suite รอบนี้. Local Vercel build ไม่ได้รันเพราะเครื่องไม่มี `uv`
- **Repository กับ Production:** static assets `public/index.html`, `public/dashboard/app.js`, `deploy_config.js`, `metrics_view.js` และ `styles.css` ตรงกับไฟล์ที่ Production เสิร์ฟ (SHA-256 ตรงกัน). API behavior บน Production ส่ง paired N และ anchor counts ตามข้างต้น. Tests, documentation และ migration ไม่ใช่ browser assets; migration 024 ใช้กับ Supabase แยกแล้ว. Branch `feature/data-live-fetcher` ตรงกับ upstream ที่ติดตาม แต่มี working-tree changes ที่ยังไม่ commit; Production จึงเป็น snapshot จาก local files ไม่ใช่ deployment ที่ผูกกับ commit
- **Vercel bypass credential:** การตรวจ protection เคยแสดง automation bypass credential ใน output. ไม่ใส่ค่า credential ในเอกสารหรือ source. ให้สร้าง secret ใหม่ใน Vercel Project Settings → Deployment Protection → Protection Bypass for Automation, เปลี่ยนค่าใน trusted automation ที่ใช้งาน, แล้ว revoke/delete secret เดิมและตรวจว่า secret เดิมใช้ไม่ได้. หากเปลี่ยน secret ที่เลือกเป็น `VERCEL_AUTOMATION_BYPASS_SECRET` ให้ redeploy เพื่อให้ deployment ใช้ค่าใหม่; หากไม่มี automation ใช้ bypass นี้ ให้ revoke secret เดิมได้โดยไม่ต้องเผยแพร่ค่าให้ใคร. ดู [Vercel Protection Bypass for Automation](https://vercel.com/docs/deployment-protection/methods-to-bypass-deployment-protection/protection-bypass-automation)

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

- [Acceptance Report](archive/LOCAL_FIRST_ACCEPTANCE_2026_11_11.md) — ใช้ 12 November closure update เป็นจุดตั้งต้น; checkpoint เก่าอาจถูก supersede
- [Final Spec](archive/LOCAL_FIRST_PREDICTION_FINAL_SPEC.md) และ [XD ledger](XD_LEDGER_VERIFICATION.md)
- [Sync implementation](../src/live_fetcher/operations/workbench_sync.py), [Migration 022](../supabase/migrations/022_local_first_sync_envelopes.sql), [Local evaluation](../src/live_fetcher/operations/workbench_evaluation.py)
- [Dashboard](../public/dashboard/app.js), [Local server](../src/live_fetcher/operations/server.py), [Deployment notes](archive/LIVE_FETCHER_DEPLOYMENT.md)

เอกสารนี้เป็น handoff ตามหลักฐาน ณ เวลาที่บันทึก ไม่ได้ยืนยันว่ามีการ deploy, เปิด sync อัตโนมัติ หรือทำให้ Hosted Metrics ตรงกับ Local แล้ว

## Implementation update — 12 พฤศจิกายน 2026

- **Phase 1 complete:** migrations 023–024 are applied to the approved Hosted project. Local sync envelopes now include outcomes and reviewed market bars as well as prediction history. The selected 9–12 Nov records were delivered and checked against Local; Candidate IDs, metrics/coverage, and six supported 12 Nov intraday charts matched.
- **Phase 2 code prepared, not deployed:** the existing dashboard switches to a read-only review mode on non-local hosts. Edit `public/dashboard/deploy_config.js` to choose the published modules; the current allowlist is Overview, Stocks, Metrics, and Candidate history. Direct links to other views fall back to an allowed view.
- Review mode reads Candidate revisions, Actual/finality, Local-First metrics, and synced market bars from `/api/review`. It does not call Local Workbench APIs. The review endpoint rejects POST; Fetch is retired (410); Predict requires the private fetch secret and remains disabled for the two-round runtime. The local dashboard keeps its existing Workbench flow.
- Verification: 47 targeted review/sync/evaluation tests pass; route allowlist, Python/JavaScript syntax, and `git diff --check` pass. Direct Hosted readback matched Local metrics/coverage and Candidate event IDs; six chart-symbol payloads matched for 12 Nov.
- Vercel was not deployed. The static browser smoke test used a local static server, so it verified navigation, hidden views, and read-only controls; its `/api/review` call had no API backend. A post-deploy browser check against the configured Vercel Functions is still needed before sharing the URL. No automatic sync schedule or realtime freshness is implied.

## Final verification and delivery — 13 พฤศจิกายน 2026

This section supersedes the earlier “Phase 2 code prepared, not deployed” and “Vercel was not deployed” statements above. Verification reflects the Local database, approved Hosted Supabase project, pushed feature branch, and Production deployment checked on 13 Nov.

- **Local runtime:** Pi MT5 morning Fetch passed watermark, fetch validation, and exact persistence readback for 7,039 submitted/read-back bars; it created no prediction, candidate, or actual rows. Readiness-only exited successfully without inference: both Task 2 slots were GOOD; Task 3 was DEGRADED because same-day external index freshness and optional XD input were unavailable. A separate persisted-input dry run passed all four morning slots (Task 2 GOOD, Task 3 DEGRADED but executable); it did not fetch or write a prediction/run. Local DB reported available with no queued, running, or interrupted jobs. This verifies the runtime path with stored input, not the freshness of the next morning’s provider data.
- **Prediction and Actual behavior:** Readiness remains advisory, slots execute independently, and successful Local predictions retain their input/model/fallback/time provenance. The late-session Actual fallback uses the exact complete, unimputed 16:35–16:36 ICT Pi MT5 M1 bar only as provisional evidence; SET daily remains the final authority. The four 12 Nov afternoon outcomes synced with that provisional status. No Actual was promoted to final, no 13 Nov LIVE result was fabricated, and no scheduler or LIVE dispatch configuration was enabled.
- **Local → Supabase:** 12 Nov envelope was delivered idempotently and read back by payload hash. The checked range has matching Local/Hosted IDs and payloads for 37 runs, 170 attempts, 32 selection revisions, and 126 outcomes. Metrics and coverage match exactly; finality/status counts match (42 final/READY, 60 provisional/PRELIMINARY, 12 BLOCKED, 12 WAITING). The four 12 Nov afternoon provisional outcomes are present. For ADVANC, KBANK, BBL, KTB, SCB, and TTB, the synced 12 Nov market-bar payloads match Local; respective M1 counts are 302, 299, 279, 302, 287, and 305. Sync is explicit/on-demand, not real-time or automatic.
- **Dashboard and access:** Production is `READY` at [https://cn340-project-ml.vercel.app](https://cn340-project-ml.vercel.app), deployed from clean `feature/data-live-fetcher` code commit `80b4b537f42ef1699fa6893da21932cb0193daeb` (Vercel deployment `dpl_3LYUbvwptJvKLvGTDSejgn5TYgKa`). Overview, Stocks, Candidate History, and Metrics were checked in the browser. Overview shows six synced symbols; Stocks shows the 12 Nov chart; Candidate History shows 32 revisions (32 current, 0 superseded) and 8 provisional / 24 final; Metrics shows matching coverage. XLSX export returned a valid workbook. POST review is 405, Fetch is 410, unauthenticated Predict is 401, and Workbench/one-click/candidate-mutation routes are absent (404). No visitor write credentials or scheduler are exposed.
- The dashboard reports Supabase/read-only and the latest source-record or market-bar receipt time; it does not show a separate mirror-receipt timestamp or promise live synchronization. Treat it as a read-only snapshot that advances only after a later Local → Supabase sync.
- **Checks:** targeted changed-area suite: 289 passed, 3 skipped. Broader runnable repository suite: 1,739 passed, 43 skipped, 266 subtests passed. Python compile, JavaScript syntax, and `git diff --check` passed. The unfiltered suite still cannot collect four unrelated tests because the checkout lacks `src.data_ingestion.intraday_30m.normalize_itick_30m` and `src.task2.session_cnn`; the two nested model-bundle tests import the latter from an absent top-level package. Task 3 artifact tests also skip where gitignored local PIT snapshots are absent.
- Local `vercel build --prod` could not run because this machine lacks `uv`; Vercel Cloud Build supplied `uv 0.13.5` and completed the Production deployment. This is a local build-tool limitation, not a failed Production build.
- **Morning handoff:** no code blocker was found in the Local stored-input path. At market open, run the normal Pi MT5 Fetch and inspect its watermark/readback before Predict. Provider/network freshness at that future time cannot be certified in advance; Task 3 may remain DEGRADED when optional/external inputs are absent, while still allowing supported inference. If provider Fetch or Local DB readback fails, preserve the slot-specific reason and do not claim a successful LIVE delivery.
- Code commits are pushed to `fork/feature/data-live-fetcher`; `origin/main` was not changed. Production runs the code commit above. The final handoff documentation commit may be newer than the deployed code because it records this verification only.
