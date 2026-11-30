# <a href="https://github.com/pontlabsai/python-eventdispatch" target="_blank">python-eventdispatch</a>
Event Dispatch: discrete time synchronization, Markov control

## Install

1. **Package:** [`eventdispatch` on PyPI](https://pypi.org/project/eventdispatch/) (Python 3.9+).
2. **Install:** `pip install eventdispatch` (in a virtualenv: `python3 -m venv .venv && . .venv/bin/activate` first).
3. **Use:** `from eventdispatch.core import Event, Blackboard` and `from eventdispatch.composite_semaphore import CSBQCVED`.
4. **Other languages:** [ROS 2](https://github.com/pontlabsai/ros2_eventdispatch) · [Go](https://github.com/pontlabsai/go-eventdispatch) · [Kotlin](https://github.com/pontlabsai/kotlin-eventdispatch) · [TypeScript](https://github.com/pontlabsai/typescript-eventdispatch); all follow the [spec](https://github.com/pontlabsai/eventdispatch-spec).

## Documentation

The latest documentation on <a href="https://python-eventdispatch.readthedocs.io/en/latest/" target="_blank">readthedocs</a>

## Issues/Contributing

I do not expect the `core` module to be volatile much since the mechanism is very straightforward.

Any volatility can arguably be captured in `Event` or `EventDispatch` child classes.

Though it may be archived, I do actively maintain this repo. Please open an issue or file a fork+PR if you have any bugs/bugfixes/features!
