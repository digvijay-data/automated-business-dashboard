from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from datetime import date
from typing import Any


@dataclass
class ExtractResult:
    source: str
    start: date
    end: date
    pages: list[Any] = field(default_factory=list)
    api_calls: int = 0

    @property
    def record_count(self) -> int:
        from bizpulse.transform import count_records

        return count_records(self.source, self.pages)


class Connector(ABC):
    """Pulls one source for an inclusive date range (business-local dates)."""

    source: str

    @abstractmethod
    def extract(self, start: date, end: date) -> ExtractResult: ...
