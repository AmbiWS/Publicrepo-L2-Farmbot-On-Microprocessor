from dataclasses import dataclass
from datetime import datetime


@dataclass(frozen=True)
class GameEvent:
    kind: str
    message: str
    timestamp: float
    stop: bool = False

    @property
    def text(self):
        return f"Display Color Utility · {datetime.fromtimestamp(self.timestamp).astimezone():%H:%M:%S}\n{self.message}"
