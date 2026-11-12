"""Source-isolated SET market-data collectors and dashboard runtime."""

# Task 1's pooled release needs current context for all seven configured stocks.
# The prediction ledger still emits only ADVANC and KBANK rows.
SYMBOLS = ("ADVANC", "KBANK", "BBL", "KTB", "SCB", "TRUE", "TTB")
# Local MT5 chart storage does not contain every legacy dashboard symbol.
LOCAL_PI_CHART_SYMBOLS = ("ADVANC", "KBANK", "BBL", "KTB", "SCB", "TTB")
SOURCE = "oanor_set"
MARKET = "SET"
CURRENCY = "THB"
TIMEZONE = "Asia/Bangkok"
SESSIONS = (
    ("morning", "09:30", "12:30"),
    ("afternoon", "13:30", "16:40"),
)
