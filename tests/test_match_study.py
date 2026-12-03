import contextlib
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest import mock

from crucible_core import CombatError
from crucible_sim import cli
from crucible_sim.study import (
    parse_decks_arg,
    parse_players_arg,
    parse_policies_arg,
    run_match_study,
)


class MatchStudyTests(unittest.TestCase):
    def test_argument_parsers_validate_and_reject_invalid_inputs(self):
        self.assertEqual(parse_players_arg("2, 3,4"), (2, 3, 4))
        self.assertEqual(parse_decks_arg("control, package"), ("control", "package"))
        self.assertEqual(parse_policies_arg("baseline,budgeted"), ("baseline", "budgeted"))

        for bad in ("", "1", "2,5", "2,2", "2,", "two"):
            with self.assertRaises(CombatError):
                parse_players_arg(bad)
        for bad in ("", "unknown", "control,control", "control,"):
            with self.assertRaises(CombatError):
                parse_decks_arg(bad)
        for bad in ("", "unknown_policy", "baseline,baseline", ",baseline"):
            with self.assertRaises(CombatError):
                parse_policies_arg(bad)

    def test_run_match_study_rejects_invalid_bounds_and_existing_output(self):
        with tempfile.TemporaryDirectory() as tmp:
            existing = Path(tmp) / "exists"
            existing.mkdir()
            with self.assertRaises(CombatError):
                run_match_study(existing, players=(2,), decks=("control",), policies=("baseline",), seeds=1)

            fresh = Path(tmp) / "fresh"
            for kwargs in (
                {"seeds": 0},
                {"command_limit": 0},
                {"workers": 0},
                {"workers": True},
                {"players": (2, 2)},
                {"decks": ("control", "control")},
                {"policies": ("baseline", "baseline")},
            ):
                with self.assertRaises(CombatError):
                    run_match_study(
                        fresh,
                        players=kwargs.get("players", (2,)),
                        decks=kwargs.get("decks", ("control",)),
                        policies=kwargs.get("policies", ("baseline",)),
                        seeds=kwargs.get("seeds", 1),
                        command_limit=kwargs.get("command_limit", 50),
                        workers=kwargs.get("workers", 1),
                    )
            self.assertFalse(fresh.exists())

    def test_cli_study_runs_multi_config_with_verify_and_reconciles_incomplete_counts(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "study-out"
            stdout = io.StringIO()
            stderr = io.StringIO()
            with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
                code = cli.main([
                    "study",
                    "--players", "2",
                    "--decks", "control,package",
                    "--policies", "baseline",
                    "--seeds", "1",
                    "--command-limit", "50",
                    "--workers", "1",
                    "--verify",
                    "--output", str(out),
                ])
            self.assertEqual(code, 0, stderr.getvalue())
            self.assertIn("verified 4/4", stdout.getvalue())

            summary_path = out / "study_summary.json"
            md_path = out / "study_summary.md"
            self.assertTrue(summary_path.is_file())
            self.assertTrue(md_path.is_file())

            summary = json.loads(summary_path.read_text(encoding="utf-8"))
            self.assertEqual(summary["kind"], "match_study")
            self.assertEqual(summary["totals"]["configurations"], 2)
            self.assertEqual(summary["totals"]["requested_matches"], 4)
            self.assertEqual(summary["totals"]["saved_matches"], 4)
            self.assertEqual(summary["totals"]["verified_matches"], 4)
            self.assertEqual(
                summary["totals"]["completed_matches"] + summary["totals"]["incomplete_matches"],
                4,
            )
            self.assertEqual(summary["aggregate_wins_by_players"]["2"]["saved_matches"], 4)

            for row in summary["rows"]:
                cfg_dir = out / row["slug"]
                self.assertTrue((out / f"{row['slug']}.sqlite").is_file())
                cfg_summary = json.loads((cfg_dir / "summary.json").read_text(encoding="utf-8"))
                self.assertEqual(row["saved_matches"], cfg_summary["total_matches"])
                self.assertEqual(row["completed_matches"], cfg_summary["completed_matches"])
                self.assertEqual(row["incomplete_matches"], cfg_summary["incomplete_matches"])
                self.assertEqual(row["verified_matches"], cfg_summary["total_matches"])

            md = md_path.read_text(encoding="utf-8")
            self.assertIn("control/baseline", md)
            self.assertIn("choose_budgeted_move", md)
            self.assertIn("| 2 | control | baseline | 2 |", md)
            self.assertIn("| 2 | package | baseline | 2 |", md)

    def test_run_match_study_completes_real_matches_and_aggregates_wins(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "real-study"
            summary = run_match_study(
                out,
                players=(2,),
                decks=("control",),
                policies=("baseline",),
                seeds=1,
                command_limit=4000,
                workers=1,
                verify=True,
            )
            self.assertEqual(summary["totals"]["completed_matches"], 2)
            self.assertEqual(summary["totals"]["incomplete_matches"], 0)
            self.assertEqual(summary["totals"]["verified_matches"], 2)
            agg = summary["aggregate_wins_by_players"]["2"]
            self.assertEqual(sum(agg["winner_by_seat"].values()), 2)

    def test_cli_study_propagates_verification_failure_as_exit_code_2(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "fail-verify"
            stderr = io.StringIO()
            with mock.patch(
                "crucible_sim.study.verify_match_export",
                side_effect=CombatError("tampered match record"),
            ), contextlib.redirect_stderr(stderr):
                code = cli.main([
                    "study",
                    "--players", "2",
                    "--decks", "control",
                    "--policies", "baseline",
                    "--seeds", "1",
                    "--command-limit", "50",
                    "--verify",
                    "--output", str(out),
                ])
            self.assertEqual(code, 2)
            self.assertIn("tampered match record", stderr.getvalue())


if __name__ == "__main__":
    unittest.main()
