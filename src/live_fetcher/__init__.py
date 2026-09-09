"""Live Oanor-to-Supabase market data collector."""

SYMBOLS = ("ADVANC", "KBANK")
SOURCE = "oanor_set"
MARKET = "SET"
CURRENCY = "THB"
TIMEZONE = "Asia/Bangkok"
SESSIONS = (
    ("morning", "09:30", "12:30"),
    ("afternoon", "13:30", "16:40"),
)

