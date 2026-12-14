"""Adapters for the pinned Batch E handoffs.

The adapters preserve each bundle's own feature builder.  They fail closed when
the point-in-time snapshot cannot establish a required value; model fallbacks
are invoked only when declared inside that same handoff.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from decimal import Decimal, ROUND_HALF_UP
import hashlib
import importlib
import importlib.util
import json
import math
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from typing import Any

from .input_snapshot import InputRequirement, InputSnapshot, SnapshotError
from .model_adapters import (
    ModelAdapterError, ReleaseRegistry, ReleaseState, RoundRelease, Task2Result, Task3Result,
)
from .prediction_schedule import RoundPolicy, RoundSlot, THAI
from .trading_calendar import load_calendar


ROOT = Path(__file__).resolve().parents[3]
BUNDLES = ROOT / "src/live_fetcher/model_bundles/batch_e"
TASK3_EXTERNAL = ("^GSPC", "THD", "THB=X", "^N225", "^HSI")
TASK2_EXTERNAL = ("^GSPC", "^IXIC", "^VIX")
EXTERNAL_NAMES = {"^GSPC": "spx", "THD": "thd", "THB=X": "thb", "^N225": "n225", "^HSI": "hsi"}
_SET_PRICE_TICKS = (
    (Decimal("2"), Decimal("0.01")), (Decimal("5"), Decimal("0.02")),
    (Decimal("10"), Decimal("0.05")), (Decimal("25"), Decimal("0.10")),
    (Decimal("100"), Decimal("0.25")), (Decimal("200"), Decimal("0.50")),
    (Decimal("400"), Decimal("1.00")), (None, Decimal("2.00")),
)


def _set_tick_price(price: float) -> float:
    """Round a Task 3 close forecast to the nearest tradable SET price tick."""
    if not math.isfinite(price) or price <= 0:
        raise ModelAdapterError("Task 3 v9 returned a nonpositive or non-finite close")
    value = Decimal(repr(price))
    tick = next(tick for upper, tick in _SET_PRICE_TICKS if upper is None or value < upper)
    return float((value / tick).quantize(Decimal("1"), rounding=ROUND_HALF_UP) * tick)


def _bars(symbols: tuple[str, ...], lookback_days: int, *, optional: bool = False,
          sessions: tuple[str, ...] = ("morning", "afternoon")) -> InputRequirement:
    return InputRequirement(
        kind="bars", symbols=symbols, source="yahoo_chart_1m", interval="1m",
        lookback_days=lookback_days, fields=("open", "high", "low", "close", "volume"),
        min_records=1, sessions=sessions, qualities=("degraded", "healthy"),
        optional=optional,
    )


def _daily(symbols: tuple[str, ...], source: str, reference_kind: str, fields: tuple[str, ...],
           *, lookback_days: int, min_records: int = 1, optional: bool = False,
           allow_same_day: bool = False, quality: str = "degraded") -> InputRequirement:
    return InputRequirement(
        kind="daily_references", symbols=symbols, source=source, interval="1d",
        lookback_days=lookback_days, fields=fields, min_records=min_records,
        sessions=("external_daily",) if source == "yahoo_finance" else
                 ("derived_daily",) if source in {"mt5_1m_derived", "merged_1m_derived"} else ("official_close",),
        qualities=(quality,), reference_kind=reference_kind, optional=optional,
        price_bases=("raw",) if source == "yahoo_finance" else ("as_published", "raw"),
        allow_same_day=allow_same_day,
    )


def _requirements(task: str, round_name: str, symbol: str) -> tuple[InputRequirement, ...]:
    if task == "task2" and round_name == "morning":
        return (_bars((symbol,), 60),)
    if task == "task2" and round_name == "afternoon":
        needed = (symbol,)
        requirements = [_bars(needed, 2)]
        if symbol == "KBANK":
            requirements.append(_bars(("BBL", "KKP", "KTB", "TISCO"), 2, optional=True))
        external = ("^GSPC", "^IXIC", "^VIX") if symbol == "KBANK" else ("^GSPC", "^IXIC")
        requirements.append(_daily(external, "yahoo_finance", "yahoo_external_daily",
                                   ("open", "high", "low", "close"), lookback_days=90,
                                   min_records=21, quality="degraded"))
        return tuple(requirements)

    peer_symbols = ("BBL", "KTB", "SCB", "TTB", "KKP", "TISCO") \
        if symbol == "KBANK" and round_name == "afternoon" else ()
    task3_sessions = ("morning", "afternoon", "auction", "closing_label")
    requirements = [_bars((symbol,), 120, sessions=task3_sessions)]
    if peer_symbols:
        requirements.append(_bars(peer_symbols, 120, optional=True, sessions=task3_sessions))
    if round_name == "morning":
        requirements.append(_daily((symbol,), "merged_1m_derived", "merged_1m_derived_ohlcv",
                                   ("open", "high", "low", "close", "volume"),
                                   lookback_days=120, min_records=21, quality="degraded"))
    else:
        requirements.append(_daily((symbol,), "merged_1m_derived", "merged_1m_derived_ohlcv",
                                   ("open", "high", "low", "close", "volume"),
                                   lookback_days=120, min_records=21, quality="degraded"))
    requirements.append(_daily(TASK3_EXTERNAL, "yahoo_finance", "yahoo_external_daily",
                               ("open", "high", "low", "close"), lookback_days=120,
                               min_records=21, allow_same_day=True, quality="degraded"))
    return tuple(requirements)


def _release(policy: RoundPolicy, task: str, round_name: str, symbol: str,
             release_id: str, inputs: tuple[InputRequirement, ...]) -> RoundRelease:
    timing = next(item for item in policy.timings if item.name == round_name)
    target = policy.target(task, round_name)
    return RoundRelease(release_id=release_id, contract_version=policy.contract_version,
        task=task, round=round_name, target_definition_id=target.id, symbols=(symbol,),
        event_cutoff=timing.event_cutoff, receipt_cutoff=timing.receipt_cutoff,
        inputs=inputs, output_unit=target.output_unit, price_basis=target.price_basis)


def _calendar_dates(target: date, *, count: int = 90) -> list[str]:
    calendar = load_calendar()
    days = []
    current = target
    for _ in range(count * 2):
        if calendar.is_trading_day(current):
            days.append(current.isoformat())
            if len(days) >= count:
                break
        current -= timedelta(days=1)
    if len(days) < 21 or days[0] != target.isoformat():
        raise ModelAdapterError("reviewed SET calendar does not cover required model history")
    return list(reversed(days))


def _bar_frame(snapshot: InputSnapshot, symbols: tuple[str, ...] | None = None, *, include_imputed=True):
    import pandas as pd
    from .missing_bars import prepare_session_bars, session_bounds

    records = [record for record in snapshot.records if record.kind == "bars"
               and (symbols is None or record.symbol in symbols)]
    rows = []
    for record in records:
        values = dict(record.fields)
        rows.append({"symbol": record.symbol, "timestamp": record.event_start.isoformat(),
            "bar_end": record.event_end.isoformat(), "available_at": record.received_at.isoformat(),
            **values, "is_complete": record.complete, "is_imputed": record.is_imputed})
    groups = {}
    columns = ("symbol", "timestamp", "bar_end", "available_at", "open", "high", "low", "close", "volume", "is_complete", "is_imputed")
    if not include_imputed:
        return pd.DataFrame(rows, columns=columns)
    from ..market_data.source_merge import MEMBER_SOURCES
    for record in records:
        if record.session in {"morning", "afternoon"}:
            # Merged member sources share one session grid (Settrade only fills the tail).
            source = MEMBER_SOURCES if record.source in MEMBER_SOURCES else record.source
            groups.setdefault((record.symbol, source, record.trade_date, record.session), []).append(record)
    for (symbol, source, day, session), source_records in groups.items():
        session_start, session_end = session_bounds(date.fromisoformat(day), session)
        start = datetime.combine(date.fromisoformat(day), session_start, tzinfo=THAI)
        end = datetime.combine(date.fromisoformat(day), session_end, tzinfo=THAI)
        # Leading-bar carry: the latest real bar of this symbol before the session,
        # from either merged member source (their closes agree; see overlap report).
        earlier = [r for r in records if r.symbol == symbol and r.event_end <= start
                   and r.event_end <= snapshot.event_cutoff_at and r.received_at <= snapshot.receipt_cutoff_at
                   and r.ingested_at <= snapshot.receipt_cutoff_at and r.complete and not r.is_imputed]
        carry = max(earlier, key=lambda r: r.event_end, default=None)
        filled = prepare_session_bars(source_records, symbol=symbol, source=source, session=session,
            start=start, end=end, event_cutoff=snapshot.event_cutoff_at,
            receipt_cutoff=snapshot.receipt_cutoff_at, carry=carry)
        for bar in filled:
            if not bar.imputed:
                continue
            rows.append({"symbol": symbol, "timestamp": bar.start.isoformat(), "bar_end": bar.end.isoformat(),
                "available_at": max(bar.origin.received_at, bar.end).isoformat(), "open": bar.open,
                "high": bar.high, "low": bar.low, "close": bar.close, "volume": 0.0,
                "is_complete": True, "is_imputed": True})
    return pd.DataFrame(rows, columns=("symbol", "timestamp", "bar_end", "available_at", "open", "high",
                                      "low", "close", "volume", "is_complete", "is_imputed"))


def _daily_frames(snapshot: InputSnapshot):
    import pandas as pd

    official, external = [], []
    for record in snapshot.records:
        if record.kind != "daily_references":
            continue
        values = dict(record.fields)
        if record.reference_kind in {"official_daily_ohlcv", "mt5_1m_derived_ohlcv", "merged_1m_derived_ohlcv"}:
            official.append({"symbol": record.symbol, "trade_date": record.trade_date,
                             "available_at": record.received_at.isoformat(), **values})
        elif record.reference_kind == "yahoo_external_daily":
            external.append({"symbol": record.symbol, "trade_date": record.trade_date,
                             "available_at": record.received_at.isoformat(), **values})
    return (pd.DataFrame(official, columns=("symbol", "trade_date", "open", "high", "low", "close", "volume", "available_at")),
            pd.DataFrame(external, columns=("symbol", "trade_date", "open", "high", "low", "close", "volume", "available_at")))


def _task3_model_metadata(package: Path, model_name: str, day: date, snapshot: InputSnapshot,
                          same_day: set[str], xd_verified: bool, xd_events: list) -> dict:
    model_file = package / "bundle" / "models.joblib"
    symbol = snapshot.slot_identity[2]
    equity_rows = [record for record in snapshot.records if record.symbol == symbol
                   and record.kind in {"bars", "daily_references"}]
    equity_sources = {}
    for kind in ("bars", "daily_references"):
        rows = [record for record in equity_rows if record.kind == kind]
        if rows:
            equity_sources[kind] = {
                "sources": sorted({record.source for record in rows}),
                "records": len(rows),
                "qualities": sorted({record.quality for record in rows}),
                "latest_event_at": max(record.event_end for record in rows).isoformat(),
                "latest_received_at": max(record.received_at for record in rows).isoformat(),
            }
    return {
        "release_id": ("task3-v9.2-morning-huber-lite-2026-11-11"
                       if snapshot.slot_identity[-1] == "morning" else "task3-v9-prereg-2026-11-09"),
        "actual_model": model_name,
        "shrinkage": {"huber": None, "huber_lite": None, "hgb": None,
                      "ols_atc": 0.7, "ols_small": 0.5}[model_name],
        "model_file": "bundle/models.joblib",
        "model_file_sha256": hashlib.sha256(model_file.read_bytes()).hexdigest(),
        "input_path": {
            "equity": equity_sources,
            "external_daily": {
                symbol: {
                    "state": "OPEN_AVAILABLE" if symbol in same_day else "OPEN_MISSING_STATUS_UNVERIFIED",
                    "trade_date": day.isoformat() if symbol in same_day else None,
                    "received_at": next((record.received_at.isoformat() for record in snapshot.records
                        if record.kind == "daily_references" and record.source == "yahoo_finance"
                        and record.symbol == symbol and record.trade_date == day.isoformat()), None),
                    "substitution": (None if symbol in same_day else {
                        "field": EXTERNAL_NAMES[symbol], "value": 0.0,
                        "reason": "missing_open_market_status_unverified",
                    }),
                } for symbol in ("^N225", "^HSI")
            },
            "s50": {"state": "NOT_REQUIRED_FOR_MODEL" if model_name == "huber_lite"
                    else "NOT_USED_BY_ACTUAL_MODEL"},
            "xd": {"state": "VERIFIED" if xd_verified else "UNVERIFIED", "event_count": len(xd_events)},
        },
    }


@dataclass
class Task2MorningAdapter:
    candidate_root: Path = BUNDLES / "task2_cnn_morning/peer_src/task2/session_cnn/live_candidates"

    def prepare(self, snapshot: InputSnapshot, _release: RoundRelease) -> dict[str, Any]:
        import pandas as pd
        symbol = snapshot.slot_identity[2]
        rows = _bar_frame(snapshot, include_imputed=True)
        rows = rows.loc[rows.symbol.eq(symbol)].copy()
        # Team policy (data engineer, 2026-12-11): every slot must produce a forecast, so
        # no-trade minutes are handed over as team-filled bars (previous close, volume 0).
        # The vendored handoff drops is_imputed rows and enforces observed endpoints; the
        # adapter hands filled rows over as usable. A warning is raised only when the
        # real bars alone would have failed that training gate (see _training_gate_warning).
        real_bars = rows.loc[~rows.is_imputed].copy()
        filled_count = int(rows.is_imputed.sum())
        rows["is_imputed"] = False
        root = self.candidate_root.parents[2]
        if str(root) not in sys.path:
            sys.path.insert(0, str(root))
        module = importlib.import_module("task2.session_cnn.predict_live")
        manifest = module.load_manifest(symbol, root=self.candidate_root)
        manifest = json.loads(json.dumps(manifest))
        manifest["label_and_execution_sessions"]["morning"]["cutoff"] = snapshot.event_cutoff_at.astimezone(THAI).strftime("%H:%M:%S")
        return {"module": module, "bars": rows,
                "calendar": pd.Series(_calendar_dates(date.fromisoformat(snapshot.slot_identity[1]), count=21)),
                "manifest": manifest, "symbol": symbol, "day": snapshot.slot_identity[1],
                "real_bars": real_bars, "filled_count": filled_count}

    def predict(self, prepared: dict[str, Any], context: RoundSlot) -> Task2Result:
        import torch
        result = prepared["module"].predict(prepared["bars"], prepared["calendar"], prepared["manifest"],
            date=prepared["day"], session="morning", as_of=context.inference_start_at.isoformat(),
            device=torch.device("cpu"), root=self.candidate_root,
            availability_cutoff=context.receipt_cutoff_at.isoformat())
        if result.get("status") != "forecast" or result.get("decision") not in {"Up", "Not Up"}:
            detail = {key: result[key] for key in ("status", "reason", "signal_reason", "missing", "coverage")
                      if key in result}
            raise ModelAdapterError("Task 2 Morning handoff returned no signal: " +
                                    json.dumps(detail, sort_keys=True, default=str))
        return Task2ResNetResult(result["decision"], float(result["score_up"]),
                                 _training_gate_warning(prepared, context))


def _training_gate_warning(prepared: dict[str, Any], context: RoundSlot) -> str | None:
    """Warn only when the real bars alone fail the vendored STFT training gate.

    Within that gate (endpoints observed, >=90% observed, gaps <=2 minutes) the
    vendored code forward-fills the same previous close, so team-filled bars give
    identical model input and no warning is needed.
    """
    if "real_bars" not in prepared or not prepared.get("filled_count"):
        return None
    try:
        import pandas as pd
        build = importlib.import_module("task2.build_session_stft")
        module, manifest, day = prepared["module"], prepared["manifest"], prepared["day"]
        cutoff, _ = module.decision_times(manifest, day, "morning", context.inference_start_at.isoformat())
        dates = module.history_dates(prepared["calendar"], day)
        observed = module.observed_snapshot(prepared["real_bars"], manifest["symbol"], dates, cutoff,
                                            availability_cutoff=context.receipt_cutoff_at.isoformat())
        if observed.empty:
            return "outside_training_gate:no_observed_bars"
        # Same window as the vendored signed_map for a morning forecast.
        bounds = manifest["label_and_execution_sessions"]["afternoon"]
        history_date = dates[-2]
        ends = pd.DatetimeIndex(pd.to_datetime(observed["bar_end"], utc=True)).tz_convert(build.TIMEZONE)
        build.session_returns(
            pd.Series(observed["close"].to_numpy(dtype=float), index=ends),
            block_start=pd.Timestamp(f"{history_date} {bounds['entry']}", tz=build.TIMEZONE),
            history_end=pd.Timestamp(f"{history_date} {bounds['exit']}", tz=build.TIMEZONE),
            cutoff=cutoff, settings=build.Settings(**manifest["spectrogram"]))
    except Exception as error:  # noqa: BLE001 - includes the vendored InsufficientHistory
        if type(error).__name__ == "InsufficientHistory":
            return "outside_training_gate:" + str(error).replace(" ", "_")
        return "training_gate_check_unavailable:" + type(error).__name__
    return None


@dataclass(frozen=True)
class Task2ResNetResult(Task2Result):
    input_warning: str | None = None
    model_metadata: dict | None = None


@dataclass
class Task2MorningResNetAdapter(Task2MorningAdapter):
    def prepare(self, snapshot: InputSnapshot, release: RoundRelease) -> dict[str, Any]:
        prepared = super().prepare(snapshot, release)
        prepared.update(event_cutoff=snapshot.event_cutoff_at.isoformat(),
                        receipt_cutoff=snapshot.receipt_cutoff_at.isoformat())
        return prepared

    def predict(self, prepared: dict[str, Any], context: RoundSlot) -> Task2Result:
        import torch
        torch.set_num_threads(1)
        reason = None
        try:
            module = importlib.import_module('task2.session_cnn.predict_advanc_resnet50_shadow')
            result = module.predict(prepared['bars'], prepared['calendar'], date=prepared['day'],
                session='morning', as_of=datetime.now(THAI).isoformat(),
                event_cutoff=prepared['event_cutoff'], availability_cutoff=prepared['receipt_cutoff'],
                package=self.candidate_root / 'advanc_resnet50_shadow')
            if result['status'] == 'forecast':
                return Task2ResNetResult(result['decision'], result['score_up'],
                    _training_gate_warning(prepared, context),
                    {'actual_model': 'ADVANC_resnet50_close_to_close_ticket04',
                     'package_id': result['contract'], 'history_date': result['history_date'],
                     'event_cutoff': prepared['event_cutoff'], 'receipt_cutoff': prepared['receipt_cutoff']})
            reason = result.get('reason', 'no_signal')
        except (ImportError, OSError, ValueError, RuntimeError) as error:
            reason = type(error).__name__ + ': ' + str(error)[:300]
        fallback = super().predict(prepared, context)
        return Task2ResNetResult(fallback.label, fallback.probability_up,
            '; '.join(filter(None, ['ResNet unavailable; previous approved model used: ' + reason,
                                    getattr(fallback, 'input_warning', None)])),
            {'actual_model': 'task2-signed-stft-shadow-v1', 'fallback_reason': reason})


@dataclass
class Task2AfternoonAdapter:
    package: Path = BUNDLES / "task2_afternoon_v37_v40"

    def prepare(self, snapshot: InputSnapshot, _release: RoundRelease) -> dict[str, Any]:
        import pandas as pd
        module = importlib.import_module("src.live_fetcher.model_bundles.batch_e.task2_afternoon_v37_v40.predict")
        bars = _bar_frame(snapshot, include_imputed=False)
        _, external = _daily_frames(snapshot)
        for field in ("timestamp", "bar_end", "available_at"):
            bars[field] = pd.to_datetime(bars[field], utc=True).dt.tz_convert("Asia/Bangkok")
        names = {"^GSPC": "SP500", "^IXIC": "NASDAQCOM", "^VIX": "VIX"}
        markets = {}
        for source_symbol, name in names.items():
            selected = external.loc[external.symbol.eq(source_symbol)].copy()
            if not selected.empty:
                selected = selected.rename(columns={"trade_date": "observed_date"})
                selected["available_at"] = pd.to_datetime(selected["available_at"], utc=True).dt.tz_convert("Asia/Bangkok")
                markets[name] = selected
        symbol, day = snapshot.slot_identity[2], snapshot.slot_identity[1]
        if symbol == "KBANK" and any(name not in markets for name in ("SP500", "NASDAQCOM", "VIX")):
            raise SnapshotError("input_coverage_missing:public_history")
        if symbol == "ADVANC" and any(name not in markets for name in ("SP500", "NASDAQCOM")):
            raise SnapshotError("input_coverage_missing:public_history")
        return {"module": module, "bars": bars, "markets": markets, "calendar": pd.Series(_calendar_dates(date.fromisoformat(day), count=90)),
                "symbol": symbol, "day": day}

    def predict(self, prepared: dict[str, Any], context: RoundSlot) -> Task2Result:
        # Owner-approved on 2026-11-09: retain actual receipts and separate them
        # from event completion. All numerical transformations remain vendored.
        import numpy as np
        import pandas as pd
        import torch
        module, symbol = prepared["module"], prepared["symbol"]
        day = pd.Timestamp(prepared["day"])
        model = module.load_model(symbol, self.package)
        if day <= pd.Timestamp(model["train_end"]):
            raise ModelAdapterError("prediction date must follow final training")
        bars = prepared["bars"]
        bars = bars.loc[bars.bar_end.le(context.event_cutoff_at)]
        needed = [symbol] + (module.PEERS if symbol == "KBANK" else [])
        admitted = module.admit_bars(bars, day, needed, pd.Timestamp(context.receipt_cutoff_at))
        own = admitted.loc[admitted.symbol.eq(symbol)]
        if own.empty:
            raise SnapshotError("input_coverage_missing:task2_target_before_receipt_cutoff")
        x, mask = module.partial_signals(own)
        # The snapshot already admitted these rows. The package also uses this cutoff to decide which
        # US session counts as known, so a replay run later must not move it past the trade date.
        clock = min(pd.Timestamp(context.receipt_cutoff_at),
                    pd.Timestamp(datetime.combine(day.date(), time(23, 59), tzinfo=THAI)))
        markets = {name: frame.assign(available_at=frame["available_at"].clip(upper=clock))
                   for name, frame in prepared["markets"].items()}
        public, _ = module.market_features(markets, day,
            "market_close" if symbol == "ADVANC" else "conservative", clock, symbol == "KBANK")
        if symbol == "KBANK":
            peer = np.concatenate([module.peer_features(admitted.loc[admitted.symbol.eq(s)]) for s in module.PEERS])
            features = np.r_[peer, public]
        else:
            features = public
        torch.set_num_threads(2)
        probability = float(module.probability(model, x[None], mask[None], features[None])[0])
        return Task2Result("Up" if probability >= float(model["threshold"]) else "Not Up", probability)


@dataclass
class Task3V9Adapter:
    package: Path = BUNDLES / "task3_v9"

    def prepare(self, snapshot: InputSnapshot, _release: RoundRelease) -> dict[str, Any]:
        import pandas as pd
        # v9 training used the Pi M1 session-grid master, with previous-close
        # fills. Keep those rows explicitly marked through the unchanged builder.
        bars = _bar_frame(snapshot)
        daily, external = _daily_frames(snapshot)
        day, symbol = snapshot.slot_identity[1], snapshot.slot_identity[2]
        target = [r for r in snapshot.records if r.kind == "bars" and r.symbol == symbol]
        sources = {r.source for r in target}
        # Contract yahoo_with_mt5_history (2026-12-11) joins MT5 and Yahoo by whole
        # trade date; any other mix inside one day stays rejected.
        per_day = {}
        for r in target:
            per_day.setdefault(r.trade_date, set()).add(r.source)
        # Settrade and SET web fill only the delayed tail of a Yahoo day (source_merge).
        from ..market_data.source_merge import MEMBER_SOURCES, TAIL_SOURCES, YAHOO_SOURCE
        if len(sources) > 1 and (not sources <= MEMBER_SOURCES
                                 or any(len(day_sources) > 1 and not day_sources <= {YAHOO_SOURCE, *TAIL_SOURCES}
                                        for day_sources in per_day.values())):
            raise SnapshotError("task3_mixed_m1_volume_sources")
        if target and "pi_securities_mt5" in sources and len(per_day) < 21:
            raise SnapshotError("input_coverage_missing:mt5_target_21_trading_days")
        if snapshot.slot_identity[-1] == "afternoon" and not any(r.trade_date == day for r in target):
            raise SnapshotError("input_coverage_missing:task3_current_morning")
        yahoo = external.copy()
        yahoo["name"] = yahoo["symbol"].map(EXTERNAL_NAMES)
        prior_dates = yahoo.loc[yahoo.trade_date.lt(day)]
        if any(prior_dates.loc[prior_dates.symbol.eq(symbol)].empty for symbol in TASK3_EXTERNAL):
            raise SnapshotError("input_coverage_missing:task3_public_history")
        return {"bars": bars, "daily": daily, "yahoo": yahoo, "day": day, "symbol": symbol,
                "snapshot": snapshot,
                "xd_verified": any(r.source == "local_xd_evidence" and r.symbol == symbol
                    and r.reference_kind == "xd_ledger_complete" and r.trade_date == day
                    and dict(r.fields).get("complete_through_target") == 1.0
                    for r in snapshot.records),
                "xd_events": [r for r in snapshot.records if r.reference_kind == "xd_dividend"
                    and r.symbol == symbol]}

    def predict(self, prepared: dict[str, Any], context: RoundSlot) -> Task3Result:
        import pandas as pd
        live_module, model_module, feature_module = _load_task3_modules(self.package)
        live_module.CUTOFF.update({"morning": time(9, 20), "afternoon": time(12, 30)})
        with TemporaryDirectory(prefix="cn340-task3-v9-") as tmp:
            root = Path(tmp)
            prepared["daily"].to_csv(root / "daily.csv", index=False)
            bars = prepared["bars"].copy()
            if not bars.empty:
                bars["session"] = "afternoon"
                bar_end_time = pd.to_datetime(bars["bar_end"], utc=True).dt.tz_convert("Asia/Bangkok").dt.strftime("%H:%M")
                bars.loc[bar_end_time.le("12:30"), "session"] = "morning"
                bars.loc[bar_end_time.between("12:31", "14:00"), "session"] = "intermission"
                bars.loc[bar_end_time.gt("16:30"), "session"] = "closing_label"
            bars.to_csv(root / "bars_1m.csv", index=False)
            external = prepared["yahoo"]
            yahoo = external.rename(columns={"trade_date": "date"})[["name", "date", "open", "close"]]
            yahoo.to_csv(root / "yahoo.csv", index=False)
            pd.DataFrame(columns=("trade_date", "fut_1645", "fut_1655")).to_csv(root / "futures.csv", index=False)
            xd_rows = [{"symbol": record.symbol, "xd_date": record.trade_date,
                        "dividend_thb": dict(record.fields)["dividend_thb"],
                        "announce_datetime": record.event_start.isoformat()}
                       for record in prepared["xd_events"]]
            pd.DataFrame(xd_rows, columns=("symbol", "xd_date", "dividend_thb", "announce_datetime")).to_csv(
                root / "xd.csv", index=False)
            raw, days = live_module.raw_for(root, prepared["symbol"])
            day = date.fromisoformat(prepared["day"])
            days = [value for value in days if value < day] + [day]
            cutoff = datetime.combine(day, time(9, 20) if context.round == "morning" else time(12, 30), tzinfo=THAI)
            morning, afternoon = feature_module.build(feature_module.truncate(raw, pd.Timestamp(cutoff)), days)
            row = (morning if context.round == "morning" else afternoon).loc[day]
            used = {field for key, model in model_module.models().items()
                    if key.startswith(context.round + "/") for field in model["cols"]}
            fields = feature_module.MORNING if context.round == "morning" else feature_module.AFTERNOON
            features = {field: (None if pd.isna(row[field]) else float(row[field]))
                        for field in fields if field in used}
            anchors = ({"C_prev": row["C_prev"], "D": row["D"]}
                       if context.round == "morning" else {"P": row["P"]})
            anchors = {name: None if pd.isna(value) else float(value) for name, value in anchors.items()}
            if any(value is None for value in anchors.values()):
                raise SnapshotError("input_coverage_missing:task3_anchor")
            result = model_module.predict({"round": context.round, "symbol": prepared["symbol"],
                "date": prepared["day"], **anchors, "features": features})
        value = _set_tick_price(float(result["prediction"]))
        missing = []
        if not prepared["xd_verified"]:
            missing.append("XD ledger unverified (v9's locked feature builder uses its missing-ledger default)")
        same_day = set(prepared["yahoo"].loc[prepared["yahoo"].trade_date.eq(day.isoformat()), "symbol"])
        missing.extend(f"same-day {symbol} unavailable" for symbol in ("^N225", "^HSI") if symbol not in same_day)
        fallback = result.get("missing_for_primary", [])
        if fallback:
            missing.append(f"v9 {result['model']} fallback used; primary missing {', '.join(fallback)}")
        warning = "authorized_incomplete_inputs: " + "; ".join(missing) if missing else None
        metadata = _task3_model_metadata(self.package, result["model"], day, prepared["snapshot"],
            same_day, prepared["xd_verified"], prepared["xd_events"])
        # Keep the actual admitted anchor; future evaluation must not reconstruct it
        # from prices first received after this prediction's cutoff.
        if context.round == "afternoon" or prepared["xd_verified"]:
            metadata["baseline"] = {
                "definition": "no_change_tick_v1", "value": _set_tick_price(float(result["anchor"])),
                "anchor": float(result["anchor"]), "inputs": anchors,
                "round": context.round, "snapshot_id": prepared["snapshot"].snapshot_id,
                "event_cutoff_at": prepared["snapshot"].event_cutoff_at.isoformat(),
                "receipt_cutoff_at": prepared["snapshot"].receipt_cutoff_at.isoformat(),
            }
        return Task3Result(value, warning, metadata)


def _load_task3_modules(package: Path):
    cache = getattr(_load_task3_modules, "cache", None)
    if cache:
        return cache
    names = ("cn340_task3_v9_features", "cn340_task3_v9_predict", "cn340_task3_v9_live")
    feature_spec = importlib.util.spec_from_file_location(names[0], package / "v9_features.py")
    feature_module = importlib.util.module_from_spec(feature_spec)
    sys.modules[names[0]] = feature_module
    feature_spec.loader.exec_module(feature_module)
    predict_spec = importlib.util.spec_from_file_location(names[1], package / "predict.py")
    model_module = importlib.util.module_from_spec(predict_spec)
    sys.modules[names[1]] = model_module
    predict_spec.loader.exec_module(model_module)
    old_predict, old_features = sys.modules.get("predict"), sys.modules.get("v9_features")
    sys.modules["predict"], sys.modules["v9_features"] = model_module, feature_module
    try:
        live_spec = importlib.util.spec_from_file_location(names[2], package / "live.py")
        live_module = importlib.util.module_from_spec(live_spec)
        sys.modules[names[2]] = live_module
        live_spec.loader.exec_module(live_module)
    finally:
        if old_predict is None:
            sys.modules.pop("predict", None)
        else:
            sys.modules["predict"] = old_predict
        if old_features is None:
            sys.modules.pop("v9_features", None)
        else:
            sys.modules["v9_features"] = old_features
    cache = (live_module, model_module, feature_module)
    _load_task3_modules.cache = cache
    return cache


def build_batch_e_registry(policy: RoundPolicy | None = None, *, bundle_root: Path = BUNDLES) -> ReleaseRegistry:
    """Register only the four explicitly pinned handoffs, never legacy models."""
    from .prediction_schedule import load_round_policy

    policy = policy or load_round_policy()
    registry = ReleaseRegistry()
    for symbol in policy.symbols:
        registry.register("task2", "morning", symbol,
            release=_release(policy, "task2", "morning", symbol,
                             "task2-advanc-resnet50-central-v1" if symbol == "ADVANC" else "task2-signed-stft-shadow-v1",
                             _requirements("task2", "morning", symbol)),
            adapter=(Task2MorningResNetAdapter if symbol == "ADVANC" else Task2MorningAdapter)(
                bundle_root / "task2_cnn_morning/peer_src/task2/session_cnn/live_candidates"))
        registry.register("task2", "afternoon", symbol,
            release=_release(policy, "task2", "afternoon", symbol,
                             "task2-final-afternoon-advanc-v37-kbank-v40-v1.0.1",
                             _requirements("task2", "afternoon", symbol)),
            adapter=Task2AfternoonAdapter(bundle_root / "task2_afternoon_v37_v40"),
            reason="owner_approved_2026-11-09:event_1230_receipt_1250; pinned_features_and_weights")
        registry.register("task3", "morning", symbol,
            release=_release(policy, "task3", "morning", symbol,
                             "task3-v9.2-morning-huber-lite-2026-11-11",
                             _requirements("task3", "morning", symbol)),
            adapter=Task3V9Adapter(bundle_root / "task3_v9"))
        registry.register("task3", "afternoon", symbol,
            release=_release(policy, "task3", "afternoon", symbol, "task3-v9-prereg-2026-11-09",
                             _requirements("task3", "afternoon", symbol)),
            adapter=Task3V9Adapter(bundle_root / "task3_v9"))
    return registry
