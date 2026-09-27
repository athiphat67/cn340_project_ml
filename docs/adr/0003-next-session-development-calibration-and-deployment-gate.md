# Use development-wide walk-forward selection and an explicit deployment gate

The next-session model keeps the chronological 70% train, 15% validation, and
15% historical-test partition. Model decisions use only the combined 85%
development period through eight purged expanding windows. The initial prefix
contains 55% of development, the remainder is evaluated in eight disjoint
blocks, and one row is purged at each train/evaluation boundary.

Logistic Regression uses symbol-specific, cutoff-safe official-close pools.
Scaling and C are tuned jointly with backward elimination. The decision
threshold is the median training score produced by the same fitted model that
will score the next block. This replaces the earlier transfer of an absolute
threshold from an inner model to a different refit, which produced unstable
all-Up or all-Not-Up decisions.

Peer-stock inputs are lagged official-close features. A prediction for date `d`
uses peer closes only through `d-1`. The structural audit mutates each source
symbol separately and requires current-row invariance plus next-session
visibility.

Test metrics cannot choose the winner. After the development winner is frozen,
the previously exposed final 15% is reported descriptively and may only tighten
the deployment gate. A winner must exceed 0.50 balanced accuracy in every
development window and on the descriptive test to become a paper-trading
candidate. Failure produces `no_trade`. Passing never authorizes live orders;
unseen forward data and cost/slippage validation are still required.

This decision favors reproducible calibration and abstention over forcing a
trade from a model whose historical evidence does not generalize.
