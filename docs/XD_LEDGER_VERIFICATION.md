# XD ledger verification

## One-week forecast window

For the forecast window **2026-11-10 through 2026-11-17**, use no announced cash dividend for `ADVANC` or `KBANK` based on the SET Stock Calendar check below:

- Page: [SET Stock Calendar (X Calendar)](https://www.set.or.th/en/market/stock-calendar/x-calendar)
- Search symbols: `ADVANC`, `KBANK`
- Selected month: November 2026
- Type filter: All
- Search was submitted; no calendar events appeared for either selected symbol in the month.
- The page showed `Last Update 10 Nov 2026 09:17:03` (ICT).
- The empty November calendar was checked at `10 Nov 2026 09:47:34` (ICT).

<!-- XD_EVIDENCE_JSON
{
  "version": 1,
  "provider": "SETTRADE_X_CALENDAR",
  "page_url": "https://www.set.or.th/en/market/stock-calendar/x-calendar",
  "symbols": ["ADVANC", "KBANK"],
  "calendar_month": "2026-11",
  "type_filter": "all",
  "status": "NO_EVENTS",
  "effective_date_start": "2026-11-01",
  "effective_date_end": "2026-11-30",
  "target_date_start": "2026-11-10",
  "target_date_end": "2026-11-17",
  "checked_at": "2026-11-10T09:47:34+07:00",
  "page_updated_at": "2026-11-10T09:17:03+07:00",
  "event_effective_date": null,
  "announcement_available_at": null,
  "feature_contract": "D_d=0; xd=D_d/C_{d-1}=0"
}
XD_EVIDENCE_JSON -->

For target dates in this window, the recorded SET check supports `D_d = 0`; therefore the model's `xd = D_d / C_{d-1}` input is `0` when the prior close is available. The runtime carries the original 10 November check time into each covered target's provenance; it does not claim a new check occurred on the target date. If a later SET/company announcement is available before the prediction cutoff, that event supersedes the no-event check and its amount and announcement time must be retained.

## Scope and limitations

This confirms only the upcoming target-date assumption for these two symbols. It does **not** verify the historical XD ledger, prove that no announcement can be published later, or establish that the full ledger is complete. An empty calendar view is evidence for this one-week check, not a complete historical data file.

The local Preview may use this evidence for the named target range and covered symbols, only after its check time. No event effective date or announcement-availability date exists in this evidence because the calendar showed no events. Historical ledger completeness remains unverified.

The runtime passes admissible scoped evidence through the Task 3 snapshot; the XD warning remains only when no admissible evidence covers the target and previous SET session.

## Ledger evidence to retain

When an XD event exists, retain at least:

```text
symbol,xd_date,dividend_thb,announce_datetime
```

Keep the SET calendar or issuer announcement URL and the time it was checked alongside each ledger extract. For a no-XD check, retain the symbol set, covered date range, query time, and source page rather than treating a missing row as proof of zero.

For Task 3 Local-First snapshots, a complete positive calendar check uses
`status: "EVENTS"` and an `events` array. Each event must include `symbol`,
`xd_date`, positive `dividend_thb`, `announcement_available_at`, an official
`https://www.set.or.th/` `source_url`, and the 64-character
`evidence_sha256` of the retained announcement evidence. Keep the outer
`checked_at`, covered target range, source page, and feature contract as for a
no-event check. The local reader emits both a complete-ledger proof and
`xd_dividend` input rows, but only when `checked_at` and the announcement time
are within the prediction's receipt cutoff. A later check cannot backdate
availability. This path consumes evidence recorded in this ledger; it does not
poll SET automatically.

## Scoped closure — user-supplied SET screenshots, 11 November 2026

The three screenshots show a populated November calendar (9–13 Nov) without
ADVANC/KBANK, and XD-filtered Rights & Benefits tables with Period All. The latest
displayed XD dates are 19 Aug 2026 for ADVANC and 9 Sep 2026 for KBANK. Together
they support no announced XD for the project dates 9–13 Nov and the previous SET
session 6 Nov needed for the 9 Nov forecast. This is scoped no-event evidence,
not a complete historical dividend ledger.

The receipt/check time below is when the attachments were inspected and archived.
Screenshot capture time is unknown. The 20:36 price-header timestamps are quote
updates, not evidence receipt or announcement times. Online page URLs were
confirmed; the dividend/calendar facts here come from the supplied screenshots.

For the remaining forecasts (12–13 Nov), use D=0 and previous-session D=0 as of
this check. Future dates are NO_ANNOUNCED_XD_AS_OF_CHECK, not guaranteed no future
announcement. A later announced dividend supersedes the scoped no-event evidence.
No pre-check historical prediction, candidate or snapshot is rewritten. Targets
9–11 Nov are historically corroborated by these images, but this new evidence
cannot establish availability at their original cutoffs. The older 10 Nov proof
is retained separately and selected when its receipt is admissible.

<!-- XD_EVIDENCE_JSON
{
  "version": 1,
  "provider": "SETTRADE_X_CALENDAR",
  "page_url": "https://www.set.or.th/en/market/stock-calendar/x-calendar",
  "symbols": [
    "ADVANC",
    "KBANK"
  ],
  "calendar_month": "2026-11",
  "type_filter": "XD",
  "status": "NO_EVENTS",
  "effective_date_start": "2026-11-06",
  "effective_date_end": "2026-11-13",
  "target_date_start": "2026-11-11",
  "target_date_end": "2026-11-13",
  "checked_at": "2026-11-11T22:16:39+07:00",
  "page_updated_at": null,
  "event_effective_date": null,
  "announcement_available_at": null,
  "feature_contract": "D_d=0; xd=D_d/C_{d-1}=0",
  "evidence_kind": "USER_SUPPLIED_SET_SCREENSHOTS",
  "evidence": [
    {
      "path": "outputs/local_fallback/xd_evidence/2026-11-11/set-x-calendar.png",
      "sha256": "ef14e286d32cc6a605d85b7b9ffa1a48e5bfdd729764191a19fe7cf21e7d7b3b",
      "source_url": "https://www.set.or.th/en/market/stock-calendar/x-calendar"
    },
    {
      "path": "outputs/local_fallback/xd_evidence/2026-11-11/advanc-rights-benefits.png",
      "sha256": "8f40668ce979f47507a3d7c8bca5fa5af5242b0d67892b2b9340b096cb7c9727",
      "source_url": "https://www.set.or.th/en/market/product/stock/quote/ADVANC/rights-benefits"
    },
    {
      "path": "outputs/local_fallback/xd_evidence/2026-11-11/kbank-rights-benefits.png",
      "sha256": "dd8dee115297ff9d85938cea91d38a685b9308c27c4f5e059b00238b87ed1a42",
      "source_url": "https://www.set.or.th/en/market/product/stock/quote/KBANK/rights-benefits"
    }
  ],
  "latest_displayed_xd": {
    "ADVANC": "2026-08-19",
    "KBANK": "2026-09-09"
  }
}
XD_EVIDENCE_JSON -->

Acceptance: **CLOSED for remaining project dates 12–13 November**, with historical
corroboration for 9–11 November subject to the receipt limits above. Targeted
regression: 92 passed, including four actual Task 3 model executions using
isolated date-shifted bundled fixtures: D=0, xd=0, XD diagnostics READY and model
metadata VERIFIED. No full historical-ledger completeness or future-announcement
guarantee is claimed.
