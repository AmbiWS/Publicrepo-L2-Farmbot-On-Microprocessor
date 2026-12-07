from dataclasses import dataclass
from enum import Enum


class EventKind(str, Enum):
    CAMERA = "camera"
    MOVE = "move"
    GROUND_CLICK = "ground_click"
    ADHD_STRAFE = "adhd_strafe"


@dataclass(frozen=True)
class CameraTurn:
    """Camera request; the handler generates movement parameters when executed."""
    label: str = ""
    kind: EventKind = EventKind.CAMERA

    def __post_init__(self):
        if self.kind != EventKind.CAMERA or not isinstance(self.label, str):
            raise ValueError("Invalid camera event request")


@dataclass(frozen=True)
class CursorMove:
    label: str = ""
    kind: EventKind = EventKind.MOVE


@dataclass(frozen=True)
class GroundClick:
    label: str = ""
    kind: EventKind = EventKind.GROUND_CLICK


@dataclass(frozen=True)
class AdhdStrafe:
    label: str = ""
    kind: EventKind = EventKind.ADHD_STRAFE
