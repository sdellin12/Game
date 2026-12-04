from contextlib import closing
import json
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from crucible_core import CombatError
from crucible_sim.cli import main as cli_main
from crucible_sim.match_batch import (
    build_match_jobs, match_checkpoint_status, match_runtime_fingerprint,
    run_match_batch, verify_match_export,
)


class RealMatchBatchTests(unittest.TestCase):
    def test_cli_matches_run_verify_and_canonical_tamper_rejection(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            ckpt = root / "matches.sqlite"
            out = root / "report"
            rc = cli_main([
                "matches",
                "--players", "2",
                "--deck", "control",
                "--policy", "baseline",
                "--seeds", "1",
                "--command-limit", "120",
                "--checkpoint", str(ckpt),
                "--output", str(out),
            ])
            self.assertEqual(rc, 0)
            summary = json.loads((out / "summary.json").read_text(encoding="utf-8"))
            self.assertEqual(summary["total_matches"], 2)
            self.assertEqual(summary["completed_matches"] + summary["incomplete_matches"], 2)
            self.assertEqual(summary["progress"]["saved_jobs"], 2)
            self.assertEqual(summary["progress"]["completed_matches"], summary["completed_matches"])
            self.assertEqual(cli_main(["verify", str(out)]), 0)
            self.assertEqual(verify_match_export(out), 2)

            # Numeric float tamper in result (120 -> 120.0) must be rejected by canonical check
            lines = (out / "results.jsonl").read_text(encoding="utf-8").splitlines()
            self.assertIn('"commands":120', lines[0])
            lines[0] = lines[0].replace('"commands":120', '"commands":120.0', 1)
            (out / "results.jsonl").write_text("\n".join(lines) + "\n", encoding="utf-8")
            with self.assertRaises(CombatError):
                verify_match_export(out)

    def test_real_pause_resume_duplicate_seeds_and_job_id_tamper(self):
        with self.assertRaises(CombatError):
            build_match_jobs(players=2, seeds=["dup", "dup"], deck="control", policy="baseline", command_limit=80)

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            jobs = build_match_jobs(players=2, seeds=["s0"], deck="control", policy="baseline", command_limit=80)
            full_ckpt = root / "full.sqlite"
            full_records = run_match_batch(full_ckpt, jobs, limit=10)
            self.assertEqual(len(full_records), 2)

            # Trigger real cooperative pause after job 0, then resume
            paused_ckpt = root / "paused.sqlite"
            calls = 0

            def pause_after_first():
                nonlocal calls
                calls += 1
                return None if calls == 1 else "pause"

            events = []
            part1 = run_match_batch(
                paused_ckpt, jobs, limit=10, control=pause_after_first, progress=events.append,
            )
            self.assertEqual(len(part1), 1)
            self.assertEqual(events[-1]["status"], "paused")

            part2 = run_match_batch(paused_ckpt, jobs, limit=10)
            self.assertEqual(part2, full_records)

            # Changed inputs reject without discarding completed jobs
            other_jobs = build_match_jobs(players=2, seeds=["s0"], deck="package", policy="baseline", command_limit=80)
            with self.assertRaises(CombatError):
                run_match_batch(paused_ckpt, other_jobs, limit=10)
            self.assertEqual(match_checkpoint_status(paused_ckpt)["saved_jobs"], 2)

            # Tampered job_id inside checkpoint must reject on resume
            with closing(sqlite3.connect(paused_ckpt)) as db:
                raw = db.execute("SELECT record FROM results WHERE ordinal=0").fetchone()[0]
                rec = json.loads(raw)
                rec["job_id"] = "0" * 64
                db.execute("UPDATE results SET record=? WHERE ordinal=0", (json.dumps(rec),))
                db.commit()
            with self.assertRaises(CombatError):
                run_match_batch(paused_ckpt, jobs, limit=10)

    def test_incomplete_progress_and_cancel_after_failure_returns_130(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            # command-limit=1 produces 2 saved_jobs with 0 completed_matches
            inc_ckpt = root / "inc.sqlite"
            inc_out = root / "inc_out"
            rc = cli_main([
                "matches", "--players", "2", "--seeds", "1", "--command-limit", "1",
                "--checkpoint", str(inc_ckpt), "--output", str(inc_out),
            ])
            self.assertEqual(rc, 0)
            st = match_checkpoint_status(inc_ckpt)
            self.assertEqual(st["saved_jobs"], 2)
            self.assertEqual(st["completed_matches"], 0)
            self.assertEqual(st["incomplete_matches"], 2)

            # Failure on job 0 followed by cancel before job 1 must still return 130
            fail_ckpt = root / "fail_cancel.sqlite"
            ctrl = root / "ctrl.txt"
            out = root / "fail_cancel_out"

            def boom(job, *, fp=None):
                ctrl.write_text("cancel", encoding="utf-8")
                raise RuntimeError("injected failure")

            with patch("crucible_sim.match_batch.run_match_job", side_effect=boom):
                rc2 = cli_main([
                    "matches", "--players", "2", "--seeds", "1", "--command-limit", "80",
                    "--checkpoint", str(fail_ckpt), "--control-file", str(ctrl), "--output", str(out),
                ])
            self.assertEqual(rc2, 130)
            self.assertEqual(match_checkpoint_status(fail_ckpt)["failed_jobs_pending_retry"], 1)

    def test_runtime_fingerprint_changes_when_session_module_changes(self):
        import crucible_play.session as session_mod
        from crucible_sim import match_batch
        orig_fn = match_batch._module_bytes
        base_fp = match_runtime_fingerprint()

        def tweaked(mod):
            data = orig_fn(mod)
            return data + b"\n# modified session" if mod is session_mod else data

        with patch("crucible_sim.match_batch._module_bytes", side_effect=tweaked):
            changed_fp = match_runtime_fingerprint()
        self.assertNotEqual(base_fp, changed_fp)

    def test_invalid_workers_rejected_and_windows_boundary_caps_safely(self):
        from concurrent.futures import Future
        from crucible_sim.match_batch import _execute_match_job, _platform_max_workers

        # Isolate the platform branch: do not instantiate pathlib.Path while
        # patching os.name, because that mutates the shared stdlib os module.
        with patch("crucible_sim.match_batch.os.name", "nt"):
            self.assertEqual(_platform_max_workers(), 61)

        jobs = build_match_jobs(players=2, seeds=["w0"], deck="control", policy="baseline", command_limit=40)
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for bad in (0, -1, True, "2"):
                ckpt = root / f"bad-{bad}.sqlite"
                with self.assertRaises(CombatError):
                    run_match_batch(ckpt, jobs, limit=2, workers=bad)
                self.assertFalse(ckpt.exists())

            # Exercise the actual Windows 61-worker ProcessPoolExecutor cap with 64 pending jobs
            many_jobs = build_match_jobs(
                players=2, seeds=[f"cap-{i}" for i in range(32)],
                deck="control", policy="baseline", command_limit=40,
            )
            self.assertEqual(len(many_jobs), 64)
            seen_max_workers: list[int] = []

            class RecordingPool:
                def __init__(self, max_workers):
                    seen_max_workers.append(max_workers)

                def submit(self, fn, job, fp):
                    fut = Future()
                    fut.set_result(_execute_match_job(job, fp))
                    return fut

                def shutdown(self, wait=True, cancel_futures=False):
                    pass

            cap_ckpt = root / "cap62.sqlite"
            stub_eval = lambda **kwargs: {"status": "completed", "winner": "P1", "commands": 1}
            with (
                patch("crucible_sim.match_batch._platform_max_workers", return_value=61),
                patch("crucible_sim.match_batch.ProcessPoolExecutor", RecordingPool),
                patch("crucible_sim.match_batch.evaluate_game", side_effect=stub_eval),
            ):
                records = run_match_batch(cap_ckpt, many_jobs, limit=64, workers=62)
            self.assertEqual(seen_max_workers, [61])
            self.assertEqual(len(records), 64)
            self.assertEqual(match_checkpoint_status(cap_ckpt)["saved_jobs"], 64)

    def test_parallel_workers_byte_identical_both_resume_directions_and_controls(self):
        jobs = build_match_jobs(players=2, seeds=["p0", "p1"], deck="control", policy="baseline", command_limit=40)

        def raw_rows(path: Path) -> list[tuple[int, str]]:
            with closing(sqlite3.connect(path)) as db:
                return list(db.execute("SELECT ordinal, record FROM results ORDER BY ordinal"))

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            seq_ckpt = root / "seq.sqlite"
            par_ckpt = root / "par.sqlite"
            one_to_two = root / "one_to_two.sqlite"
            two_to_one = root / "two_to_one.sqlite"

            run_match_batch(seq_ckpt, jobs, limit=4, workers=1)
            run_match_batch(par_ckpt, jobs, limit=4, workers=2)
            seq_rows = raw_rows(seq_ckpt)
            self.assertEqual(raw_rows(par_ckpt), seq_rows)

            # 1 -> 2 resume
            self.assertEqual(len(run_match_batch(one_to_two, jobs, limit=1, workers=1)), 1)
            run_match_batch(one_to_two, jobs, limit=4, workers=2)
            self.assertEqual(raw_rows(one_to_two), seq_rows)

            # 2 -> 1 resume
            self.assertEqual(len(run_match_batch(two_to_one, jobs, limit=2, workers=2)), 2)
            run_match_batch(two_to_one, jobs, limit=4, workers=1)
            self.assertEqual(raw_rows(two_to_one), seq_rows)

            # Parallel pause and cancel controls
            for req, expected_status in (("pause", "paused"), ("cancel", "cancelled")):
                ctrl_ckpt = root / f"{req}.sqlite"
                calls = 0

                def trigger():
                    nonlocal calls
                    calls += 1
                    return None if calls == 1 else req

                events = []
                part = run_match_batch(
                    ctrl_ckpt, jobs, limit=4, workers=2, control=trigger, progress=events.append,
                )
                self.assertEqual(len(part), 2)
                self.assertEqual(events[-1]["status"], expected_status)
                full = run_match_batch(ctrl_ckpt, jobs, limit=4, workers=2)
                self.assertEqual(len(full), 4)
                self.assertEqual(raw_rows(ctrl_ckpt), seq_rows)

    def test_parallel_worker_crash_preserves_siblings_and_retries_on_resume(self):
        from concurrent.futures import Future
        from concurrent.futures.process import BrokenProcessPool
        from crucible_sim.match_batch import _execute_match_job

        jobs = build_match_jobs(players=2, seeds=["c0", "c1"], deck="control", policy="baseline", command_limit=40)
        with tempfile.TemporaryDirectory() as tmp:
            ckpt = Path(tmp) / "crash.sqlite"

            class FlakyPool:
                def __init__(self, max_workers):
                    self.calls = 0

                def submit(self, fn, job, fp):
                    idx = self.calls
                    self.calls += 1
                    fut = Future()
                    if idx == 1:
                        fut.set_exception(BrokenProcessPool("simulated worker crash"))
                    else:
                        fut.set_result(_execute_match_job(job, fp))
                    return fut

                def shutdown(self, wait=True, cancel_futures=False):
                    pass

            with patch("crucible_sim.match_batch.ProcessPoolExecutor", FlakyPool):
                first = run_match_batch(ckpt, jobs, limit=2, workers=2)
            self.assertEqual(len(first), 1)
            st1 = match_checkpoint_status(ckpt)
            self.assertEqual(st1["error_attempts"], 1)
            self.assertEqual(st1["failed_jobs_pending_retry"], 1)

            resumed = run_match_batch(ckpt, jobs, limit=4, workers=2)
            self.assertEqual(len(resumed), 4)
            st2 = match_checkpoint_status(ckpt)
            self.assertEqual(st2["saved_jobs"], 4)
            self.assertEqual(st2["failed_jobs_pending_retry"], 0)
            self.assertEqual(st2["error_attempts"], 1)

    def test_cli_matches_workers_flag_and_rejection(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            ckpt = root / "cli_match_workers.sqlite"
            out = root / "report"
            rc = cli_main([
                "matches", "--players", "2", "--deck", "control", "--policy", "baseline",
                "--seeds", "1", "--command-limit", "40", "--workers", "2",
                "--checkpoint", str(ckpt), "--output", str(out),
            ])
            self.assertEqual(rc, 0)
            self.assertEqual(verify_match_export(out), 2)

            bad_out = root / "bad_report"
            bad_rc = cli_main([
                "matches", "--players", "2", "--seeds", "1", "--command-limit", "40",
                "--workers", "0", "--checkpoint", str(root / "bad.sqlite"), "--output", str(bad_out),
            ])
            self.assertEqual(bad_rc, 2)
            self.assertFalse(bad_out.exists())

    def test_parallel_verify_workers_tamper_cap_and_crash_rejection(self):
        from concurrent.futures import Future
        from concurrent.futures.process import BrokenProcessPool
        from crucible_sim.cli import verify as combat_verify
        from crucible_sim.match_batch import _execute_match_job, export_match_report

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            ckpt = root / "verify_par.sqlite"
            out = root / "report"
            rc = cli_main([
                "matches", "--players", "2", "--deck", "control", "--policy", "baseline",
                "--seeds", "2", "--command-limit", "40", "--workers", "2",
                "--checkpoint", str(ckpt), "--output", str(out),
            ])
            self.assertEqual(rc, 0)
            self.assertEqual(verify_match_export(out, workers=2), 4)
            self.assertEqual(cli_main(["verify", str(out), "--workers", "2"]), 0)

            # Invalid workers rejected in API and CLI (both match and combat verify)
            for bad in (0, -1, True, "2"):
                with self.assertRaises(CombatError):
                    verify_match_export(out, workers=bad)
                with self.assertRaises(CombatError):
                    combat_verify(out, workers=bad)
            self.assertEqual(cli_main(["verify", str(out), "--workers", "0"]), 2)

            # Worker crash during parallel verify must fail closed with CombatError
            class CrashingPool:
                def __init__(self, max_workers):
                    pass

                def submit(self, fn, job, fp):
                    fut = Future()
                    fut.set_exception(BrokenProcessPool("simulated verify crash"))
                    return fut

                def shutdown(self, wait=True, cancel_futures=False):
                    pass

            with patch("crucible_sim.match_batch.ProcessPoolExecutor", CrashingPool):
                with self.assertRaises(CombatError):
                    verify_match_export(out, workers=2)

            # Canonical float tamper rejected under workers=2
            orig_jsonl = (out / "results.jsonl").read_text(encoding="utf-8")
            lines = orig_jsonl.splitlines()
            self.assertIn('"commands":40', lines[0])
            tampered = [lines[0].replace('"commands":40', '"commands":40.0', 1), *lines[1:]]
            (out / "results.jsonl").write_text("\n".join(tampered) + "\n", encoding="utf-8")
            with self.assertRaises(CombatError):
                verify_match_export(out, workers=2)

            # Duplicate job_id rejected under workers=2
            dup = [lines[0], lines[0], lines[2], lines[3]]
            (out / "results.jsonl").write_text("\n".join(dup) + "\n", encoding="utf-8")
            with self.assertRaises(CombatError):
                verify_match_export(out, workers=2)

            # Windows 61-worker cap directly exercised with 64 exported records
            many_jobs = build_match_jobs(
                players=2, seeds=[f"vcap-{i}" for i in range(32)],
                deck="control", policy="baseline", command_limit=40,
            )
            stub_eval = lambda **kwargs: {"status": "completed", "winner": "P1", "commands": 1, "global_turns": 1, "result": {"kind": "win", "winner": "P1"}, "starting_seat": "P1"}
            many_out = root / "many_report"
            seen_max_workers: list[int] = []

            class RecordingPool:
                def __init__(self, max_workers):
                    seen_max_workers.append(max_workers)

                def submit(self, fn, job, fp):
                    fut = Future()
                    fut.set_result(_execute_match_job(job, fp))
                    return fut

                def shutdown(self, wait=True, cancel_futures=False):
                    pass

            with patch("crucible_sim.match_batch.evaluate_game", side_effect=stub_eval):
                many_records = run_match_batch(root / "many.sqlite", many_jobs, limit=64, workers=1)
                export_match_report(many_records, many_out, "cap-verify-test")
                with (
                    patch("crucible_sim.match_batch._platform_max_workers", return_value=61),
                    patch("crucible_sim.match_batch.ProcessPoolExecutor", RecordingPool),
                ):
                    self.assertEqual(verify_match_export(many_out, workers=62), 64)
            self.assertEqual(seen_max_workers, [61])


if __name__ == "__main__":
    unittest.main()
