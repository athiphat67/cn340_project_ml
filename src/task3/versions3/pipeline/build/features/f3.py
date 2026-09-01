"""F3 wavelet features — registered fail-closed stubs (03a 5.10, 5.14)."""

from __future__ import annotations

from .registry import FeatureContext, FeatureValue, blocked_feature

BLOCK_REASON = "PyWavelets is not approved or version-pinned"


def f3_wav_a2_last(context: FeatureContext) -> FeatureValue:
    """Blocked until the wavelet dependency is approved and pinned."""
    return blocked_feature("f3_wav_a2_last", BLOCK_REASON)


def f3_wav_a2_slope(context: FeatureContext) -> FeatureValue:
    """Blocked until the wavelet dependency is approved and pinned."""
    return blocked_feature("f3_wav_a2_slope", BLOCK_REASON)


def f3_wav_re_d1(context: FeatureContext) -> FeatureValue:
    """Blocked until the wavelet dependency is approved and pinned."""
    return blocked_feature("f3_wav_re_d1", BLOCK_REASON)


def f3_wav_re_d2(context: FeatureContext) -> FeatureValue:
    """Blocked until the wavelet dependency is approved and pinned."""
    return blocked_feature("f3_wav_re_d2", BLOCK_REASON)


def f3_wav_d1_std(context: FeatureContext) -> FeatureValue:
    """Blocked until the wavelet dependency is approved and pinned."""
    return blocked_feature("f3_wav_d1_std", BLOCK_REASON)
