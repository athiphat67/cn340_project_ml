"""F2 bank-peer features — registered fail-closed stubs (03a 5.9, 5.14)."""

from __future__ import annotations

from .registry import FeatureContext, FeatureValue, blocked_feature

BLOCK_REASON = "peer inputs I6/I7 (BBL/KTB) are not approved and pinned"


def f2_peer_ret_intraday(context: FeatureContext) -> FeatureValue:
    """Blocked until the registered peer inputs are immutable."""
    return blocked_feature("f2_peer_ret_intraday", BLOCK_REASON)


def f2_peer_dret_5d(context: FeatureContext) -> FeatureValue:
    """Blocked until the registered peer inputs are immutable."""
    return blocked_feature("f2_peer_dret_5d", BLOCK_REASON)


def f2_peer_dret_22d(context: FeatureContext) -> FeatureValue:
    """Blocked until the registered peer inputs are immutable."""
    return blocked_feature("f2_peer_dret_22d", BLOCK_REASON)


def f2_rel_ret_intraday(context: FeatureContext) -> FeatureValue:
    """Blocked until the registered peer inputs are immutable."""
    return blocked_feature("f2_rel_ret_intraday", BLOCK_REASON)


def f2_peer_disp(context: FeatureContext) -> FeatureValue:
    """Blocked until the registered peer inputs are immutable."""
    return blocked_feature("f2_peer_disp", BLOCK_REASON)


def f2_beta_60d(context: FeatureContext) -> FeatureValue:
    """Blocked until the registered peer inputs are immutable."""
    return blocked_feature("f2_beta_60d", BLOCK_REASON)


def f2_corr_60d(context: FeatureContext) -> FeatureValue:
    """Blocked until the registered peer inputs are immutable."""
    return blocked_feature("f2_corr_60d", BLOCK_REASON)


def f2_resid_intraday(context: FeatureContext) -> FeatureValue:
    """Blocked until the registered peer inputs are immutable."""
    return blocked_feature("f2_resid_intraday", BLOCK_REASON)
