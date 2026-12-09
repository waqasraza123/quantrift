import time
from collections import OrderedDict
from dataclasses import dataclass
from decimal import Decimal
from threading import RLock

Series = tuple[Decimal | None, ...]


@dataclass(frozen=True)
class Bundle:
    outputs: tuple[tuple[str, Series], ...]

    def get(self, name: str = "value") -> Series:
        return next(values for key, values in self.outputs if key == name)

    @property
    def byte_cost(self) -> int:
        return 256 + sum(len(values) * 112 for _, values in self.outputs)


class CalculationCache:
    def __init__(self, max_entries: int, max_bytes: int, ttl_seconds: int) -> None:
        self.max_entries, self.max_bytes, self.ttl_seconds = max_entries, max_bytes, ttl_seconds
        self.entries: OrderedDict[str, tuple[float, Bundle]] = OrderedDict()
        self.bytes = 0
        self.lock = RLock()

    def get(self, key: str) -> Bundle | None:
        with self.lock:
            row = self.entries.get(key)
            if row is None:
                return None
            if row[0] <= time.monotonic():
                self.entries.pop(key)
                self.bytes -= row[1].byte_cost
                return None
            self.entries.move_to_end(key)
            return row[1]

    def put(self, key: str, value: Bundle) -> None:
        if value.byte_cost > self.max_bytes:
            return
        with self.lock:
            existing = self.entries.pop(key, None)
            if existing:
                self.bytes -= existing[1].byte_cost
            self.entries[key] = time.monotonic() + self.ttl_seconds, value
            self.bytes += value.byte_cost
            while len(self.entries) > self.max_entries or self.bytes > self.max_bytes:
                _, (_, removed) = self.entries.popitem(last=False)
                self.bytes -= removed.byte_cost

    def clear(self) -> None:
        with self.lock:
            self.entries.clear()
            self.bytes = 0
