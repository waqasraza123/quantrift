from dataclasses import dataclass, field
from datetime import datetime


@dataclass
class ObservationSampler:
    policy: str
    seen_events: set[tuple[str, str]] = field(default_factory=set)
    last_end: dict[str, datetime] = field(default_factory=dict)

    def select(
        self, series: str, event_ids: list[str], observed_at: datetime, outcome_end: datetime
    ) -> tuple[bool, str | None, bool]:
        identities = {(series, event) for event in event_ids}
        previous = self.last_end.get(series)
        overlap = previous is not None and observed_at < previous
        if identities and identities.issubset(self.seen_events):
            return False, "duplicate_logical_event", overlap
        self.seen_events.update(identities)
        if overlap and self.policy == "non_overlapping":
            return False, "overlapping_horizon", True
        self.last_end[series] = max(previous, outcome_end) if previous else outcome_end
        return True, None, overlap
