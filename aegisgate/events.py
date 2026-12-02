"""Best-effort bounded telemetry. Observers never participate in authorization."""
import queue
import time
from contextvars import ContextVar

request_id = ContextVar("telemetry_request_id", default=None)
simulation_id = ContextVar("telemetry_simulation_id", default=None)


class EventSink:
    def __init__(self, capacity=256):
        self.queue = queue.Queue(maxsize=capacity)
        self.dropped = 0
        self.sequence = 0

    def emit(self, event):
        self.sequence += 1
        if simulation_id.get():
            event = {**event, "bank_run_id": event.get("run_id"), "run_id": simulation_id.get()}
        try:
            self.queue.put_nowait({"sequence": self.sequence, "occurred_at": time.time(), "request_id": request_id.get(), **event})
        except queue.Full:
            self.dropped += 1

    def drain(self):
        result = []
        while True:
            try:
                result.append(self.queue.get_nowait())
            except queue.Empty:
                return result


def emit(sink, **event):
    if sink is not None:
        try:
            sink.emit(event)
        except Exception:
            # Loss of telemetry cannot change a security decision.
            return
