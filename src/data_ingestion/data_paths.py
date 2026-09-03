"""Canonical locations for repository data stages."""

from pathlib import Path


DATA = Path("data")
DOCS = DATA / "docs"
RAW = DATA / "raw"
RAW_ITICK = RAW / "itick"
RAW_PROBES = RAW / "probe"
RAW_ITICK_PROBE = RAW_PROBES / "itick-probe"
RAW_YAHOO = RAW / "yahoo"
PROCESSED = DATA / "processed"
PROCESSED_ITICK = PROCESSED / "itick"
PROCESSED_DAILY = PROCESSED / "daily"
PROCESSED_MASTER = PROCESSED / "master"
PROCESSED_REPORTS = PROCESSED / "reports"
PREDICTIONS = DATA / "predictions"
