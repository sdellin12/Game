import json
import tempfile
import time
import tkinter as tk
import unittest
from pathlib import Path

from crucible_core import MatchError
from crucible_lab.desktop import LabWindow, batch_command
from crucible_lab.replay import ReplayWindow, load_replays
from crucible_sim.cli import main as cli_main


class DesktopMatchTests(unittest.TestCase):
    def test_batch_command_matches_and_validation(self):
        cmd = batch_command(
            Path("c.sqlite"), Path("out"), Path("ctrl.txt"),
            "matches", 3, 10,
            deck_a="aggro-curve", deck_b="defense-curve",
            policy_a="greedy-tempo", policy_b="defensive-value",
            seeds=2, turn_limit=40,
        )
        self.assertIn("matches", cmd)
        self.assertIn("--seeds", cmd)
        self.assertIn("2", cmd)
        self.assertIn("--turn-limit", cmd)
        self.assertIn("40", cmd)

        with self.assertRaises(ValueError):
            batch_command(Path("c.sqlite"), Path("out"), Path("ctrl.txt"), "matches", 3, 10, deck_a="bogus")
        with self.assertRaises(ValueError):
            batch_command(Path("c.sqlite"), Path("out"), Path("ctrl.txt"), "matches", 3, 10, policy_b="bogus")
        with self.assertRaises(ValueError):
            batch_command(Path("c.sqlite"), Path("out"), Path("ctrl.txt"), "matches", 3, 10, seeds=0)

    def test_desktop_runs_match_batch_in_child_process_and_opens_replay_inspector(self):
        with tempfile.TemporaryDirectory() as tmp:
            root_dir = Path(tmp)
            ckpt = root_dir / "desktop_matches.sqlite"
            tk_root = tk.Tk()
            tk_root.withdraw()
            try:
                app = LabWindow(tk_root)
                app.experiment.set("matches")
                app.deck_a.set("aggro-curve")
                app.deck_b.set("defense-curve")
                app.policy_a.set("greedy-tempo")
                app.policy_b.set("defensive-value")
                app.seeds.set("1")
                app.turn_limit.set("40")
                app.limit.set("2")
                app.checkpoint.set(str(ckpt))
                app.start()

                deadline = time.monotonic() + 20.0
                while app.process is not None and time.monotonic() < deadline:
                    tk_root.update()
                    time.sleep(0.05)
                tk_root.update()

                self.assertIsNone(app.process)
                self.assertIsNotNone(app.report)
                self.assertTrue(app.report.is_file())
                self.assertIn("2/2 completed", app.status.get())

                # Load and verify match replays + step navigation in ReplayWindow
                records = load_replays(app.report.parent)
                self.assertEqual(len(records), 2)
                win = ReplayWindow(tk_root, records)
                tk_root.update()
                self.assertTrue(win.match_mode)
                initial_step = win._current_step_idx
                self.assertGreater(initial_step, 0)
                win.step_by(-1)
                self.assertEqual(win._current_step_idx, initial_step - 1)
                win.step_by(1)
                self.assertEqual(win._current_step_idx, initial_step)
                detail = win.detail.get("1.0", "end")
                self.assertIn("partial-match public replay", detail)
                self.assertIn("private hands & decks hidden", detail)
                win.window.destroy()

                # Tamper with exported match results -> load_replays must reject
                results_file = app.report.parent / "results.jsonl"
                lines = results_file.read_text(encoding="utf-8").splitlines()
                bad = json.loads(lines[0])
                bad["replay"]["seed"] += 1
                lines[0] = json.dumps(bad)
                results_file.write_text("\n".join(lines) + "\n", encoding="utf-8")
                with self.assertRaises(MatchError):
                    load_replays(app.report.parent)
            finally:
                tk_root.destroy()


if __name__ == "__main__":
    unittest.main()
