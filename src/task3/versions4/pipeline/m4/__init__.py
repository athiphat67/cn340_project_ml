"""M4 controlled experiments (MILESTONES.md M4, HYPOTHESES.md revision 2).

The deliverable is a procedure, not a spec: inside every fit block the sixteen
candidates compete on an inner CV cut from that block's training pool, the
winner is refitted on the whole pool and predicts the block. Nothing here ever
reads the fold it is predicting.

M2 is imported, never edited. ``m2.run.code_digest`` covers the M2 package, so
a byte change there would break the reproducibility S31 accepted.
"""
