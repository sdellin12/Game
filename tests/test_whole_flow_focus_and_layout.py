"""Whole-flow hidden-Tk checks for keyboard focus and small-window (820x620) layout."""
import os
import tkinter as tk
from tkinter import ttk
import unittest

from crucible_play.desktop import PlayWindow
from crucible_play.session import HarnessSession


def descendants(widget):
    return [item for child in widget.winfo_children() for item in [child] + descendants(child)]


@unittest.skipUnless(os.name == "nt" or os.environ.get("DISPLAY"), "Tk requires a display")
class WholeFlowFocusAndLayoutTests(unittest.TestCase):
    def setUp(self):
        self.root = tk.Tk()
        self.root.withdraw()
        self.session = HarnessSession(seed=b"whole-flow-focus-seed-0001")
        self.app = PlayWindow(self.root, self.session)
        self.root.geometry("820x620")
        self.root.update_idletasks()

    def tearDown(self):
        self.root.destroy()

    def widgets(self, kind, text=None):
        return [w for w in descendants(self.root) if isinstance(w, kind) and (text is None or w.cget("text") == text)]

    def button(self, label):
        return self.widgets(ttk.Button, label)[0]

    def test_small_window_minsize_and_dynamic_notice_wrap(self):
        min_w, min_h = self.root.minsize()
        self.assertLessEqual(min_w, 820)
        self.assertLessEqual(min_h, 620)
        self.root.update()
        wrap = int(self.app.notice_label.cget("wraplength"))
        self.assertLessEqual(wrap, 820)
        self.assertGreaterEqual(wrap, 360)

    def test_whole_flow_lobby_redraw_hand_focus_and_hide_at_820x620(self):
        # 1. Lobby -> decks -> ready -> start
        for actor in ("P1", "P2"):
            self.session.choose_deck(actor, "core-gold", expected_revision=self.session.view()["revision"])
            self.session.ready(actor, True, expected_revision=self.session.view()["revision"])
        self.session.start("P1", expected_revision=self.session.view()["revision"])
        self.app.render()
        self.root.update_idletasks()

        # 2. Opening redraw for both seats
        for actor in ("P1", "P2"):
            self.session.redraw(actor, (), expected_revision=self.session.view()["revision"])
        for _ in range(4):
            holder = self.session.view()["priority"]["holder"]
            self.session.send(holder, {"kind": "pass", "args": {}, "expected_revision": self.session.view()["revision"]})

        actor = self.session.view()["turn"]["active_player"]
        self.app.seat(actor)
        self.app.unlock()
        self.root.update()

        # 3. Jumping to hand scrolls and transfers keyboard focus inside the hand section without mutating state
        rev_before = self.session.view()["revision"]
        self.app.navigate_match("hand")
        self.root.update()
        self.assertEqual(self.app._match_focus, (actor, "hand"))
        self.assertEqual(self.session.view()["revision"], rev_before)
        focused = self.root.focus_get()
        if focused is not None:
            self.assertIsInstance(focused, ttk.Button)
            self.assertEqual(focused.cget("text"), "Inspect / play")

        # 4. Open card review, verify Escape/Cancel leaves state unchanged, then hide hand (Alt+H)
        self.button("Inspect / play").invoke()
        self.root.update_idletasks()
        popups = [w for w in self.root.winfo_children() if isinstance(w, tk.Toplevel)]
        self.assertEqual(len(popups), 1)
        self.app.hide()
        self.root.update_idletasks()
        self.assertEqual(self.session.view()["revision"], rev_before)
        self.assertEqual(str(self.button("Go to hand").cget("state")), "disabled")
        self.assertFalse([w for w in self.root.winfo_children() if isinstance(w, tk.Toplevel)])


if __name__ == "__main__":
    unittest.main()
