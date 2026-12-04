from concurrent.futures import Future
from concurrent.futures.process import BrokenProcessPool
from contextlib import closing
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from crucible_core import CombatError
from crucible_sim.batch import _execute_scenario, checkpoint_status, run_batch
from crucible_sim.groups import group_scenarios


def _raw_persisted_rows(path: Path) -> list[tuple[int, str]]:
    with closing(sqlite3.connect(path)) as db:
        return list(db.execute("SELECT ordinal, record FROM results ORDER BY ordinal"))


class BatchWorkerTests(unittest.TestCase):
    def test_invalid_workers_rejected_before_creating_checkpoint(self):
        scenarios = list(group_scenarios(1))[:4]
        with tempfile.TemporaryDirectory() as tmp:
            for bad in (0, -1, True, "2"):
                ckpt = Path(tmp) / f"bad-{bad}.sqlite"
                with self.assertRaises(CombatError):
                    run_batch(ckpt, limit=4, scenarios=scenarios, workers=bad)
                self.assertFalse(ckpt.exists())

    def test_large_workers_count_caps_safely_on_windows_boundary(self):
        scenarios = list(group_scenarios(1))[:1]
        with tempfile.TemporaryDirectory() as tmp:
            ckpt = Path(tmp) / "cap62.sqlite"
            records = run_batch(ckpt, limit=1, scenarios=scenarios, workers=62)
            self.assertEqual(len(records), 1)
            self.assertEqual(checkpoint_status(ckpt)["completed_combats"], 1)

    def test_parallel_workers_byte_identical_and_both_resume_directions(self):
        scenarios = list(group_scenarios(1))[:8]
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            seq_ckpt = root / "seq.sqlite"
            par_ckpt = root / "par.sqlite"
            one_to_two = root / "one_to_two.sqlite"
            two_to_one = root / "two_to_one.sqlite"

            run_batch(seq_ckpt, limit=8, scenarios=scenarios, workers=1)
            run_batch(par_ckpt, limit=8, scenarios=scenarios, workers=2)
            seq_rows = _raw_persisted_rows(seq_ckpt)
            self.assertEqual(_raw_persisted_rows(par_ckpt), seq_rows)

            # 1 -> 2 resume
            self.assertEqual(len(run_batch(one_to_two, limit=3, scenarios=scenarios, workers=1)), 3)
            run_batch(one_to_two, limit=8, scenarios=scenarios, workers=2)
            self.assertEqual(_raw_persisted_rows(one_to_two), seq_rows)

            # 2 -> 1 resume
            self.assertEqual(len(run_batch(two_to_one, limit=4, scenarios=scenarios, workers=2)), 4)
            run_batch(two_to_one, limit=8, scenarios=scenarios, workers=1)
            self.assertEqual(_raw_persisted_rows(two_to_one), seq_rows)

    def test_parallel_workers_pause_and_cancel_controls(self):
        scenarios = list(group_scenarios(1))[:6]
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            # Pause after 1 chunk (2 jobs), then resume to completion
            pause_ckpt = root / "pause.sqlite"
            calls = 0

            def pause_after_chunk():
                nonlocal calls
                calls += 1
                return None if calls == 1 else "pause"

            events = []
            part = run_batch(
                pause_ckpt, limit=6, scenarios=scenarios,
                workers=2, control=pause_after_chunk, progress=events.append,
            )
            self.assertEqual(len(part), 2)
            self.assertEqual(events[-1]["status"], "paused")
            full = run_batch(pause_ckpt, limit=6, scenarios=scenarios, workers=2)
            self.assertEqual(len(full), 6)

            # Cancel before chunk 2 preserves chunk 1
            cancel_ckpt = root / "cancel.sqlite"
            c_calls = 0

            def cancel_after_chunk():
                nonlocal c_calls
                c_calls += 1
                return None if c_calls == 1 else "cancel"

            c_events = []
            c_part = run_batch(
                cancel_ckpt, limit=6, scenarios=scenarios,
                workers=2, control=cancel_after_chunk, progress=c_events.append,
            )
            self.assertEqual(len(c_part), 2)
            self.assertEqual(c_events[-1]["status"], "cancelled")

    def test_process_crash_preserves_siblings_and_failed_job_retries_on_resume(self):
        scenarios = list(group_scenarios(1))[:4]
        with tempfile.TemporaryDirectory() as tmp:
            ckpt = Path(tmp) / "crash.sqlite"

            class FlakyPool:
                def __init__(self, max_workers=2):
                    self.submitted = 0

                def submit(self, fn, scenario):
                    fut = Future()
                    idx = self.submitted
                    self.submitted += 1
                    if idx == 1:
                        fut.set_exception(BrokenProcessPool("simulated worker exit"))
                    else:
                        fut.set_result(_execute_scenario(scenario))
                    return fut

                def shutdown(self, wait=True, cancel_futures=False):
                    pass

            with patch("crucible_sim.batch.ProcessPoolExecutor", FlakyPool):
                first = run_batch(ckpt, limit=2, scenarios=scenarios, workers=2)
            # Sibling ordinal 0 succeeded; ordinal 1 recorded a retryable error attempt
            self.assertEqual(len(first), 1)
            st1 = checkpoint_status(ckpt)
            self.assertEqual(st1["error_attempts"], 1)
            self.assertEqual(st1["failed_jobs_pending_retry"], 1)

            # Resume with real workers retries ordinal 1 and finishes all 4
            resumed = run_batch(ckpt, limit=4, scenarios=scenarios, workers=2)
            self.assertEqual(len(resumed), 4)
            st2 = checkpoint_status(ckpt)
            self.assertEqual(st2["completed_combats"], 4)
            self.assertEqual(st2["failed_jobs_pending_retry"], 0)
            self.assertEqual(st2["error_attempts"], 1)

    def test_cli_batch_workers_flag_and_rejection(self):
        from crucible_sim.cli import main as cli_main, verify

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            ckpt = root / "cli_workers.sqlite"
            out = root / "report"
            rc = cli_main([
                "batch", "--experiment", "groups", "--budget", "1",
                "--limit", "4", "--workers", "2",
                "--checkpoint", str(ckpt), "--output", str(out),
            ])
            self.assertEqual(rc, 0)
            self.assertEqual(verify(out), 4)

            bad_out = root / "bad_report"
            bad_rc = cli_main([
                "batch", "--experiment", "groups", "--budget", "1",
                "--limit", "2", "--workers", "0",
                "--checkpoint", str(root / "bad.sqlite"), "--output", str(bad_out),
            ])
            self.assertEqual(bad_rc, 2)
            self.assertFalse(bad_out.exists())

    def test_parallel_combat_verify_matches_sequential_and_fails_closed(self):
        import json
        from crucible_sim.cli import export, main as cli_main, run_scenario, verify

        scenarios = list(group_scenarios(1))[:6]
        records = [run_scenario(s) for s in scenarios]
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "combat-report"
            export(records, out, "parallel-verify-test")

            self.assertEqual(verify(out, workers=1), 6)
            self.assertEqual(verify(out, workers=2), 6)
            self.assertEqual(cli_main(["verify", str(out), "--workers", "2"]), 0)

            for bad_workers in (0, -1, True):
                with self.assertRaises(CombatError):
                    verify(out, workers=bad_workers)

            results_path = out / "results.jsonl"
            original_text = results_path.read_text(encoding="utf-8")

            # Tampered record rejected under workers=2
            tampered = [json.loads(line) for line in original_text.splitlines() if line.strip()]
            tampered[3]["result_hash"] = "tampered"
            results_path.write_text("\n".join(json.dumps(r) for r in tampered) + "\n", encoding="utf-8")
            with self.assertRaises(CombatError):
                verify(out, workers=2)
            self.assertEqual(cli_main(["verify", str(out), "--workers", "2"]), 2)

            # Duplicate job_id rejected under workers=2
            duped = [json.loads(line) for line in original_text.splitlines() if line.strip()]
            duped[1] = dict(duped[0])
            results_path.write_text("\n".join(json.dumps(r) for r in duped) + "\n", encoding="utf-8")
            with self.assertRaises(CombatError):
                verify(out, workers=2)

            # Record-count mismatch rejected under workers=2
            truncated = [json.loads(line) for line in original_text.splitlines() if line.strip()][:-1]
            results_path.write_text("\n".join(json.dumps(r) for r in truncated) + "\n", encoding="utf-8")
            with self.assertRaises(CombatError):
                verify(out, workers=2)


if __name__ == "__main__":
    unittest.main()
