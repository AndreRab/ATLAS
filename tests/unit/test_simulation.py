import unittest
from threading import Event

from atlas.data.simulation import SimulationRunner


class FixtureSimulator:
    def __init__(self) -> None:
        self.started = Event()
        self.steps = 0

    def step(self) -> None:
        self.steps += 1
        self.started.set()


class RunnerTests(unittest.TestCase):
    def test_stop_and_restart_continue_stepping(self):
        simulator = FixtureSimulator()
        runner = SimulationRunner(simulator, interval_ms=1000)
        self.addCleanup(runner.stop)
        self.assertFalse(runner.running)
        runner.start()
        self.assertTrue(simulator.started.wait(2))
        runner.stop()
        self.assertFalse(runner.running)
        steps = simulator.steps
        simulator.started.clear()
        runner.start()
        self.assertTrue(simulator.started.wait(2))
        runner.stop()
        self.assertGreater(simulator.steps, steps)
