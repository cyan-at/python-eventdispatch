# Classes

## The trunk

The dispatch classes form one chain. Each adds one capability, and each
is a public base: build your own dispatch by subclassing the level that
has what you need and overriding its hooks, never by rewriting `run()`.

| Class | Extends | Adds |
|---|---|---|
| `EventDispatch` | | dispatch / finish, event ids, the dispatch switch |
| `BlackboardQueueCVED` | `EventDispatch` | the blackboard queue and the drain loop |
| `CSBQCVED` | `BlackboardQueueCVED` | CSWait / CSRelease and the CS gate |
| `SimClockCSBQCVED` | `CSBQCVED` | the simulated clock |
| `SimClockRecordingDispatch` | `SimClockCSBQCVED` | records, on the sim clock |
| `WallClockRecordingDispatch` | `CSBQCVED` | records, on the wall clock |

Each cycle of `run()` calls: `idle()` (wait while true), `prior_cb()`
(returning `False` closes the gate for this cycle), then `drain()`
(each item through `do_dispatch()`) and `post_cb()` if the gate is
open, then `after_drain(gate_open)`. The sim clock adds `step_world()`.
Every other language's eventdispatch has the same levels under the same
names ([spec: trunk](https://github.com/pontlabsai/eventdispatch-spec/blob/main/spec/trunk.md)).

## Actors

'Actors' is a generic term for system threads/processes/components performing *continuous-time* activities. Components with some internal 'while' loop, some physical transducer, or UI process.

They produce and consume events via some inter-process-communication (IPC) carrier (ROS, TCP, UDP, shared memory, etc.)

## Blackboard

Define `Event` subclasses as `<Event name>`:`Event type` pairs in this dictionary

```python
class Blackboard(dict):
	'''
	a dict with per-key condition variables
	'''
 	def __setitem__(self, key, value):
 		'''
 		vanilla, plus: if the key has a registered cv set,
 		append the value to its queue and notify its waiters
 		'''

    def register_payload(self, payload, match_target = None):
        '''
        rent a cv set for payload (recycled from the pool, or new)
        '''

    def release_cv(self, key):
        '''
        return key's cv set to the pool
        '''
```

## EventThread

```python
class EventThread(threading.Thread):
    '''
    a thread, with callback, oneshot, delay, terminate additions
    '''
    def __init__(self,
        callback = None,
        oneshot = True,
        delay_secs = None,
        *args, **kwargs):
        '''
        a thread, with callback, oneshot, delay, terminate additions
        '''

    def terminate(self):
        '''
        cooperative support
        '''

    def stopped(self):
        '''
        cooperative support
        '''

    def run(self):
        '''
        a wrapper around base class's run
        '''
```

## Event

```python
class Event(object):
    '''
    an interface / abstract-base-class
    child classes must override deserialize, dispatch, and finish
    '''

    def __init__(self, event_id, *args, **kwargs):
        '''
        constructor
        '''

    def get_id(self):
        '''
        every event has an id, internal to this dispatch instance
        '''

    @staticmethod
    def deserialize(ed, blackboard, *args, **kwargs):
        '''
        MUST override: turn a serialized form into
        (constructor_args, dispatch_args); involves no instance
        '''

    def dispatch(self, event_dispatch, *args, **kwargs):
        '''
        MUST override: the work itself; runs in its own thread.
        Do risky / uncertain stuff here.
        '''

    def finish(self, event_dispatch, *args, **kwargs):
        '''
        MUST override: called when dispatch's thread returns.
        Deal with the outcomes here; only the event decides
        what is dispatched next.
        '''
```

## EventDispatch

```python
class EventDispatch(object):
    '''
    dispatch(event) spawns an EventThread running event.dispatch;
    when that thread returns, dispatch_finish calls event.finish
    and releases the event id. dispatch is guarded by a switch:
    an event can set it off to stop all further dispatching.
    '''
    def __init__(self, blackboard = None : dict, ed_id = None : str):
        '''
        constructor
        '''

    def reserve_event_id(self):
        '''
        an id unique within this dispatch instance; recycled
        '''

    def release_event_id(self, event_id):
        '''
        return event_id to the pool
        '''

    def dispatch(self, event, *args, **kwargs):
        '''
        CORE function 1: spawn a thread with a constructed event
        (guarded by the dispatch switch)
        '''

    def dispatch_finish(self, event, *args, **kwargs):
        '''
        CORE function 2: call an event's finish method
        and hygiene
        '''
```

## BlackboardQueueCVED

This lives outside the `core` in `common1`, but provides a component you can add in your python program.

0. Define your `Event`s, `Actor`s classes
1. Create `Blackboard` instance(s)
2. Populate the `Blackboard` with `Event` declarations (name : type pairs)
3. Create `BlackboardQueueCVED` instance(s) with their individual `name` strings
4. Stand up their `run` targets as threads, stand up your `Actor`s
5. Best practice (thread hygiene): on program shutdown, notify the `BlackboardQueueCVED` cvs and join their `run` threads

Please see <a href="https://github.com/pontlabsai/python-eventdispatch/blob/main/eventdispatch/example_core.py" target="_blank">example_core</a> program for reference

```python
class BlackboardQueueCVED(EventDispatch):
    def __init__(self, blackboard, name):
        '''
        constructor
        '''

    def prior_cb(self, blackboard):
        '''
        before draining any events in the queue, call this

        override this in CSBQCVED, for your use case
        '''

    def post_cb(self, blackboard):
        '''
        after draining all events in the queue, call this
        '''

    def register_blackboard_assets(self, blackboard, name):
        '''
        populate a blackboard with this dispatch's supporting data
        heartbeat
        mutex
        queue
        condition variable
        etc.
        '''

    def log(self, msg, params = None):
        '''
        supporting log function
        '''

    def reserve_event_id(self):
        '''
        return a event_id for a new event, override
        '''

    def release_event_id(self, event_id):
        '''
        free event_id
        override your use case
        '''

    def do_dispatch(self, blackboard, serialized_class_args):
        '''
        stubbed out to support CSBQCVED

        avoid overriding this

        deserialize one queue item and dispatch it;
        True on success, False (logged) on any failure
        '''

    def run(self, blackboard, # expected, dict
        prefix, # expected, str
        empty_cv_name = None, # expected, str
        debug_color = None):
        '''
        main thread target
        the empty_cv_name, if given, will be notified
        whenever the queue is drained

        to 'dispatch' an event
        0. make sure the 'EventName' : EventClass is a pair in the Blackboard
        1. append ['EventName', 'arg1', arg2...] on this Dispatch's queue
        2. notify the dispatch's cv
        '''
``` 

## CompositeSemaphore

While a n-semaphore doesn't maintain distinction of what 'release's it, this class distinguishes between `left` signals

In addition, this class supports *multiple simultaneous* Events `acquire`ing it. And when they can finally acquire, they have metadata in `mutable_shared` in case that acquire was unblocked from various left activity (success, failure, timeout, etc.)

Please see <a href="https://github.com/pontlabsai/python-eventdispatch/blob/main/eventdispatch/composite_semaphore.py" target="_blank">composite_semaphore</a> program for reference

```python
class CompositeSemaphore(object):
    '''
    a thread-safe semaphore with named lefts and many rights:
    when every left key has been ticked in a round, all waiting
    rights are released and the round resets
    '''
    def add_left(self, k)
        # add a key to the left set (between rounds)

    def clear_left(self, k)
        # remove a key from the left set (between rounds)

    def wraparound_idempotent_increment(
        self, k, identifier=None)

    def release(self, k, identifier=None)
        # tick k down; the last tick of the round releases all rights

    def acquire(self, identifier, mutable_shared)
        # block until a full round of lefts releases this right
``` 

## CSWait

This Event subclass bookkeeps, in a `cs_set`, `cs_registry` and finds or constructs a `CompositeSemaphore`, and acquires on it. Its `finish` enqueues the pending Event onto the dispatch queue; it never dispatches it directly.

It also exposes some callbacks to override for your usecase

```python
class CSWait(CommonEvent):
    def prior_cb(self, args)
        '''
        override for your use case
        '''

    def get_pending(self, args)
        '''
        override for your use case
        '''

    def post_cb(self, args)
        '''
        override for your use case
        '''

    @staticmethod
    def parse_lefts(s)

    def dispatch(self, event_dispatch, *args, **kwargs)

    def cleanup(self)

    def finish(self, event_dispatch, *args, **kwargs)
``` 

## CSRelease

This Event subclass bookkeeps, finds any `CompositeSemaphore`s in `cs_registry` and releases on them. The release happens entirely in `dispatch`; `finish` is a noop.

It also exposes some callbacks to override for your usecase

```python
class CSRelease(CommonEvent):
    def get_release_status(self, args)
        '''
        override for your use case
        '''

    def prior_cb(self, args)
        '''
        override for your use case
        '''

    def dispatch(self, event_dispatch, *args, **kwargs)

    def finish(self, event_dispatch, *args, **kwargs)
``` 

## CSBQCVED

The core part of this class are the `register_blackboard_assets` and `prior_cb` functions. It is recommended you do NOT override these

* `register_blackboard_assets`
    - This function adds things to the blackboard that the CS* mechanism needs

* `prior_cb`
    - Of all the event batches flowing through this Dispatch, it treats `CSWait`s above the rest.
    - It makes sure `CSWait`s are dispatched and their `CompositeSemaphores` are in place before all other events are dispatched

```python
class CSBQCVED(BlackboardQueueCVED):

    def register_blackboard_assets(self, blackboard, name)

    def prior_cb(self, blackboard)
        '''
        avoid overriding this

        CSWaits dispatch first; the rest of the queue waits
        until every expected CSWait has registered
        '''

    def post_cb(self, blackboard)
        '''
        override for your use case
        '''
``` 
## SimEvent

This lives in the `sim` module: the `Event` base class for simulated-clock systems. Its clock stamps and helpers (`started_at`, `quoted_duration`, `now()`, `elapsed()`, `progress()`) come from `ClockedEvent` (`common1`), which it shares with its sibling `RecordingEvent` (`recording`). It still has just `dispatch` and `finish`, with different jobs than in wall-clock systems:

* `dispatch` *quotes a duration* -- scheduling only: no outcome sampling, no mutation.
* `finish` *is the completion step* -- it runs the outcome model at completion time, against fresh state.

The base stamps `started_at` / `quoted_duration` at dispatch time, and exposes the dispatch clock through the `now()` member function, so the same Event interface is implemented against every simulator (MuJoCo, PyBullet, handwritten, ...). A cancelled event never reaches `finish`: it never mutates state.

```python
class SimEvent(ClockedEvent):
    started_at       # stamped by the dispatch at quote time
    quoted_duration  # the duration this event's dispatch returned

    def now(self):
        '''
        current simulated time, read from the running dispatch
        '''

    def elapsed(self):
        '''
        simulated time since this event was dispatched
        '''

    def progress(self):
        '''
        elapsed fraction of the quoted duration
        '''

    def dispatch(self, ed, *args, **kwargs):
        '''
        MUST override: quote the duration and return it
        '''

    def finish(self, ed, *args, **kwargs):
        '''
        MUST override: the completion step -- run the outcome
        model, apply effects, emit the release signal
        '''
```

## SimClockCSBQCVED

This lives in the `sim` module: a `CSBQCVED` driven by a *simulated clock* instead of wall-clock threads. It sits above whatever computes the physics, stepped explicitly: the dispatch owns event time, the engine owns world state.

* `do_dispatch` is the only dispatch behavior replaced: deserialize / construct as the base, then the event's `dispatch` is called synchronously for its duration quote and the completion is scheduled on the clock. No `EventThread` is spawned.
* `run` is the only other override: an advance driver in the same `Thread(target=ed.run)` slot. It pumps drain cycles (`prior_cb` / `do_dispatch` / `post_cb`, untouched -- the CS* semantics carry into sim time), fires the soonest completion through the library's `dispatch_finish`, and parks on the queue condition variable only at true idle (queue and completion heap both empty). It is self-sufficient: no external pump.
* Deterministic and faster than real time: the driver is the only thread touching the clock, the heap, or event execution, so operation order is duration order, never scheduler order.
* `prior_cb` / `post_cb` run inside every drain cycle; `post_cb` is inherited untouched. `prior_cb` is overridden in one respect: where the base *blocks* until every expected CSWait registers, this one *returns the gate* (True / False) and `run()` breaks the drain cycle on False -- the outstanding set is held across cycles, so the drain defers until registration without stalling the driver.
* `CSWait` / `CSRelease` are *clockless* elements, and they stay in threads, outside the sim: `do_dispatch` routes the pair to the base class's threaded dispatch, so a `CSWait` still parks a real thread on its semaphore and a `CSRelease` still fires instantly -- neither quotes into, or reads, the clock. Only the consequence crosses in: the pending Event a `CSWait` releases enters through the queue and runs in-sim. Every other Event lives within the sim.

```python
class SimClockCSBQCVED(CSBQCVED):
    now  # the simulated clock

    def do_dispatch(self, blackboard, serialized_class_args):
        '''
        the seam: same contract as BlackboardQueueCVED's
        (deserialize, construct, True/False), changing only the
        vehicle -- quote inline, schedule on the clock
        (CSWait / CSRelease are routed to the base, threaded)
        '''

    def step_world(self, from_t, to_t):
        '''
        advance the world between completions
        base: no-op (the clock alone is the mechanism)
        engine adapters override: MuJoCo mj_step,
        PyBullet stepSimulation, handwritten step(dt)
        '''

    def advance_one(self):
        '''
        fire the soonest pending completion: step the world,
        set the clock, dispatch_finish
        '''

    def cancel(self, event_id):
        '''
        preempt a pending event; it never reaches finish
        '''

    def run(self, blackboard, prefix, empty_cv_name = None, debug_color = None):
        '''
        the advance driver (see prose above)
        '''
```

## RecordingEvent

This lives in the `recording` module. Every language implementation of the framework keeps a `recording` module like this one, and consumers of event completions import from it, never from core internals. `RecordingEvent` is the Event base class that **opts in** to recording. It is a sibling of `SimEvent` -- both are `ClockedEvent` (`common1`), which carries the clock stamps (`started_at`, `quoted_duration`) and helpers (`now()`, `elapsed()`, `progress()`) -- so it says nothing about how time passes: the dispatch it runs on decides that.

Subclasses override `dispatch()` (stash the args, return a duration quote -- required on the sim clock, ignored on the wall clock) and `run_outcome()` (do the work, apply the effects, return the outcome), never `finish()`. The event does not record itself: the recording dispatch writes the record. `wake` (class default `True`, settable from `run_outcome()`) is the event's own decision: a record whose `wake` is `True` requests the consumer's attention. The optional `on_preempt(ed)` hook runs when the event is preempted; it may set `wake` and return a dict of notes for the record, and must not mutate world state. On the wall clock, `run_outcome()` cooperates with preemption through `preempt_requested()` / `wait_preempt()`. Its `deserialize` drops `CommonEvent`'s non-empty-tail check, so zero-arg events dispatch from the queue.

```python
class RecordingEvent(ClockedEvent):
    '''
    opts in to recording (see prose above)
    '''

    wake = True
    actual_duration = None

    def dispatch(self, ed, *args, **kwargs):
        '''
        stash the args; return the duration quote
        '''

    def run_outcome(self, ed, *args, **kwargs):
        '''
        subclass hook: do the work, return the outcome
        '''

    def on_preempt(self, ed):
        '''
        optional: set wake, return notes; no world mutation
        '''

    def preempt_requested(self):
        '''
        wall clock: True once the dispatch asked this event to stop
        '''

    def wait_preempt(self, timeout=None):
        '''
        wall clock: interruptible sleep; True if a stop was requested
        '''
```

## RecordingMixin

This lives in the `recording` module: the dispatch side of recording, mixed in ahead of a dispatch class. It registers the **recordings field** (blackboard key `recordings`, a `RecordingLog`) and writes a record for every recording event that completes or is preempted: event id, class name, dispatch args, start / end times, wake flag, outcome -- plus the quoted duration on the sim clock, and `actual_duration` when the event set it. A preempted event's record has outcome `PREEMPTED`, its elapsed time, its progress fraction (sim clock), its `on_preempt` notes, and on the wall clock whatever `run_outcome()` returned as `partial_outcome`. Events that are not `RecordingEvent` pass through untouched and are never recorded. A consumer reads the log; a record whose `wake` is set requests the consumer's attention. The dispatch's responsibility stops at the field.

## SimClockRecordingDispatch

This lives in the `recording` module: `RecordingMixin` on `SimClockCSBQCVED`. Recording events must quote a duration; `run_outcome()` runs at completion time on the driver thread. `cancel()` writes the `PREEMPTED` record at cancel time (the event never runs). Clock settling: when `run_outcome()` sets `actual_duration` below the quote (a navigation blocked mid-plan is the canonical case), the clock settles back to `started_at + actual_duration` -- but only while `step_world()` is the base no-op, i.e. when the events move the world themselves. With an engine adapter the world has already been stepped to the quote, and settling back would step that interval twice, so it raises instead. An `actual_duration` beyond the quote is recorded and ignored.

```python
class SimClockRecordingDispatch(RecordingMixin, SimClockCSBQCVED):
    '''
    recording on the simulated clock (see prose above)
    '''

    @property
    def recordings(self) -> RecordingLog:
        '''
        the blackboard's RecordingLog
        '''

    def cancel(self, event_id):
        '''
        preempt a pending event; a recording event is recorded PREEMPTED
        '''
```

## WallClockRecordingDispatch

This lives in the `recording` module: `RecordingMixin` on `CSBQCVED`, in real time. A recording event's `dispatch()` runs inline (it stashes the args; its return value is ignored -- there is no quote on the wall clock), then `run_outcome()` runs on the event's own thread, and the record is written when it returns, with real start / end times from `now` (`time.monotonic()`). Any other event is dispatched exactly as `CSBQCVED` does. `cancel()` asks a running recording event to stop -- stopping is the event's job (thread cooperation) -- and the `PREEMPTED` record is written when it actually returns. There is no timeout: an event that never returns writes no record.

```python
class WallClockRecordingDispatch(RecordingMixin, CSBQCVED):
    '''
    recording on the wall clock (see prose above)
    '''

    now  # time.monotonic()

    def cancel(self, event_id):
        '''
        ask a running event to stop; recorded PREEMPTED on return
        '''
```

## RecordingLog

This lives in the `recording` module: the recordings field's type -- a condition-signalled buffer of records, drained on use. Writers append (the recording dispatch); the one reader consumes by `take()`: block for the next record, drain everything buffered. Draining is the hygiene: with a single consumer, the buffer never holds more than what has landed since the last `take()`. `snapshot()` is a non-consuming peek for tests and diagnostics, not a read path.
