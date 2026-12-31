"""Daily quota ledger for the two YouTube Data API buckets.

search.list has its own bucket of 100 calls a day. Everything else we use (channels, videos,
playlistItems, channelSections, commentThreads) shares 10,000 units a day at 1 unit per call.
Both reset at midnight Pacific.
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import datetime
from enum import StrEnum

from sqlalchemy import select
from sqlalchemy.dialects.sqlite import insert

from ..core.activity import record
from ..core.clock import iso, next_pacific_midnight, pacific_day, utcnow
from ..core.events import emit
from ..db.models import QuotaUsage
from ..db.session import Database

WARN_RATIO = 0.9


class Bucket(StrEnum):
    SEARCH = "search"
    GENERAL = "general"


class QuotaExhausted(RuntimeError):
    def __init__(self, bucket: Bucket) -> None:
        self.bucket = bucket
        self.resets_at = next_pacific_midnight()
        super().__init__(f"YouTube {bucket.value} quota is used up until {self.resets_at:%Y-%m-%d %H:%M} UTC")


class QuotaTracker:
    def __init__(
        self,
        db: Database,
        workspace_id: int,
        search_limit: int,
        general_limit: int,
        clock: Callable[[], datetime] = utcnow,
    ) -> None:
        self.db, self.workspace_id, self.clock = db, workspace_id, clock
        self.limits = {Bucket.SEARCH: search_limit, Bucket.GENERAL: general_limit}

    def _key(self, bucket: Bucket) -> dict:
        return {"workspace_id": self.workspace_id, "day": pacific_day(self.clock()), "bucket": bucket.value}

    def _row(self, s, bucket: Bucket) -> QuotaUsage:
        return s.scalars(select(QuotaUsage).filter_by(**self._key(bucket))).one()

    def spend(self, bucket: Bucket, units: int = 1) -> None:
        """Reserve units before the request goes out. Atomic, so parallel callers cannot overspend."""
        limit = self.limits[bucket]
        if units > limit:
            raise QuotaExhausted(bucket)
        with self.db.session() as s:
            result = s.execute(
                insert(QuotaUsage)
                .values(**self._key(bucket), used=units, warned=False)
                .on_conflict_do_update(
                    index_elements=["workspace_id", "day", "bucket"],
                    set_={"used": QuotaUsage.used + units},
                    where=(QuotaUsage.used + units <= limit) & QuotaUsage.exhausted_at.is_(None),
                )
            )
            if result.rowcount == 0:
                raise QuotaExhausted(bucket)
            row = self._row(s, bucket)
            if not row.warned and row.used >= limit * WARN_RATIO:
                row.warned = True
                record(
                    s,
                    self.workspace_id,
                    "quota",
                    f"YouTube {bucket.value} quota is at {row.used:,} of {limit:,}",
                    level="warning",
                )
                emit(s, self.workspace_id, "quota.warning", {"bucket": bucket.value, "used": row.used, "limit": limit})
            s.flush()
            emit(s, self.workspace_id, "quota", self._snapshot(s))

    def mark_exhausted(self, bucket: Bucket) -> None:
        """Google said quotaExceeded: trust it over our own count for the rest of the day."""
        with self.db.session() as s:
            now = self.clock()
            s.execute(
                insert(QuotaUsage)
                .values(**self._key(bucket), used=0, warned=True, exhausted_at=now)
                .on_conflict_do_update(
                    index_elements=["workspace_id", "day", "bucket"],
                    set_={"exhausted_at": now, "warned": True},
                )
            )
            s.flush()
            emit(s, self.workspace_id, "quota", self._snapshot(s))

    def _snapshot(self, s) -> dict:
        rows = {
            r.bucket: r
            for r in s.scalars(
                select(QuotaUsage).filter_by(workspace_id=self.workspace_id, day=pacific_day(self.clock()))
            )
        }
        buckets = {}
        for bucket, limit in self.limits.items():
            row = rows.get(bucket.value)
            buckets[bucket.value] = {
                "used": row.used if row else 0,
                "limit": limit,
                "exhausted": bool(row and (row.exhausted_at or row.used >= limit)),
            }
        return {**buckets, "resets_at": iso(next_pacific_midnight(self.clock()))}

    def snapshot(self) -> dict:
        with self.db.session() as s:
            return self._snapshot(s)
