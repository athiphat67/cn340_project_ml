"""Trading-minute clock (FEATURES.md §3.1, FR-01..FR-05).

Every intraday lookback is counted in trading minutes taken from the approved
session schedule, never in rows: a missing bar must not shift a horizon. The
anchor is the origin bar_end ``theta`` (FR-02), an endpoint with no bar is
MISSING rather than the nearest bar (FR-03), and no return ever crosses the
midday break (FR-05).
"""

from __future__ import annotations

from dataclasses import dataclass

#: Reason codes raised here (FEATURES.md §3.2).
WINDOW_UNDERFLOW = "WINDOW_UNDERFLOW"
MISSING_ENDPOINT = "MISSING_ENDPOINT"

GRID_STEP = 10  # trading minutes (FR-04)


@dataclass(frozen=True)
class SessionClock:
    """The approved core session as minutes of the day, by ``bar_end`` label.

    ``segments`` are inclusive ranges in the order they trade. ``cutoff_minute``
    is the last minute a bar may carry and still be an origin candidate.
    """

    segments: tuple[tuple[int, int], ...]
    cutoff_minute: int

    @classmethod
    def from_schedule(cls, core: tuple[tuple[int, int], ...], cutoff_minute: int) -> "SessionClock":
        return cls(segments=tuple(sorted(core)), cutoff_minute=cutoff_minute)

    @property
    def minutes(self) -> tuple[int, ...]:
        """``M_t``: every scheduled core minute at or before the cutoff, oldest first."""
        out: list[int] = []
        for start, end in self.segments:
            out.extend(minute for minute in range(start, end + 1) if minute <= self.cutoff_minute)
        return tuple(out)

    @property
    def scheduled_count(self) -> int:
        return len(self.minutes)

    def segment_of(self, minute: int) -> int | None:
        for index, (start, end) in enumerate(self.segments):
            if start <= minute <= end:
                return index
        return None

    def index_of(self, minute: int) -> int | None:
        try:
            return self.minutes.index(minute)
        except ValueError:
            return None

    def at(self, theta: int, k: int) -> int | None:
        """``at(k)`` — the minute k trading minutes before the anchor.

        ``None`` means WINDOW_UNDERFLOW. A negative index must never wrap to the
        tail of the array (FR-03, T-13).
        """
        anchor = self.index_of(theta)
        if anchor is None:
            return None
        position = anchor - k
        if position < 0:
            return None
        return self.minutes[position]

    def window_minutes(self, theta: int, k: int) -> tuple[int, ...] | None:
        """Every scheduled minute in ``[at(k), theta]``; ``None`` on underflow."""
        anchor = self.index_of(theta)
        if anchor is None or anchor - k < 0:
            return None
        return self.minutes[anchor - k: anchor + 1]

    def grid_endpoints(self, theta: int) -> tuple[tuple[int, ...], ...]:
        """Endpoints of the 10-tm grid, per segment, oldest first (FEATURES.md §3.3).

        The segment holding the anchor is walked back from ``theta``; earlier
        segments are walked back from their own last trading minute, which is
        what the spec anchors the morning to on a normal day. Later segments
        contribute nothing, so an origin inside the morning cannot reach into
        the afternoon.
        """
        anchor_segment = self.segment_of(theta)
        if anchor_segment is None:
            return ()
        out: list[tuple[int, ...]] = []
        for index, (start, end) in enumerate(self.segments):
            if index > anchor_segment:
                continue
            last = theta if index == anchor_segment else min(end, self.cutoff_minute)
            if last < start:
                continue
            points = tuple(range(last, start - 1, -GRID_STEP))[::-1]
            if len(points) >= 2:
                out.append(points)
        return tuple(out)

    def grid_pairs(self, theta: int) -> tuple[tuple[int, int], ...]:
        """Consecutive endpoint pairs inside one segment — the support of ``G^(10)``."""
        return tuple(
            (points[i - 1], points[i])
            for points in self.grid_endpoints(theta)
            for i in range(1, len(points))
        )
