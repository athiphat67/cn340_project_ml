# 01: Audited after-close reference campaign

**What to build:** Turn the supplied one-minute history into auditable next-session morning outcomes, fixed daily evaluation samples and development-only reference predictions for both stocks through the public campaign boundary.

**Blocked by:** None (can start immediately).

**Status:** ready-for-agent

- [ ] Use immutable KBANK/ADVANC sources and record source/configuration fingerprints.
- [ ] Predict after the completed current session, including closing records; tomorrow's data supplies labels only.
- [ ] Require next-session first morning open within 09:55–10:00 and the 12:29 close; ties are Not Up and invalid outcomes never skip to another session.
- [ ] Preserve missing source minutes and historical session-hour changes; aggregate partial candles without crossing lunch or fabricating prices.
- [ ] Freeze outcome-date split boundaries and common sample identities before quality/warm-up exclusions; report excluded dates with explicit reasons.
- [ ] Produce eight purged development windows, training-majority and last-resolved-morning persistence predictions, metrics and an audit report without historical-test scoring.
- [ ] Verify strict labels, after-close completion, future-data invariance, calendar edges and source immutability at the public campaign boundary.
- [ ] Document the new morning outcome distinctly from archived full-day and same-day experiments.
