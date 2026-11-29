"""Tests for how dispatches handle events that fail.

- A failed dispatch still releases its event (it leaves the thread
  registry, its id is released); finish is not called.
- An error in finish (or in run_outcome) is logged and does not stop
  the dispatch.
- Cancelling an id that is not pending does nothing.

Run: python3 -m pytest tests/
"""
import threading
import time

from eventdispatch.common1 import BlackboardQueueCVED, CommonEvent
from eventdispatch.core import Blackboard, EventDispatch
from eventdispatch.recording import (
    RECORDINGS_KEY, RecordingEvent, SimClockRecordingDispatch,
    WallClockRecordingDispatch)
from eventdispatch.sim import SimClockCSBQCVED, SimEvent


# -- events -------------------------------------------------------------
class Log(CommonEvent):
    def dispatch(self, ed, tag):
        pass

    def finish(self, ed, tag):
        self.blackboard["out"].append(tag)


class DispatchFails(CommonEvent):
    def dispatch(self, ed, tag):
        raise RuntimeError("dispatch failed (expected)")

    def finish(self, ed, tag):
        self.blackboard["out"].append("finish ran: " + tag)


class FinishFails(CommonEvent):
    def dispatch(self, ed, tag):
        pass

    def finish(self, ed, tag):
        raise RuntimeError("finish failed (expected)")


class SimLog(SimEvent):
    def dispatch(self, ed, tag, d):
        return d

    def finish(self, ed, tag, d):
        self.blackboard["out"].append((tag, ed.now))


class SimFinishFails(SimEvent):
    def dispatch(self, ed, tag, d):
        return d

    def finish(self, ed, tag, d):
        raise RuntimeError("finish failed (expected)")


class RecOk(RecordingEvent):
    def dispatch(self, ed, tag):
        return 1

    def run_outcome(self, ed, tag):
        return "DONE"


class RecFails(RecordingEvent):
    def dispatch(self, ed, tag):
        return 1

    def run_outcome(self, ed, tag):
        raise RuntimeError("run_outcome failed (expected)")


EVENTS = [Log, DispatchFails, FinishFails, SimLog, SimFinishFails,
          RecOk, RecFails]


# -- harness ------------------------------------------------------------
def start(cls):
    bb = Blackboard()
    bb["out"] = []
    for e in EVENTS:
        bb[e.__name__] = e
    ed = cls(bb, "q")
    t = threading.Thread(target=ed.run, args=(bb, "q", None, None),
                         daemon=True)
    t.start()
    return bb, ed, t


def put(bb, *items):
    with bb["q_cv"]:
        bb["q_queue"].extend([list(i) for i in items])
        bb["q_cv"].notify(1)


def wait_for(pred, timeout=5.0):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if pred():
            return True
        time.sleep(0.01)
    return False


def stop(bb, t):
    bb["q_hb"] = False
    with bb["q_cv"]:
        bb["q_cv"].notify_all()
    t.join(2.0)


# -- a failed dispatch still releases its event --------------------------
def test_failed_dispatch_releases_event():
    bb, ed, t = start(BlackboardQueueCVED)
    put(bb, ["DispatchFails", "a"], ["Log", "b"])
    assert wait_for(lambda: bb["out"] == ["b"])
    assert wait_for(lambda: len(ed.thread_registry) == 0)
    assert bb["out"] == ["b"]                # finish never ran for "a"
    stop(bb, t)


def test_failed_dispatch_returns_id_to_core_pool():
    ed = EventDispatch()
    bb = Blackboard()
    bb["out"] = []
    first = ed.reserve_event_id()
    ev = DispatchFails(first, bb)
    ed.dispatch(ev, "a")
    assert wait_for(lambda: len(ed.thread_registry) == 0)
    assert ed.reserve_event_id() == first     # the id came back


# -- an error in finish does not stop the dispatch -----------------------
def test_finish_error_does_not_stop_queue_dispatch():
    bb, ed, t = start(BlackboardQueueCVED)
    put(bb, ["FinishFails", "a"])
    assert wait_for(lambda: len(ed.thread_registry) == 0)
    put(bb, ["Log", "b"])
    assert wait_for(lambda: bb["out"] == ["b"])
    assert t.is_alive()
    stop(bb, t)


def test_finish_error_does_not_stop_sim_driver():
    bb, ed, t = start(SimClockCSBQCVED)
    put(bb, ["SimFinishFails", "a", 1], ["SimLog", "b", 2])
    assert wait_for(lambda: bb["out"] == [("b", 2)])
    assert t.is_alive()
    assert not ed.has_pending
    stop(bb, t)


def test_run_outcome_error_on_sim_clock_writes_no_record():
    bb, ed, t = start(SimClockRecordingDispatch)
    put(bb, ["RecFails", "a"], ["RecOk", "b"], ["SimLog", "c", 2])
    assert wait_for(lambda: bb["out"] == [("c", 2)])
    records = bb[RECORDINGS_KEY].snapshot()
    assert [r["args"] for r in records] == [["b"]]
    assert t.is_alive()
    stop(bb, t)


def test_run_outcome_error_on_wall_clock_writes_no_record():
    bb, ed, t = start(WallClockRecordingDispatch)
    put(bb, ["RecFails", "a"], ["RecOk", "b"])
    assert wait_for(lambda: len(bb[RECORDINGS_KEY].snapshot()) == 1)
    assert wait_for(lambda: len(ed.thread_registry) == 0)
    assert bb[RECORDINGS_KEY].snapshot()[0]["args"] == ["b"]
    assert ed._live == {}                     # the failed event is not live
    stop(bb, t)


# -- cancelling an id that is not pending does nothing --------------------
def test_cancel_of_finished_id_is_a_noop():
    bb, ed, t = start(SimClockCSBQCVED)
    put(bb, ["SimLog", "a", 1])
    assert wait_for(lambda: bb["out"] == [("a", 1)])
    ed.cancel(0)                              # id 0 has finished
    ed.cancel(12345)                          # never used
    assert ed._cancelled == set()
    ed.event_id_max = 0                       # force the 30000 wrap
    put(bb, ["SimLog", "b", 1])               # gets id 0 again
    assert wait_for(lambda: ("b", 2) in bb["out"])
    stop(bb, t)


def test_cancel_of_pending_id_still_cancels():
    # a pending id is still cancelled (end to end: the conformance
    # scenario sim/cancel); here, the bookkeeping
    ed = SimClockCSBQCVED(Blackboard(), "z")
    ed._pending_map[7] = ("event", ())
    ed.cancel(7)
    assert 7 in ed._cancelled and 7 not in ed._pending_map
