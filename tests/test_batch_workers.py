import tempfile
import unittest
from pathlib import Path

from crucible_core import CombatError
from crucible_sim.batch import checkpoint_status, run_batch
from crucible_sim.groups import group_scenarios


class BatchWorkerTests(unittest.TestCase):
    def test_invalid_workers_rejected_before_creating_checkpoint(self):
        scenarios = list(group_scenarios(1))[:4]
        with tempfile.TemporaryDirectory() as tmp:
            for bad in (0, -1, True, "2"):
                ckpt = Path(tmp) / f"bad-{bad}.sqlite"
                with self.assertRaises(CombatError):
                    run_batch(ckpt, limit=4, scenarios=scenarios, workers=bad)
                self.assertFalse(ckpt.exists())

    def test_parallel_workers_match_sequential_and_cross_resume(self):
        scenarios = list(group_scenarios(1))[:8]
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            seq_ckpt = root / "seq.sqlite"
            par_ckpt = root / "par.sqlite"
            cross_ckpt = root / "cross.sqlite"

            seq_records = run_batch(seq_ckpt, limit=8, scenarios=scenarios, workers=1)
            par_records = run_batch(par_ckpt, limit=8, scenarios=scenarios, workers=2)
            self.assertEqual(par_records, seq_records)

            # Start with workers=1 (3 jobs), resume with workers=2 (remaining 5 jobs)
            part1 = run_batch(cross_ckpt, limit=3, scenarios=scenarios, workers=1)
            self.assertEqual(len(part1), 3)
            part2 = run_batch(cross_ckpt, limit=8, scenarios=scenarios, workers=2)
            self.assertEqual(part2, seq_records)
            self.assertEqual(checkpoint_status(cross_ckpt)["completed_combats"], 8)

    def test_parallel_workers_respect_cooperative_pause_and_record_errors(self):
        scenarios = list(group_scenarios(1))[:6]
        bad_scenario = dict(scenarios[1], schema_version=999)
        mixed = [scenarios[0], bad_scenario, scenarios[2], scenarios[3]]

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            pause_ckpt = root / "pause.sqlite"
            calls = 0

            def pause_after_one_chunk():
                nonlocal calls
                calls += 1
                return None if calls == 1 else "pause"

            events = []
            part = run_batch(
                pause_ckpt, limit=6, scenarios=scenarios,
                workers=2, control=pause_after_one_chunk, progress=events.append,
            )
            self.assertEqual(len(part), 2)
            self.assertEqual(events[-1]["status"], "paused")

            # Error recording in worker pool
            err_ckpt = root / "err.sqlite"
            err_records = run_batch(err_ckpt, limit=4, scenarios=mixed, workers=2)
            self.assertEqual(len(err_records), 3)
            status = checkpoint_status(err_ckpt)
            self.assertEqual(status["error_attempts"], 1)
            self.assertEqual(status["failed_jobs_pending_retry"], 1)


if __name__ == "__main__":
    unittest.main()
