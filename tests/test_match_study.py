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
    STUDY_CSV_FIELDS,
    parse_decks_arg,
    parse_players_arg,
    parse_policies_arg,
    render_study_csv,
    render_study_html,
    render_study_markdown,
    run_match_study,
    verify_study_export,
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

    def test_verify_study_export_and_cli_verify_valid_and_workers(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "verify-study"
            run_match_study(
                out,
                players=(2,),
                decks=("control", "package"),
                policies=("baseline",),
                seeds=1,
                command_limit=50,
                workers=1,
                verify=False,
            )
            self.assertEqual(verify_study_export(out, workers=1), 4)
            self.assertEqual(verify_study_export(out, workers=2), 4)

            stdout = io.StringIO()
            stderr = io.StringIO()
            with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
                code = cli.main(["verify", str(out), "--workers", "2"])
            self.assertEqual(code, 0, stderr.getvalue())
            self.assertIn("Verified 4 deterministic study match records.", stdout.getvalue())

            for bad_workers in (0, -1, True):
                with self.assertRaises(CombatError):
                    verify_study_export(out, workers=bad_workers)

    def test_verify_study_export_rejects_tampering_and_invalid_structures(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp) / "study"
            run_match_study(
                base,
                players=(2,),
                decks=("control",),
                policies=("baseline",),
                seeds=1,
                command_limit=50,
                workers=1,
                verify=True,
            )
            summary_path = base / "study_summary.json"
            md_path = base / "study_summary.md"
            orig_summary = summary_path.read_text(encoding="utf-8")
            orig_md = md_path.read_text(encoding="utf-8")

            # 1. Tampered markdown report
            md_path.write_text(orig_md + "\ntampered\n", encoding="utf-8")
            with self.assertRaises(CombatError):
                verify_study_export(base)
            md_path.write_text(orig_md, encoding="utf-8")

            # 2. Tampered totals in study_summary.json
            tampered = json.loads(orig_summary)
            tampered["totals"]["saved_matches"] = 999
            summary_path.write_text(json.dumps(tampered), encoding="utf-8")
            with self.assertRaises(CombatError):
                verify_study_export(base)

            # 3. Tampered aggregate_wins_by_players
            tampered = json.loads(orig_summary)
            tampered["aggregate_wins_by_players"]["2"]["saved_matches"] = 999
            summary_path.write_text(json.dumps(tampered), encoding="utf-8")
            with self.assertRaises(CombatError):
                verify_study_export(base)

            # 4. Path-traversal slug rejected
            tampered = json.loads(orig_summary)
            tampered["rows"][0]["slug"] = "../escape"
            summary_path.write_text(json.dumps(tampered), encoding="utf-8")
            with self.assertRaises(CombatError):
                verify_study_export(base)

            # 5. Mismatched coverage version rejected
            tampered = json.loads(orig_summary)
            tampered["coverage_version"] = -1
            summary_path.write_text(json.dumps(tampered), encoding="utf-8")
            with self.assertRaises(CombatError):
                verify_study_export(base)

            # Restore summary and tamper a child match record
            summary_path.write_text(orig_summary, encoding="utf-8")
            child_results = base / "p2-control-baseline" / "results.jsonl"
            records = [json.loads(line) for line in child_results.read_text(encoding="utf-8").splitlines() if line.strip()]
            records[0]["result_hash"] = "tampered"
            child_results.write_text("\n".join(json.dumps(r) for r in records) + "\n", encoding="utf-8")
            with self.assertRaises(CombatError):
                verify_study_export(base)

            stderr = io.StringIO()
            with contextlib.redirect_stderr(stderr):
                code = cli.main(["verify", str(base)])
            self.assertEqual(code, 2)

            # Empty folder rejected fail-closed by CLI verify
            empty = Path(tmp) / "empty"
            empty.mkdir()
            stderr = io.StringIO()
            with contextlib.redirect_stderr(stderr):
                code = cli.main(["verify", str(empty)])
            self.assertEqual(code, 2)
            self.assertIn("manifest.json", stderr.getvalue())

    def test_verify_study_export_rejects_omitted_configuration_row_with_recomputed_summary(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "omitted-row-study"
            run_match_study(
                out,
                players=(2,),
                decks=("control", "package"),
                policies=("baseline",),
                seeds=1,
                command_limit=50,
                workers=1,
                verify=True,
            )
            summary_path = out / "study_summary.json"
            md_path = out / "study_summary.md"
            summary = json.loads(summary_path.read_text(encoding="utf-8"))
            # Drop one configuration row and consistently recompute totals, aggregates, and markdown
            kept = summary["rows"][:1]
            row = kept[0]
            summary["rows"] = kept
            summary["totals"] = {
                "configurations": 1,
                "requested_matches": row["requested_matches"],
                "saved_matches": row["saved_matches"],
                "completed_matches": row["completed_matches"],
                "incomplete_matches": row["incomplete_matches"],
                "rules_draws": row["rules_draws"],
                "verified_matches": row["verified_matches"],
                "failed_jobs_pending_retry": row["failed_jobs_pending_retry"],
            }
            summary["aggregate_wins_by_players"] = {
                "2": {
                    "saved_matches": row["saved_matches"],
                    "completed_matches": row["completed_matches"],
                    "incomplete_matches": row["incomplete_matches"],
                    "winner_by_seat": dict(row["winner_by_seat"]),
                }
            }
            summary_path.write_text(json.dumps(summary, indent=2), encoding="utf-8")
            md_path.write_text(render_study_markdown(summary), encoding="utf-8")

            with self.assertRaisesRegex(CombatError, "missing expected configurations"):
                verify_study_export(out, workers=1)

    def test_study_exports_and_verifies_html_and_csv_fail_closed(self):
        import csv

        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "html-csv-study"
            summary = run_match_study(
                out,
                players=(2,),
                decks=("control", "package"),
                policies=("baseline",),
                seeds=1,
                command_limit=50,
                workers=1,
                verify=True,
            )
            csv_path = out / "study_summary.csv"
            html_path = out / "report.html"
            self.assertTrue(csv_path.is_file())
            self.assertTrue(html_path.is_file())

            # Validate CSV columns and rows
            parsed_csv = list(csv.DictReader(csv_path.read_text(encoding="utf-8").splitlines()))
            self.assertEqual(tuple(parsed_csv[0].keys()), STUDY_CSV_FIELDS)
            self.assertEqual(len(parsed_csv), 2)
            self.assertEqual(parsed_csv[0]["slug"], "p2-control-baseline")
            self.assertEqual(parsed_csv[0]["p3_wins"], "")
            self.assertEqual(parsed_csv[0]["p4_wins"], "")
            self.assertEqual(parsed_csv[0]["verified_matches"], "2")

            # Validate standalone HTML contains relative child report links and limits
            orig_html = html_path.read_text(encoding="utf-8")
            self.assertIn("href='p2-control-baseline/report.html'", orig_html)
            self.assertIn("href='p2-package-baseline/report.html'", orig_html)
            self.assertIn("Crucible full-match study report", orig_html)

            # Verify HTML escaping on untrusted/special characters
            escaped_summary = json.loads(json.dumps(summary))
            escaped_summary["methodology_note"] = "Notes <script>alert('x')</script> & more"
            rendered_escaped = render_study_html(escaped_summary)
            self.assertNotIn("<script>", rendered_escaped)
            self.assertIn("&lt;script&gt;alert(&#x27;x&#x27;)&lt;/script&gt; &amp; more", rendered_escaped)

            # Tampered or missing CSV must fail closed
            orig_csv = csv_path.read_text(encoding="utf-8")
            csv_path.write_text(orig_csv + "extra,row\n", encoding="utf-8")
            with self.assertRaisesRegex(CombatError, "study_summary.csv"):
                verify_study_export(out, workers=1)
            csv_path.unlink()
            with self.assertRaisesRegex(CombatError, "study_summary.csv"):
                verify_study_export(out, workers=1)
            csv_path.write_text(orig_csv, encoding="utf-8")

            # Tampered or missing HTML must fail closed
            html_path.write_text(orig_html + "<!-- tampered -->", encoding="utf-8")
            with self.assertRaisesRegex(CombatError, "report.html"):
                verify_study_export(out, workers=1)
            html_path.unlink()
            with self.assertRaisesRegex(CombatError, "report.html"):
                verify_study_export(out, workers=1)
            html_path.write_text(orig_html, encoding="utf-8")

            # Restored study passes cleanly
            self.assertEqual(verify_study_export(out, workers=1), 4)
            self.assertEqual(render_study_csv(summary), orig_csv)

    def test_study_pause_and_resume_reuses_checkpoints_without_recomputation(self):
        import sqlite3
        from contextlib import closing

        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "resumable-study"
            # Pause after config 1 finishes (config 1 has 2 matches -> 2 job completions + control checks)
            # Trigger pause right before config 2 starts.
            ctrl_file = Path(tmp) / "control.txt"
            configs_seen = []

            def pause_after_first_config():
                if (out / "p2-control-baseline" / "summary.json").is_file():
                    return "pause"
                return None

            paused = run_match_study(
                out,
                players=(2,),
                decks=("control", "package"),
                policies=("baseline",),
                seeds=1,
                command_limit=50,
                workers=1,
                verify=True,
                control=pause_after_first_config,
                progress=configs_seen.append,
            )
            self.assertEqual(paused["run_status"], "paused")
            self.assertEqual(paused["totals"]["saved_matches"], 2)
            self.assertEqual(paused["totals"]["requested_matches"], 4)
            self.assertEqual(verify_study_export(out, workers=1), 2)
            self.assertIn("Status: **paused**", (out / "study_summary.md").read_text(encoding="utf-8"))

            # Record attempt count in config 1's SQLite checkpoint before resume
            ckpt1 = out / "p2-control-baseline.sqlite"
            with closing(sqlite3.connect(ckpt1)) as db:
                attempts_before = db.execute("SELECT COUNT(*) FROM attempts").fetchone()[0]
            self.assertEqual(attempts_before, 2)

            # Without --resume, existing output is still rejected
            with self.assertRaises(CombatError):
                run_match_study(
                    out, players=(2,), decks=("control", "package"), policies=("baseline",),
                    seeds=1, command_limit=50, resume=False,
                )

            # Resume via CLI --resume to completion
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
                    "--resume",
                    "--output", str(out),
                ])
            self.assertEqual(code, 0, stderr.getvalue())
            self.assertIn("Study completed: 4/4 saved", stdout.getvalue())
            self.assertEqual(verify_study_export(out, workers=1), 4)

            # Config 1 must not have been recomputed on resume
            with closing(sqlite3.connect(ckpt1)) as db:
                attempts_after = db.execute("SELECT COUNT(*) FROM attempts").fetchone()[0]
            self.assertEqual(attempts_after, attempts_before)

            # Resumed output matches a fresh uninterrupted study's per-config results
            fresh = Path(tmp) / "fresh-study"
            fresh_summary = run_match_study(
                fresh, players=(2,), decks=("control", "package"), policies=("baseline",),
                seeds=1, command_limit=50, workers=1, verify=True,
            )
            resumed_summary = json.loads((out / "study_summary.json").read_text(encoding="utf-8"))
            self.assertEqual(resumed_summary, fresh_summary)
            self.assertFalse(ctrl_file.exists())

    def test_cli_study_cancel_returns_130_and_resume_rejects_mismatches(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "cancel-study"
            ctrl = Path(tmp) / "control.txt"
            ctrl.write_text("cancel\n", encoding="utf-8")

            stdout = io.StringIO()
            stderr = io.StringIO()
            with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
                code = cli.main([
                    "study",
                    "--players", "2",
                    "--decks", "control",
                    "--policies", "baseline",
                    "--seeds", "1",
                    "--command-limit", "50",
                    "--control-file", str(ctrl),
                    "--output", str(out),
                ])
            self.assertEqual(code, 130, stderr.getvalue())
            summary = json.loads((out / "study_summary.json").read_text(encoding="utf-8"))
            self.assertEqual(summary["run_status"], "cancelled")
            self.assertEqual(summary["totals"]["saved_matches"], 0)
            self.assertEqual(verify_study_export(out, workers=1), 0)

            # Parameter mismatches reject --resume fail-closed
            for bad_kwargs in (
                {"players": (3,)},
                {"decks": ("package",)},
                {"policies": ("budgeted",)},
                {"seeds": 2},
                {"command_limit": 60},
            ):
                with self.assertRaisesRegex(CombatError, "cannot resume study"):
                    run_match_study(
                        out,
                        players=bad_kwargs.get("players", (2,)),
                        decks=bad_kwargs.get("decks", ("control",)),
                        policies=bad_kwargs.get("policies", ("baseline",)),
                        seeds=bad_kwargs.get("seeds", 1),
                        command_limit=bad_kwargs.get("command_limit", 50),
                        resume=True,
                    )

            # Invalid control file rejects fail-closed with exit code 2
            ctrl.write_text("stop-now", encoding="utf-8")
            stderr = io.StringIO()
            with contextlib.redirect_stderr(stderr):
                bad_code = cli.main([
                    "study", "--players", "2", "--decks", "control", "--policies", "baseline",
                    "--seeds", "1", "--command-limit", "50", "--control-file", str(ctrl),
                    "--resume", "--output", str(out),
                ])
            self.assertEqual(bad_code, 2)

            # Clearing control file and resuming finishes the cancelled study cleanly
            ctrl.write_text("", encoding="utf-8")
            stdout = io.StringIO()
            stderr = io.StringIO()
            with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
                done_code = cli.main([
                    "study", "--players", "2", "--decks", "control", "--policies", "baseline",
                    "--seeds", "1", "--command-limit", "50", "--control-file", str(ctrl),
                    "--verify", "--resume", "--output", str(out),
                ])
            self.assertEqual(done_code, 0, stderr.getvalue())
            self.assertEqual(verify_study_export(out, workers=1), 2)

            # resume=True on a nonexistent directory must fail closed without creating it
            missing = Path(tmp) / "does-not-exist"
            with self.assertRaisesRegex(CombatError, "does not exist"):
                run_match_study(
                    missing, players=(2,), decks=("control",), policies=("baseline",),
                    seeds=1, command_limit=50, resume=True,
                )
            self.assertFalse(missing.exists())

            # Falsified run_status (even with regenerated md/csv/html) must fail closed in verify_study_export
            summary_path = out / "study_summary.json"
            tampered = json.loads(summary_path.read_text(encoding="utf-8"))
            self.assertEqual(tampered["run_status"], "completed")
            tampered["run_status"] = "paused"
            summary_path.write_text(json.dumps(tampered, indent=2), encoding="utf-8")
            (out / "study_summary.md").write_text(render_study_markdown(tampered), encoding="utf-8")
            (out / "study_summary.csv").write_text(render_study_csv(tampered), encoding="utf-8", newline="\n")
            (out / "report.html").write_text(render_study_html(tampered), encoding="utf-8", newline="\n")
            with self.assertRaisesRegex(CombatError, "run_status"):
                verify_study_export(out, workers=1)

            # Mutating BOTH child progress.run_status and aggregate run_status on a completed child must also fail closed
            child_summary_path = out / "p2-control-baseline" / "summary.json"
            child_summary = json.loads(child_summary_path.read_text(encoding="utf-8"))
            child_summary["progress"]["run_status"] = "paused"
            child_summary_path.write_text(json.dumps(child_summary, indent=2), encoding="utf-8")
            with self.assertRaisesRegex(CombatError, "contradicts completed progress"):
                verify_study_export(out, workers=1)

            # Invalid child run_status string must also fail closed
            child_summary["progress"]["run_status"] = "bogus"
            child_summary_path.write_text(json.dumps(child_summary, indent=2), encoding="utf-8")
            with self.assertRaisesRegex(CombatError, "invalid child run_status"):
                verify_study_export(out, workers=1)

    def test_compare_studies_cli_and_fail_closed_checks(self):
        from crucible_sim.study import compare_study_exports, render_study_comparison_markdown

        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp) / "study-a"
            cand = Path(tmp) / "study-b"
            other = Path(tmp) / "study-other"
            diff_out = Path(tmp) / "diff-out"

            run_match_study(
                base, players=(2,), decks=("control",), policies=("baseline",),
                seeds=1, command_limit=50, workers=1, verify=True,
            )
            run_match_study(
                cand, players=(2,), decks=("control",), policies=("baseline",),
                seeds=1, command_limit=50, workers=1, verify=True,
            )
            run_match_study(
                other, players=(2,), decks=("package",), policies=("baseline",),
                seeds=1, command_limit=50, workers=1, verify=True,
            )

            # Identical studies yield zero deltas and pass --verify
            cmp_data = compare_study_exports(base, cand, verify=True, workers=1)
            self.assertEqual(cmp_data["kind"], "match_study_comparison")
            self.assertEqual(cmp_data["totals_delta"]["experimental_seat_wins_delta"], 0)
            self.assertEqual(cmp_data["rows"][0]["mean_turns_delta"], 0.0)
            self.assertIn("p2-control-baseline", render_study_comparison_markdown(cmp_data))

            # CLI --output writes comparison.json and comparison.md
            stdout = io.StringIO()
            stderr = io.StringIO()
            with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
                code = cli.main([
                    "compare-studies", "--baseline", str(base), "--candidate", str(cand),
                    "--verify", "--workers", "1", "--output", str(diff_out),
                ])
            self.assertEqual(code, 0, stderr.getvalue())
            self.assertTrue((diff_out / "comparison.json").is_file())
            self.assertTrue((diff_out / "comparison.md").is_file())

            # CLI stdout mode works without --output
            stdout2 = io.StringIO()
            with contextlib.redirect_stdout(stdout2):
                code2 = cli.main(["compare-studies", "--baseline", str(base), "--candidate", str(cand)])
            self.assertEqual(code2, 0)
            self.assertIn("# Combat Lab Study Comparison", stdout2.getvalue())

            # Mismatched configuration sets fail closed
            with self.assertRaisesRegex(CombatError, "configuration sets differ"):
                compare_study_exports(base, other)

            # Tampered candidate fails closed when verify=True
            (cand / "study_summary.md").write_text("tampered\n", encoding="utf-8")
            with self.assertRaises(CombatError):
                compare_study_exports(base, cand, verify=True, workers=1)

            # Malformed rows (e.g., rows: [null]) fail closed with CombatError in API and exit code 2 in CLI
            malformed = Path(tmp) / "malformed-study"
            malformed.mkdir()
            (malformed / "study_summary.json").write_text(
                json.dumps({
                    "kind": "match_study",
                    "rows": [None],
                    "totals": {
                        "saved_matches": 0,
                        "completed_matches": 0,
                        "incomplete_matches": 0,
                        "rules_draws": 0,
                    },
                }),
                encoding="utf-8",
            )
            with self.assertRaisesRegex(CombatError, "non-object row"):
                compare_study_exports(base, malformed)
            stderr_bad = io.StringIO()
            with contextlib.redirect_stderr(stderr_bad):
                bad_rc = cli.main(["compare-studies", "--baseline", str(base), "--candidate", str(malformed)])
            self.assertEqual(bad_rc, 2)
            self.assertIn("non-object row", stderr_bad.getvalue())

    def test_compare_studies_rejects_mismatched_identity_and_invalid_numeric_domains(self):
        from crucible_sim.study import compare_study_exports

        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp) / "study-base"
            bad = Path(tmp) / "study-bad"
            bad.mkdir()

            run_match_study(
                base, players=(2,), decks=("control",), policies=("baseline",),
                seeds=1, command_limit=50, workers=1, verify=True,
            )
            template_text = (base / "study_summary.json").read_text(encoding="utf-8")
            template = json.loads(template_text)

            def write_candidate_json(data: dict) -> None:
                (bad / "study_summary.json").write_text(json.dumps(data), encoding="utf-8")

            def assert_rejected(label: str) -> None:
                with self.subTest(case=label):
                    with self.assertRaises(CombatError):
                        compare_study_exports(base, bad)
                    stderr_buf = io.StringIO()
                    with contextlib.redirect_stderr(stderr_buf):
                        rc = cli.main(["compare-studies", "--baseline", str(base), "--candidate", str(bad)])
                    self.assertEqual(rc, 2)
                    self.assertTrue(stderr_buf.getvalue().strip())

            # 1. Identity/slug mismatch when verify=False
            mismatch = json.loads(template_text)
            mismatch["rows"][0]["deck"] = "package"
            write_candidate_json(mismatch)
            assert_rejected("slug-deck-mismatch")

            # 2. Unsupported deck and policy values
            for key in ("deck", "policy"):
                unsupported = json.loads(template_text)
                unsupported["rows"][0][key] = "unknown"
                write_candidate_json(unsupported)
                assert_rejected(f"unsupported-{key}")

            # 3. Negative and impossible counts
            def edit_row(**updates):
                doc = json.loads(template_text)
                doc["rows"][0].update(updates)
                return doc

            for case_name, payload in (
                ("negative-saved_matches", edit_row(saved_matches=-1)),
                ("negative-experimental_seat_wins", edit_row(experimental_seat_wins=-1)),
                ("negative-incomplete_matches", edit_row(incomplete_matches=-1)),
                ("negative-winner_by_seat", edit_row(winner_by_seat={"P1": -1, "P2": 0})),
                ("impossible-experimental_seat_wins", edit_row(experimental_seat_wins=1)),
            ):
                write_candidate_json(payload)
                assert_rejected(case_name)

            neg_totals = json.loads(template_text)
            neg_totals["totals"]["saved_matches"] = -1
            write_candidate_json(neg_totals)
            assert_rejected("negative-totals-saved_matches")

            # 4. Non-finite (NaN / Infinity / -Infinity) and negative mean_turns
            mean_val = template["rows"][0]["mean_turns"]
            mean_token = f'"mean_turns": {json.dumps(mean_val)}'
            self.assertIn(mean_token, template_text)
            for nonfinite in ("NaN", "Infinity", "-Infinity"):
                (bad / "study_summary.json").write_text(
                    template_text.replace(mean_token, f'"mean_turns": {nonfinite}', 1),
                    encoding="utf-8",
                )
                assert_rejected(f"nonfinite-{nonfinite}")

            write_candidate_json(edit_row(mean_turns=-1.5))
            assert_rejected("negative-mean_turns")


if __name__ == "__main__":
    unittest.main()
