"""P0-05 stage timing: active / paused / unavailable, separately.

Effective time (``elapsed_ms`` everywhere else) is active time only.
User-paused time and unavailable time (page switched away, input locked,
face not operable) are accumulated in their own buckets and never counted
as effective time. Unavailable is an overlay: while unavailable, time is
attributed to ``unavailable`` regardless of the underlying active/paused
state, and pause/resume during unavailability takes effect when the stage
becomes available again.

Legacy records have no breakdown: their timing is ``unknown`` (all buckets
``None``), never reconstructed from the legacy total.
"""
from time import monotonic

BUCKETS = ("active_ms", "paused_ms", "unavailable_ms")


def unknown_timing():
    """Breakdown for a record that predates split timing (or lost its timer)."""
    return {"active_ms": None, "paused_ms": None, "unavailable_ms": None,
            "timing_status": "unknown"}


def normalize_timing(timing):
    """Validate a measured breakdown; return (active, paused, unavailable).

    ``None`` / unknown-status input returns ``None`` (no breakdown to store).
    Malformed measured values raise instead of being silently coerced.
    """
    if timing is None:
        return None
    if not isinstance(timing, dict):
        raise ValueError("计时分列必须是字典。")
    if timing.get("timing_status") == "unknown":
        return None
    values = []
    for bucket in BUCKETS:
        value = timing.get(bucket)
        if value is None:
            return None  # partial breakdown is unknown, not zero-filled
        if type(value) is not int or value < 0:
            raise ValueError(f"计时分列 {bucket} 必须是非负整数毫秒。")
        values.append(value)
    return tuple(values)


def row_timing(row, prefix=""):
    """Breakdown from a DB row/dict; NULL or missing columns stay unknown."""
    if row is None:
        return unknown_timing()
    keys = row.keys() if hasattr(row, "keys") else ()
    values = {}
    for bucket in BUCKETS:
        column = prefix + bucket
        values[bucket] = row[column] if column in keys else None
    if any(value is None for value in values.values()):
        return unknown_timing()
    return {**values, "timing_status": "measured"}


class StageTimer:
    """Monotonic timer for one presented stage.

    ``base`` seeds a previously measured breakdown (e.g. resumed attempt);
    without it the timer starts at zero active/paused/unavailable.
    """

    def __init__(self, clock=monotonic, base=None, pending=False):
        self._clock = clock
        seeded = normalize_timing(base)
        self._totals = dict(zip(BUCKETS, seeded or (0, 0, 0)))
        self._paused = False
        # Step 3/4: created-but-not-presented accrues nothing; contacted
        # but not operable (missing image) accrues unavailable only.
        self._pending = pending
        self._unavailable = False
        self._since = clock()
        self.paused_since = None  # monotonic stamp, for legacy panel checks

    @property
    def state(self):
        if self._pending:
            return "pending"
        if self._unavailable:
            return "unavailable"
        return "paused" if self._paused else "active"

    def _bucket(self):
        return {"active": "active_ms", "paused": "paused_ms",
                "unavailable": "unavailable_ms"}[self.state]

    def contact(self):
        """Face actually shown but not operable: unavailable from now."""
        if self._pending:
            self._pending = False
            self._unavailable = True
            self._since = self._clock()
        return self.state

    def begin(self):
        """Face shown and operable: active timing starts now (idempotent)."""
        if self._pending:
            self._pending = False
            self._since = self._clock()
        elif self._unavailable:
            self._settle()
            self._unavailable = False
        return self.state

    def _settle(self):
        if self._pending:
            self._since = self._clock()
            return
        now = self._clock()
        self._totals[self._bucket()] += max(0, int((now - self._since) * 1000))
        self._since = now

    def pause(self):
        if not self._paused:
            self._settle()
            self._paused = True
            self.paused_since = self._since
        return self.state

    def resume(self):
        if self._paused:
            self._settle()
            self._paused = False
            self.paused_since = None
        return self.state

    def mark_unavailable(self):
        if not self._unavailable:
            self._settle()
            self._unavailable = True
        return self.state

    def mark_available(self):
        if self._unavailable:
            self._settle()
            self._unavailable = False
        return self.state

    def snapshot(self):
        if self._pending:
            return unknown_timing()
        self._settle()
        return {**self._totals, "timing_status": "measured", "state": self.state}

    @property
    def elapsed_ms(self):
        """Effective (active-only) milliseconds so far."""
        return self.snapshot()["active_ms"]

    @property
    def paused_total_s(self):
        return self.snapshot()["paused_ms"] / 1000
