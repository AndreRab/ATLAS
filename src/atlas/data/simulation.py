"""Simulator interface and background stepping."""

import threading
from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Protocol


@dataclass(frozen=True)
class SimulatorState:
    """State of the simulator at a given time step."""


class BaseSimulator(ABC):
    """Base class for all simulators."""

    def __init__(self, initial_state: SimulatorState | None = None):
        self.initial_state = initial_state
        self.current_state = initial_state

    @abstractmethod
    def step(self) -> SimulatorState | None:
        """Advance the process by one simulation step."""
        ...

    @abstractmethod
    def get_current_state(self) -> SimulatorState: ...

    @abstractmethod
    def get_recent_states(self, n: int) -> list[SimulatorState]: ...


class Steppable(Protocol):
    def step(self) -> object: ...


class SimulationRunner:
    def __init__(self, simulator: Steppable, interval_ms: int = 1000):
        self.simulator = simulator
        self.set_interval(interval_ms)
        self._stop_event = threading.Event()
        self._thread = None

    def set_interval(self, interval_ms: int):
        self._interval_ms = interval_ms

    @property
    def running(self):
        return bool(
            self._thread and self._thread.is_alive() and not self._stop_event.is_set()
        )

    def start(self):
        if self.running:
            return
        self._stop_event.clear()
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()

    def _run(self):
        try:
            while not self._stop_event.is_set():
                self.simulator.step()
                self._stop_event.wait(self._interval_ms / 1000)
        finally:
            self._stop_event.set()

    def stop(self):
        self._stop_event.set()
        if self._thread and self._thread is not threading.current_thread():
            self._thread.join()
