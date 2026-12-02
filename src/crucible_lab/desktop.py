"""Responsive Tk shell; all simulation work stays in a child process."""
import os
import threading
import queue
import subprocess
import sys
import tempfile
import uuid
import webbrowser
from pathlib import Path
import tkinter as tk
from tkinter import filedialog, messagebox, ttk


def batch_command(
    checkpoint, output, control, experiment, budget, limit,
    *, deck_a='aggro-curve', deck_b='defense-curve',
    policy_a='greedy-tempo', policy_b='defensive-value',
    seeds=5, turn_limit=60,
):
    if experiment not in ('matrix', 'groups', 'matches'):
        raise ValueError('Choose matrix, groups, or matches')
    prefix = [sys.executable, '--worker'] if getattr(sys, 'frozen', False) else [sys.executable, '-u', '-m', 'crucible_sim.cli']
    if experiment == 'matches':
        if int(seeds) < 1 or int(turn_limit) < 1 or int(limit) < 1:
            raise ValueError('Seeds, turn limit, and batch size must be positive')
        from crucible_content import load_starter_decks
        from crucible_sim.policies import POLICIES
        valid_decks = load_starter_decks()
        if deck_a not in valid_decks or deck_b not in valid_decks:
            raise ValueError(f'Unknown deck; choose from {sorted(valid_decks)}')
        if policy_a not in POLICIES or policy_b not in POLICIES:
            raise ValueError(f'Unknown policy; choose from {sorted(POLICIES)}')
        return prefix + [
            'matches',
            '--deck-a', deck_a, '--deck-b', deck_b,
            '--policy-a', policy_a, '--policy-b', policy_b,
            '--seeds', str(int(seeds)), '--turn-limit', str(int(turn_limit)),
            '--limit', str(int(limit)),
            '--checkpoint', str(checkpoint), '--output', str(output),
            '--control-file', str(control),
        ]
    if not 1 <= int(budget) <= 3 or int(limit) < 1:
        raise ValueError('Budget must be 1–3 and batch size must be positive')
    return prefix + ['batch',
            '--experiment', experiment, '--budget', str(budget), '--limit', str(limit),
            '--checkpoint', str(checkpoint), '--output', str(output),
            '--control-file', str(control)]


class LabWindow:
    def __init__(self, root):
        self.root = root
        self.process = None
        self.report = None
        self.closing = False
        self.root.title('The Crucible — Balance Lab')
        self.root.geometry('880x680')
        self.root.minsize(800, 580)
        self.experiment = tk.StringVar(value='matrix')
        self.budget = tk.StringVar(value='3')
        self.limit = tk.StringVar(value='100')
        self.deck_a = tk.StringVar(value='aggro-curve')
        self.deck_b = tk.StringVar(value='defense-curve')
        self.policy_a = tk.StringVar(value='greedy-tempo')
        self.policy_b = tk.StringVar(value='defensive-value')
        self.seeds = tk.StringVar(value='5')
        self.turn_limit = tk.StringVar(value='60')
        self.checkpoint = tk.StringVar()
        self.status = tk.StringVar(value='Choose a checkpoint, then Run / Resume.')
        panel = ttk.Frame(root, padding=16)
        panel.pack(fill='both', expand=True)
        ttk.Label(panel, text='Combat & partial-match experiments', font=('', 17, 'bold')).pack(anchor='w')
        ttk.Label(panel, text='Deterministic combat encounters and partial-match bot batches (test-deck-repeats; not finalized balance).').pack(anchor='w', pady=8)
        form = ttk.Frame(panel)
        form.pack(fill='x')
        self.fields = []
        deck_names = ('aggro-curve', 'balanced-curve', 'defense-curve')
        policy_names = ('random-legal', 'greedy-tempo', 'defensive-value')
        for row, (label, variable, values) in enumerate([
            ('Experiment', self.experiment, ('matrix', 'groups', 'matches')),
            ('Group resource budget', self.budget, ('1', '2', '3')),
            ('New attempts per batch', self.limit, None),
            ('Match Deck A / Policy A', None, None),
            ('Match Deck B / Policy B', None, None),
            ('Match seed pairs / Turn cap', None, None),
        ]):
            ttk.Label(form, text=label).grid(row=row, column=0, sticky='w', pady=3)
            if variable is not None:
                field = ttk.Combobox(form, textvariable=variable, values=values, state='readonly') if values else ttk.Entry(form, textvariable=variable)
                field.grid(row=row, column=1, sticky='ew', padx=10)
                self.fields.append(field)
            elif row == 3:
                pair = ttk.Frame(form)
                pair.grid(row=row, column=1, sticky='ew', padx=10)
                f1 = ttk.Combobox(pair, textvariable=self.deck_a, values=deck_names, state='readonly')
                f2 = ttk.Combobox(pair, textvariable=self.policy_a, values=policy_names, state='readonly')
                f1.pack(side='left', fill='x', expand=True, padx=(0, 6))
                f2.pack(side='left', fill='x', expand=True)
                self.fields.extend([f1, f2])
            elif row == 4:
                pair = ttk.Frame(form)
                pair.grid(row=row, column=1, sticky='ew', padx=10)
                f1 = ttk.Combobox(pair, textvariable=self.deck_b, values=deck_names, state='readonly')
                f2 = ttk.Combobox(pair, textvariable=self.policy_b, values=policy_names, state='readonly')
                f1.pack(side='left', fill='x', expand=True, padx=(0, 6))
                f2.pack(side='left', fill='x', expand=True)
                self.fields.extend([f1, f2])
            elif row == 5:
                pair = ttk.Frame(form)
                pair.grid(row=row, column=1, sticky='ew', padx=10)
                f1 = ttk.Entry(pair, textvariable=self.seeds)
                f2 = ttk.Entry(pair, textvariable=self.turn_limit)
                f1.pack(side='left', fill='x', expand=True, padx=(0, 6))
                f2.pack(side='left', fill='x', expand=True)
                self.fields.extend([f1, f2])
        ttk.Label(form, text='Checkpoint').grid(row=6, column=0, sticky='w', pady=3)
        field = ttk.Entry(form, textvariable=self.checkpoint, width=58)
        field.grid(row=6, column=1, sticky='ew', padx=10)
        self.fields.append(field)
        self.browse = ttk.Button(form, text='Choose…', command=self.choose)
        self.browse.grid(row=6, column=2)
        form.columnconfigure(1, weight=1)
        buttons = ttk.Frame(panel)
        buttons.pack(fill='x', pady=14)
        self.start_button = ttk.Button(buttons, text='Run / Resume', command=self.start)
        self.start_button.pack(side='left')
        self.pause = ttk.Button(buttons, text='Pause', command=lambda: self.stop('pause'), state='disabled')
        self.pause.pack(side='left', padx=8)
        self.cancel = ttk.Button(buttons, text='Cancel batch', command=lambda: self.stop('cancel'), state='disabled')
        self.cancel.pack(side='left')
        self.open_button = ttk.Button(buttons, text='Open latest report', command=self.open_report, state='disabled')
        self.open_button.pack(side='right')
        self.inspect_button = ttk.Button(panel, text='Inspect exported replays...', command=self.inspect_replays)
        self.inspect_button.pack(anchor='w', pady=(0, 8))
        ttk.Label(panel, textvariable=self.status, wraplength=730).pack(anchor='w')
        self.log = tk.Text(panel, height=14, wrap='word', state='disabled')
        self.log.pack(fill='both', expand=True, pady=8)
        root.protocol('WM_DELETE_WINDOW', self.close)

    def choose(self):
        path = filedialog.asksaveasfilename(title='Choose existing checkpoint to resume, or name a new one',
                                          defaultextension='.sqlite', confirmoverwrite=False,
                                          filetypes=[('SQLite checkpoint', '*.sqlite')])
        if path:
            self.checkpoint.set(path)

    def start(self):
        if self.process:
            return
        try:
            if not self.checkpoint.get().strip():
                raise ValueError('Choose a checkpoint file first')
            checkpoint = Path(self.checkpoint.get()).expanduser().resolve()
            self.temp = tempfile.TemporaryDirectory(prefix='crucible-control-')
            self.control = Path(self.temp.name) / 'control.txt'
            self.output = checkpoint.parent / 'reports' / uuid.uuid4().hex
            command = batch_command(
                checkpoint, self.output, self.control,
                self.experiment.get(), int(self.budget.get()), int(self.limit.get()),
                deck_a=self.deck_a.get(), deck_b=self.deck_b.get(),
                policy_a=self.policy_a.get(), policy_b=self.policy_b.get(),
                seeds=int(self.seeds.get()), turn_limit=int(self.turn_limit.get()),
            )
            self.log_path = Path(self.temp.name) / 'runner.log'
            self.log_file = self.log_path.open('w', encoding='utf-8')
            env = os.environ.copy()
            env["CRUCIBLE_WORKER_LOG"] = str(self.log_path)
            env["PYTHONPATH"] = str(Path(__file__).resolve().parents[1]) + os.pathsep + env.get("PYTHONPATH", "")
            self.process = subprocess.Popen(command, stdout=self.log_file, stderr=subprocess.STDOUT, env=env,
                                            creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
        except (ValueError, OSError) as exc:
            if hasattr(self, 'log_file'):
                self.log_file.close()
            if hasattr(self, 'temp'):
                self.temp.cleanup()
            messagebox.showerror('Cannot start experiment', str(exc))
            return
        for field in self.fields:
            field.configure(state='disabled')
        self.start_button.configure(state='disabled')
        self.browse.configure(state='disabled')
        self.pause.configure(state='normal')
        self.cancel.configure(state='normal')
        self.status.set('Running. Startup validates saved results before processing new jobs.')
        self.poll()

    def stop(self, request):
        if self.process:
            self.control.write_text(request, encoding='utf-8')
            self.status.set(f'{request.capitalize()} requested. Waiting for saved progress and report export.')

    def poll(self):
        text = self.log_path.read_text(encoding='utf-8', errors='replace')
        self.log.configure(state='normal')
        self.log.delete('1.0', 'end')
        self.log.insert('end', text)
        self.log.see('end')
        self.log.configure(state='disabled')
        code = self.process.poll()
        if code is None:
            self.root.after(150, self.poll)
            return
        self.process = None
        self.log_file.close()
        self.temp.cleanup()
        import json
        summary_path = self.output / 'summary.json'
        try:
            progress = json.loads(summary_path.read_text(encoding='utf-8'))['progress']
            if 'completed_matches' in progress:
                done, req, pend = progress['completed_matches'], progress['requested_matches'], progress['pending_matches']
            else:
                done, req, pend = progress['completed_combats'], progress['requested_combats'], progress['pending_combats']
            self.status.set(f"{progress['run_status'].replace('_', ' ').capitalize()}: "
                            f"{done}/{req} completed; "
                            f"{pend} pending; {progress['error_attempts']} recorded errors.")
        except (OSError, ValueError, KeyError):
            self.status.set(f'Runner stopped (exit {code}). See log for errors; saved jobs remain resumable.')
        report = self.output / 'report.html'
        if report.is_file():
            self.report = report
            self.open_button.configure(state='normal')
        for field in self.fields:
            field.configure(state='readonly' if isinstance(field, ttk.Combobox) else 'normal')
        self.start_button.configure(state='normal')
        self.browse.configure(state='normal')
        self.pause.configure(state='disabled')
        self.cancel.configure(state='disabled')
        if self.closing:
            self.root.destroy()

    def inspect_replays(self):
        directory = filedialog.askdirectory(title='Choose exported run folder',
            initialdir=str(self.report.parent) if self.report else None)
        if not directory:
            return
        self.inspect_button.configure(state='disabled')
        self.status.set('Verifying replays before opening inspector...')
        results = queue.Queue()
        def load():
            from .replay import load_replays
            try:
                results.put((load_replays(directory), None))
            except Exception as exc:
                results.put((None, str(exc)))
        threading.Thread(target=load, daemon=True).start()
        def poll_load():
            try:
                records, error = results.get_nowait()
            except queue.Empty:
                self.root.after(100, poll_load)
                return
            self.inspect_button.configure(state='normal')
            if error:
                self.status.set('Replay verification failed.')
                messagebox.showerror('Cannot inspect replays', error)
            else:
                from .replay import ReplayWindow
                ReplayWindow(self.root, records)
                self.status.set(f'Opened {len(records)} verified public combat replays.')
        self.root.after(100, poll_load)

    def open_report(self):
        if self.report:
            webbrowser.open(self.report.as_uri())

    def close(self):
        if self.process:
            self.closing = True
            self.stop('pause')
        else:
            self.root.destroy()


def main():
    root = tk.Tk()
    LabWindow(root)
    root.mainloop()


if __name__ == '__main__':
    main()
