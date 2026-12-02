import json
import tempfile
import unittest
from pathlib import Path

from crucible_core import MatchError
from crucible_sim.cli import main as cli_main
from crucible_sim.match_batch import (
    build_match_jobs, match_checkpoint_status, run_match_batch,
    verify_match_export,
)


class MatchBatchTests(unittest.TestCase):
    def test_cli_matches_run_and_verify_export(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            ckpt = root / "matches.sqlite"
            out = root / "report"
            rc = cli_main([
                "matches",
                "--deck-a", "aggro-curve",
                "--deck-b", "defense-curve",
                "--policy-a", "greedy-tempo",
                "--policy-b", "defensive-value",
                "--seeds", "2",
                "--turn-limit", "60",
                "--checkpoint", str(ckpt),
                "--output", str(out),
            ])
            self.assertEqual(rc, 0)
            summary = json.loads((out / "summary.json").read_text(encoding="utf-8"))
            self.assertEqual(summary["total_matches"], 4)
            self.assertEqual(summary["coverage_level"], "partial-match")
            self.assertIn("test-deck-repeats", summary["deck_assumptions"])
            self.assertEqual(
                summary["side_a_wins"] + summary["side_b_wins"]
                + summary["rules_draws"] + summary["turn_limit_draws"],
                4,
            )
            html_text = (out / "report.html").read_text(encoding="utf-8")
            self.assertIn("Partial-match simulation", html_text)
            self.assertIn("test-deck-repeats", html_text)

            # Verify via CLI verify subcommand
            self.assertEqual(cli_main(["verify", str(out)]), 0)
            self.assertEqual(verify_match_export(out), 4)

            # Tamper with results.jsonl -> verify must reject
            lines = (out / "results.jsonl").read_text(encoding="utf-8").splitlines()
            tampered = json.loads(lines[0])
            tampered["final_state_hash"] = "0" * 64
            lines[0] = json.dumps(tampered)
            (out / "results.jsonl").write_text("\n".join(lines) + "\n", encoding="utf-8")
            with self.assertRaises(MatchError):
                verify_match_export(out)

    def test_pause_resume_equivalence_and_changed_inputs_reject(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            jobs = build_match_jobs("aggro-curve", "balanced-curve", "greedy-tempo", "random-legal", [10, 11], turn_limit=40)
            full_ckpt = root / "full.sqlite"
            full_records = run_match_batch(full_ckpt, jobs, limit=10)
            self.assertEqual(len(full_records), 4)

            # Run 2 jobs, then resume remaining 2 -> exact match
            resumed_ckpt = root / "resumed.sqlite"
            part1 = run_match_batch(resumed_ckpt, jobs, limit=2)
            self.assertEqual(len(part1), 2)
            part2 = run_match_batch(resumed_ckpt, jobs, limit=10)
            self.assertEqual(part2, full_records)

            # Changed inputs reject without discarding completed jobs
            other_jobs = build_match_jobs("aggro-curve", "defense-curve", "greedy-tempo", "random-legal", [10, 11], turn_limit=40)
            with self.assertRaises(MatchError):
                run_match_batch(resumed_ckpt, other_jobs, limit=10)
            self.assertEqual(match_checkpoint_status(resumed_ckpt)["completed_matches"], 4)

    def test_cancel_control_file_and_turn_limit_reporting(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            ckpt = root / "cancel.sqlite"
            ctrl = root / "control.txt"
            ctrl.write_text("cancel", encoding="utf-8")
            out_cancel = root / "out_cancel"
            rc = cli_main([
                "matches",
                "--seeds", "2",
                "--checkpoint", str(ckpt),
                "--control-file", str(ctrl),
                "--output", str(out_cancel),
            ])
            self.assertEqual(rc, 130)
            self.assertEqual(match_checkpoint_status(ckpt)["completed_matches"], 0)

            # Turn-limit reporting
            tl_ckpt = root / "tl.sqlite"
            tl_out = root / "tl_out"
            rc2 = cli_main([
                "matches",
                "--deck-a", "defense-curve",
                "--deck-b", "defense-curve",
                "--policy-a", "defensive-value",
                "--policy-b", "defensive-value",
                "--seeds", "1",
                "--turn-limit", "2",
                "--checkpoint", str(tl_ckpt),
                "--output", str(tl_out),
            ])
            self.assertEqual(rc2, 0)
            summary = json.loads((tl_out / "summary.json").read_text(encoding="utf-8"))
            self.assertEqual(summary["turn_limit_draws"], 2)
            self.assertEqual(summary["rules_draws"], 0)
            self.assertEqual(verify_match_export(tl_out), 2)


if __name__ == "__main__":
    unittest.main()
