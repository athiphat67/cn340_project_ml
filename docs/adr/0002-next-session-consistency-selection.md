# Select next-session models by validation-window consistency

Status: superseded for the next-session workflow by ADR 0003. This document
records the earlier three-window design and its rationale.

The next-session comparison ranks candidate winners using validation data only.
The primary criterion is the lowest balanced accuracy across the three expanding
validation windows. Mean balanced accuracy, lower standard deviation, and model
simplicity break subsequent ties. Historical-test metrics remain descriptive
and cannot replace the selected winner.

Logistic Regression uses a backward-eliminated official-close momentum family.
Removal rankings are learned from the chronological training prefix, while the
checkpoint on that elimination path is selected with the same consistency-first
validation criterion. Official-close inputs are lagged so that a prediction for
session `d` can use official closes only through `d-1`.

This decision favors models that remain at or above the 0.50 balanced-accuracy
baseline across changing validation regimes instead of models with a high mean
driven by one unusually strong window. It does not guarantee historical-test or
future performance; the exposed historical test and future live evaluation are
reported separately.
