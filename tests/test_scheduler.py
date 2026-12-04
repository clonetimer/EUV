import unittest
from dataclasses import replace

from euv_sim.core.archiver import Archiver
from euv_sim.core.base import Context
from euv_sim.core.contract import ICD
from euv_sim.core.scheduler import Scheduler
from euv_sim.core.signals import Bus
from euv_sim.scenarios import SCN002
from euv_sim.sim import run_scenario


class StepRecorder:
    def __init__(self):
        self.intervals = []

    def step(self, dt):
        self.intervals.append(dt)


class SchedulerTimeTest(unittest.TestCase):
    def run_clock(self, dt, t_end):
        bus = Bus()
        env = StepRecorder()
        archiver = Archiver(None)
        ctx = Context(bus, env, {}, archiver=archiver)
        Scheduler(ctx, ICD(bus), [], dt_macro=dt, t_end=t_end).run()
        self.assertEqual(ctx.t, t_end)
        return archiver.slow_t, env.intervals

    def test_aligned_clock_has_one_real_frame_per_macro_step(self):
        times, intervals = self.run_clock(0.02, 25.0)
        self.assertEqual(len(times), 1250)
        self.assertEqual(times, [step * 0.02 for step in range(1, 1251)])
        self.assertEqual(len(times), len(intervals))
        self.assertTrue(all(interval > 0 for interval in intervals))

    def test_partial_macro_step_advances_environment_by_its_actual_duration(self):
        times, intervals = self.run_clock(0.1, 0.25)
        self.assertEqual(times, [0.1, 0.2, 0.25])
        self.assertEqual(len(intervals), 3)
        self.assertAlmostEqual(intervals[-1], 0.05)
        self.assertAlmostEqual(sum(intervals), 0.25)

    def test_rounded_endpoints_and_zero_duration(self):
        times, intervals = self.run_clock(0.1, 0.3)
        self.assertEqual(times, [0.1, 0.2, 0.3])
        self.assertEqual(len(intervals), 3)
        self.assertEqual(self.run_clock(0.1, 0.0), ([], []))

    def test_reject_invalid_time_parameters(self):
        for step, end in [(0.0, 1.0), (float("inf"), 1.0), (0.1, -0.5), (0.1, float("nan"))]:
            with self.subTest(step=step, end=end), self.assertRaises(ValueError):
                self.run_clock(step, end)

    def test_dose_step_uses_configured_macro_boundary(self):
        scenario = replace(SCN002, t_end=12.1)
        bundle = run_scenario(scenario, check=False, track_slow=["E_IF_SETPOINT"])
        changes = [entry["time_s"] for entry in bundle.ctx.log if entry["code"] == "DOSE-SP"]
        self.assertEqual(changes, [12.0])
        samples = bundle.archiver.slow_series["E_IF_SETPOINT"]
        first_changed = next(i for i, value in enumerate(samples) if value != samples[0])
        self.assertEqual(bundle.archiver.slow_t[first_changed], 12.02)
