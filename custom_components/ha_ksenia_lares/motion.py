"""Monotonic travel estimates. Never drive a motor from a timer."""

from dataclasses import dataclass
from math import ceil, floor


@dataclass
class Travel:
    up_seconds: float = 0
    down_seconds: float = 0
    position: float | None = None
    direction: int = 0
    started: float = 0

    def start(self, opening: bool, now: float) -> None:
        self.stop(now)
        duration = self.up_seconds if opening else self.down_seconds
        if not duration:
            self.position = None
            return
        self.direction = 1 if opening else -1
        self.started = now

    def estimate(self, now: float) -> float | None:
        if not self.direction:
            return self.position
        duration = self.up_seconds if self.direction == 1 else self.down_seconds
        elapsed = max(0, now - self.started)
        if elapsed >= duration:
            return 100 if self.direction == 1 else 0
        if self.position is None:
            return None
        return min(
            100, max(0, self.position + 100 * self.direction * elapsed / duration)
        )

    def stop(self, now: float) -> None:
        self.position = self.estimate(now)
        self.direction = 0

    def percent(self, now: float) -> int | None:
        value = self.estimate(now)
        if value is None:
            return None
        if value in (0, 100):
            return int(value)
        rounded = ceil(value) if self.direction < 0 else floor(value)
        return min(99, max(1, rounded))

    def tick(self, now: float) -> int | None:
        value = self.estimate(now)
        if value is None:
            return None
        if (value == 100 and self.direction == 1) or (
            value == 0 and self.direction == -1
        ):
            self.stop(now)
        return self.percent(now)

    def invalidate(self) -> None:
        self.position = None
        self.direction = 0
