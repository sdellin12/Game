import json
import tempfile
import unittest
from pathlib import Path

from crucible_core import CombatError
from crucible_sim.cli import main as cli_main
from crucible_sim.match_batch import (
    build_match_jobs, match_checkpoint_status, run_match_batch,
    verify_match_export,
)


class RealMatchBatchTests(unittest.TestCase):
    def test_cli_matches_run_verify_and_tamper_rejection(self):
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
            html_text = (out / "report.html").read_text(encoding="utf-8")
            self.assertIn("Crucible full-match batch report", html_text)
            self.assertIn("does not establish finalized card balance", html_text)

            # Verify via CLI verify subcommand and direct helper
            self.assertEqual(cli_main(["verify", str(out)]), 0)
            self.assertEqual(verify_match_export(out), 2)

            # Tamper with results.jsonl -> verify must reject
            lines = (out / "results.jsonl").read_text(encoding="utf-8").splitlines()
            tampered = json.loads(lines[0])
            tampered["result_hash"] = "0" * 64
            lines[0] = json.dumps(tampered)
            (out / "results.jsonl").write_text("\n".join(lines) + "\n", encoding="utf-8")
            with self.assertRaises(CombatError):
                verify_match_export(out)

    def test_pause_resume_equivalence_and_changed_inputs_reject(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            jobs = build_match_jobs(players=2, seeds=["s0"], deck="control", policy="baseline", command_limit=80)
            full_ckpt = root / "full.sqlite"
            full_records = run_match_batch(full_ckpt, jobs, limit=10)
            self.assertEqual(len(full_records), 2)

            # Run 1 match, then resume remaining 1 -> identical records
            resumed_ckpt = root / "resumed.sqlite"
            part1 = run_match_batch(resumed_ckpt, jobs, limit=1)
            self.assertEqual(len(part1), 1)
            part2 = run_match_batch(resumed_ckpt, jobs, limit=10)
            self.assertEqual(part2, full_records)

            # Changed inputs reject without discarding completed matches
            other_jobs = build_match_jobs(players=2, seeds=["s0"], deck="package", policy="baseline", command_limit=80)
            with self.assertRaises(CombatError):
                run_match_batch(resumed_ckpt, other_jobs, limit=10)
            self.assertEqual(match_checkpoint_status(resumed_ckpt)["completed_matches"], 2)

    def test_cancel_control_file_exits_130_without_corrupting_checkpoint(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            ckpt = root / "cancel.sqlite"
            ctrl = root / "control.txt"
            ctrl.write_text("cancel", encoding="utf-8")
            out = root / "out_cancel"
            rc = cli_main([
                "matches",
                "--players", "2",
                "--seeds", "1",
                "--command-limit", "80",
                "--checkpoint", str(ckpt),
                "--control-file", str(ctrl),
                "--output", str(out),
            ])
            self.assertEqual(rc, 130)
            self.assertEqual(match_checkpoint_status(ckpt)["completed_matches"], 0)


if __name__ == "__main__":
    unittest.main()
