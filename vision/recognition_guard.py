"""Operational SETTLE is distinct from an individual trigger's animation."""
import math


class RecognitionGuard:
    def __init__(self, timeout=0.):
        if not math.isfinite(timeout) or timeout < 0:
            raise ValueError("Recognition timeout must be finite and nonnegative")
        self.timeout=timeout
        self.since=None
        self.state="READY"

    def update(self,state,now,enabled=True):
        uncertain=enabled and (not state.trigger_reference_valid or any(
            slot.occupied and slot.recognition in ("UNKNOWN","LEARNING") for slot in state.trigger_slots))
        if not uncertain:
            self.since=None
            self.state="READY"
        else:
            if self.since is None: self.since=now
            self.state="SETTLE" if now-self.since>=self.timeout else "UNKNOWN"
        return self.state
