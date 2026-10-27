# Thai Stock Prediction

This context defines the prediction outcomes used across the project's stock-classification tasks.

## Language

**Same-day Up**:
The current trading session's final close is strictly greater than the preceding trading session's final close.
_Avoid_: Tomorrow Up, next-day Up

**Next-session Up**:
The following trading session's final close is strictly greater than the current trading session's final close; a tie is Not Up.
_Avoid_: Tomorrow Up, next-day Up

**Prediction date**:
The trading session whose cutoff-visible information is used to produce a prediction.
_Avoid_: Target date

**Outcome date**:
The trading session whose target prices resolve a prediction's Up or Not-Up outcome.
_Avoid_: Prediction date

**Next-session morning Up**:
The following observed trading session's pre-lunch close is strictly greater than that session's opening price; a tie is Not Up. Its Prediction date is the preceding completed session, with the prediction made after the close.
_Avoid_: Next-session Up, same-day Up, full-day Up

