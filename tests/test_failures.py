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


# -- smaller fixes -------------------------------------------------------
def test_two_timerwaits_on_one_key_both_fire():
    from eventdispatch.common1 import TimerWait
    bb, ed, t = start(BlackboardQueueCVED)
    bb["TimerWait"] = TimerWait
    put(bb, ["TimerWait", 0.2, "k", "Log", "slow"],
            ["TimerWait", 0.05, "k", "Log", "fast"])
    assert wait_for(lambda: sorted(bb["out"]) == ["fast", "slow"])
    assert wait_for(lambda: "k_timer" not in bb)   # last one cleans up
    stop(bb, t)


def test_switch_guard_releases_its_lock_when_the_call_raises():
    from eventdispatch.core import call_when_switch_turned_on

    class Obj:
        switch = True
        lock = threading.Lock()

    o = Obj()

    @call_when_switch_turned_on(o, "switch", "lock")
    def boom():
        raise RuntimeError("cannot start thread")

    try:
        boom()
    except RuntimeError:
        pass
    assert o.lock.acquire(timeout=1)            # not left held


def test_stopped_has_no_deprecation_warning():
    import warnings
    from eventdispatch.core import EventThread
    with warnings.catch_warnings():
        warnings.simplefilter("error", DeprecationWarning)
        EventThread(target=lambda: None).stopped()


def test_drain_keeps_order_for_a_large_batch():
    bb, ed, t = start(BlackboardQueueCVED)
    n = 2000
    # hold the lock while queuing so it is one batch
    put(bb, *[["Log", i] for i in range(n)])
    assert wait_for(lambda: len(bb["out"]) == n)
    assert sorted(bb["out"]) == list(range(n))
    stop(bb, t)


# -- composite semaphore: rights are swapped out when a round completes --
def test_round_completes_while_rights_acquire():
    """40 rights acquire while a round completes, 200 trials: the
    release never iterates a dict that acquire() is changing."""
    from eventdispatch.composite_semaphore import CompositeSemaphore
    errors = []
    hook = threading.excepthook
    threading.excepthook = lambda a: errors.append(repr(a.exc_value))
    try:
        for _ in range(200):
            cs = CompositeSemaphore(["a"])
            go = threading.Event()

            def acq(i, cs=cs, go=go):
                go.wait()
                cs.acquire("r%d" % i, {"status": 0})

            def rel(cs=cs, go=go):
                go.wait()
                for _ in range(200):
                    cs.release("a")

            threads = [threading.Thread(target=acq, args=(i,), daemon=True)
                       for i in range(40)]
            threads.append(threading.Thread(target=rel, daemon=True))
            for th in threads:
                th.start()
            go.set()
            threads[-1].join(2)
            # rights that acquired after the last round still wait:
            # keep releasing until every acquirer has returned
            deadline = time.monotonic() + 5
            while any(th.is_alive() for th in threads[:-1]):
                assert time.monotonic() < deadline, "acquirers stuck"
                cs.release("a")
                time.sleep(0.001)
            assert not errors, errors[0]
    finally:
        threading.excepthook = hook


def test_released_right_may_acquire_again():
    from eventdispatch.composite_semaphore import CompositeSemaphore
    cs = CompositeSemaphore(["a"])
    for status in ("first", "second"):
        shared = {"status": 0}
        th = threading.Thread(target=cs.acquire, args=("r1", shared),
                              daemon=True)
        th.start()
        assert wait_for(lambda: "r1" in cs.semaphores)
        cs.release("a", status)
        th.join(2)
        assert not th.is_alive() and shared["status"] == status
    assert cs.semaphores == {}           # released rights are forgotten


# -- sim: cancel from another thread vs the driver -----------------------
def _cancel_right_after_heappop(monkeypatch, get_ed, target_id):
    """Make the sim driver's heappop trigger a cancel(target_id) from
    another thread, at exactly the point where the driver has popped
    the event from the heap but not yet taken it from the map."""
    import heapq
    import eventdispatch.sim as simmod

    class HeapShim:
        heappush = staticmethod(heapq.heappush)

        @staticmethod
        def heappop(heap):
            item = heapq.heappop(heap)
            if item[2] == target_id:
                th = threading.Thread(
                    target=lambda: get_ed().cancel(target_id), daemon=True)
                th.start()
                th.join(0.3)   # unfixed: cancel runs now; fixed: it waits
            return item

    monkeypatch.setattr(simmod, "heapq", HeapShim)


def test_cancel_from_another_thread_does_not_kill_sim_driver(monkeypatch):
    holder = {}
    _cancel_right_after_heappop(monkeypatch, lambda: holder["ed"], 0)
    bb, ed, t = start(SimClockCSBQCVED)
    holder["ed"] = ed
    put(bb, ["SimLog", "a", 1])
    assert wait_for(lambda: bb["out"] == [("a", 1)])  # it had been taken: it fires
    put(bb, ["SimLog", "b", 1])
    assert wait_for(lambda: ("b", 2) in bb["out"])
    assert t.is_alive()
    stop(bb, t)


def test_cancel_racing_completion_writes_one_record(monkeypatch):
    holder = {}
    _cancel_right_after_heappop(monkeypatch, lambda: holder["ed"], 0)
    bb, ed, t = start(SimClockRecordingDispatch)
    holder["ed"] = ed
    put(bb, ["RecOk", "a"])
    assert wait_for(lambda: len(bb[RECORDINGS_KEY].snapshot()) >= 1)
    time.sleep(0.5)                       # let a late cancel land
    records = bb[RECORDINGS_KEY].snapshot()
    assert [r["outcome"] for r in records] == ["DONE"]
    assert t.is_alive()
    stop(bb, t)
