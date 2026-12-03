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

from crucible_play.package_eval import POLICIES


def _worker_prefix():
    return [sys.executable, '--worker'] if getattr(sys, 'frozen', False) else [sys.executable, '-u', '-m', 'crucible_sim.cli']


def _parse_positive_int(value, label):
    if isinstance(value, bool):
        raise ValueError(f'{label} must be a positive integer')
    try:
        parsed = int(value)
    except (TypeError, ValueError) as exc:
        raise ValueError(f'{label} must be a positive integer') from exc
    if parsed < 1:
        raise ValueError(f'{label} must be a positive integer')
    return parsed


def batch_command(checkpoint, output, control, experiment, budget, limit, condition='baseline', attack_mode='all', workers=1):
    if condition not in ('baseline', 'wounded', 'exhausted', 'shielded', 'mixed'):
        raise ValueError('Choose a supported group condition')
    if attack_mode not in ('all', 'subsets'):
        raise ValueError('Choose all or subsets for attacks')
    if isinstance(budget, bool):
        raise ValueError('Budget must be 1–3 and batch size must be positive')
    budget_int = int(budget)
    limit_int = _parse_positive_int(limit, 'Batch size')
    workers_int = _parse_positive_int(workers, 'Workers')
    if condition == 'mixed' and budget_int > 2:
        raise ValueError('Mixed conditions require budget 1 or 2')
    if experiment == 'matrix' and (condition != 'baseline' or attack_mode != 'all'):
        raise ValueError('Group conditions require the groups experiment')
    if experiment not in ('matrix', 'groups'):
        raise ValueError('Choose matrix or groups')
    if not 1 <= budget_int <= 3:
        raise ValueError('Budget must be 1–3 and batch size must be positive')
    return _worker_prefix() + [
        'batch',
        '--experiment', experiment, '--condition', condition, '--attack-mode', attack_mode,
        '--budget', str(budget_int), '--limit', str(limit_int), '--workers', str(workers_int),
        '--checkpoint', str(checkpoint), '--output', str(output),
        '--control-file', str(control),
    ]


def match_batch_command(checkpoint, output, control, players, deck, policy, seeds, limit, command_limit=4000, workers=1):
    if isinstance(players, bool):
        raise ValueError('Players must be 2, 3, or 4')
    try:
        players_int = int(players)
    except (TypeError, ValueError) as exc:
        raise ValueError('Players must be 2, 3, or 4') from exc
    if players_int not in (2, 3, 4):
        raise ValueError('Players must be 2, 3, or 4')
    if deck not in ('control', 'package'):
        raise ValueError('Choose control or package deck')
    if policy not in POLICIES:
        raise ValueError(f'Choose a supported policy ({", ".join(POLICIES)})')
    seeds_int = _parse_positive_int(seeds, 'Seeds')
    limit_int = _parse_positive_int(limit, 'Batch size')
    command_limit_int = _parse_positive_int(command_limit, 'Command limit')
    workers_int = _parse_positive_int(workers, 'Workers')
    return _worker_prefix() + [
        'matches',
        '--players', str(players_int), '--deck', deck, '--policy', policy,
        '--seeds', str(seeds_int), '--command-limit', str(command_limit_int),
        '--limit', str(limit_int), '--workers', str(workers_int),
        '--checkpoint', str(checkpoint), '--output', str(output),
        '--control-file', str(control),
    ]


def verify_command(directory, workers=1):
    if directory is None or not str(directory).strip():
        raise ValueError('Choose an exported report folder first')
    workers_int = _parse_positive_int(workers, 'Workers')
    return _worker_prefix() + [
        'verify', str(directory), '--workers', str(workers_int),
    ]


class LabWindow:
    def __init__(self, root):
        self.root = root
        self.process = None
        self._run_kind = None
        self.report = None
        self.closing = False
        self.root.title('The Crucible — Combat & Match Lab')
        self.root.geometry('860x640')
        self.root.minsize(780, 560)
        self.experiment = tk.StringVar(value='matrix')
        self.budget = tk.StringVar(value='3')
        self.condition = tk.StringVar(value='baseline')
        self.attack_mode = tk.StringVar(value='all')
        self.limit = tk.StringVar(value='100')
        self.workers = tk.StringVar(value='1')
        self.match_players = tk.StringVar(value='2')
        self.match_deck = tk.StringVar(value='package')
        self.match_policy = tk.StringVar(value='baseline')
        self.match_seeds = tk.StringVar(value='2')
        self.match_limit = tk.StringVar(value='10')
        self.match_command_limit = tk.StringVar(value='4000')
        self.match_workers = tk.StringVar(value='1')
        self.checkpoint = tk.StringVar()
        self.status = tk.StringVar(value='Choose a checkpoint, then Run / Resume.')
        panel = ttk.Frame(root, padding=16)
        panel.pack(fill='both', expand=True)
        ttk.Label(panel, text='Combat & Match Lab', font=('', 17, 'bold')).pack(anchor='w')
        ttk.Label(panel, text='Resumable combat enumerations and seat-rotated full-match batches on crucible_core.').pack(anchor='w', pady=6)
        self.notebook = ttk.Notebook(panel)
        self.notebook.pack(fill='x', pady=(0, 8))
        self.fields = []

        self.combat_tab = ttk.Frame(self.notebook, padding=10)
        self.notebook.add(self.combat_tab, text='Combat batch')
        for row, (label, variable, values) in enumerate([
            ('Experiment', self.experiment, ('matrix', 'groups')),
            ('Group resource budget', self.budget, ('1', '2', '3')),
            ('New attempts per batch', self.limit, None),
            ('Group condition', self.condition, ('baseline', 'wounded', 'exhausted', 'shielded', 'mixed')),
            ('Attacks', self.attack_mode, ('all', 'subsets')),
            ('Workers', self.workers, None),
        ]):
            ttk.Label(self.combat_tab, text=label).grid(row=row, column=0, sticky='w', pady=3)
            field = ttk.Combobox(self.combat_tab, textvariable=variable, values=values, state='readonly') if values else ttk.Entry(self.combat_tab, textvariable=variable)
            field.grid(row=row, column=1, sticky='ew', padx=10)
            self.fields.append(field)
        self.combat_tab.columnconfigure(1, weight=1)

        self.match_tab = ttk.Frame(self.notebook, padding=10)
        self.notebook.add(self.match_tab, text='Full-match batch')
        for row, (label, variable, values) in enumerate([
            ('Players', self.match_players, ('2', '3', '4')),
            ('Deck', self.match_deck, ('package', 'control')),
            ('Policy', self.match_policy, POLICIES),
            ('Seeds (rotations)', self.match_seeds, None),
            ('New attempts per batch', self.match_limit, None),
            ('Command limit', self.match_command_limit, None),
            ('Workers', self.match_workers, None),
        ]):
            ttk.Label(self.match_tab, text=label).grid(row=row, column=0, sticky='w', pady=3)
            field = ttk.Combobox(self.match_tab, textvariable=variable, values=values, state='readonly') if values else ttk.Entry(self.match_tab, textvariable=variable)
            field.grid(row=row, column=1, sticky='ew', padx=10)
            self.fields.append(field)
        self.match_tab.columnconfigure(1, weight=1)

        ckpt_frame = ttk.Frame(panel)
        ckpt_frame.pack(fill='x')
        ttk.Label(ckpt_frame, text='Checkpoint').grid(row=0, column=0, sticky='w')
        field = ttk.Entry(ckpt_frame, textvariable=self.checkpoint, width=58)
        field.grid(row=0, column=1, sticky='ew', padx=10)
        self.fields.append(field)
        self.browse = ttk.Button(ckpt_frame, text='Choose…', command=self.choose)
        self.browse.grid(row=0, column=2)
        ckpt_frame.columnconfigure(1, weight=1)

        buttons = ttk.Frame(panel)
        buttons.pack(fill='x', pady=12)
        self.start_button = ttk.Button(buttons, text='Run / Resume', command=self.start)
        self.start_button.pack(side='left')
        self.pause = ttk.Button(buttons, text='Pause', command=lambda: self.stop('pause'), state='disabled')
        self.pause.pack(side='left', padx=8)
        self.cancel = ttk.Button(buttons, text='Cancel batch', command=lambda: self.stop('cancel'), state='disabled')
        self.cancel.pack(side='left')
        self.open_button = ttk.Button(buttons, text='Open latest report', command=self.open_report, state='disabled')
        self.open_button.pack(side='right')
        tools = ttk.Frame(panel)
        tools.pack(fill='x', pady=(0, 8))
        self.inspect_button = ttk.Button(tools, text='Inspect exported combat replays...', command=self.inspect_replays)
        self.inspect_button.pack(side='left')
        self.verify_button = ttk.Button(tools, text='Verify exported report...', command=self.verify_report)
        self.verify_button.pack(side='left', padx=8)
        ttk.Label(panel, textvariable=self.status, wraplength=730).pack(anchor='w')
        self.log = tk.Text(panel, height=12, wrap='word', state='disabled')
        self.log.pack(fill='both', expand=True, pady=8)
        root.protocol('WM_DELETE_WINDOW', self.close)

    def active_mode(self):
        return 'matches' if self.notebook.index(self.notebook.select()) == 1 else 'combat'

    def select_mode(self, mode):
        if mode not in ('combat', 'matches'):
            raise ValueError('Mode must be combat or matches')
        self.notebook.select(1 if mode == 'matches' else 0)

    def choose(self):
        path = filedialog.asksaveasfilename(title='Choose existing checkpoint to resume, or name a new one',
                                          defaultextension='.sqlite', confirmoverwrite=False,
                                          filetypes=[('SQLite checkpoint', '*.sqlite')])
        if path:
            self.checkpoint.set(path)

    def _set_running_state(self, running, *, allow_stop=False):
        if running:
            for field in self.fields:
                field.configure(state='disabled')
            inactive = 0 if self.active_mode() == 'matches' else 1
            self.notebook.tab(inactive, state='disabled')
            self.start_button.configure(state='disabled')
            self.browse.configure(state='disabled')
            self.verify_button.configure(state='disabled')
            self.pause.configure(state='normal' if allow_stop else 'disabled')
            self.cancel.configure(state='normal' if allow_stop else 'disabled')
        else:
            for field in self.fields:
                field.configure(state='readonly' if isinstance(field, ttk.Combobox) else 'normal')
            self.notebook.tab(0, state='normal')
            self.notebook.tab(1, state='normal')
            self.start_button.configure(state='normal')
            self.browse.configure(state='normal')
            self.verify_button.configure(state='normal')
            self.pause.configure(state='disabled')
            self.cancel.configure(state='disabled')

    def start(self):
        if self.process:
            return
        temp = None
        log_file = None
        try:
            if not self.checkpoint.get().strip():
                raise ValueError('Choose a checkpoint file first')
            checkpoint = Path(self.checkpoint.get()).expanduser().resolve()
            temp = tempfile.TemporaryDirectory(prefix='crucible-control-')
            control = Path(temp.name) / 'control.txt'
            output = checkpoint.parent / 'reports' / uuid.uuid4().hex
            mode = self.active_mode()
            if mode == 'matches':
                command = match_batch_command(
                    checkpoint, output, control,
                    self.match_players.get(), self.match_deck.get(), self.match_policy.get(),
                    self.match_seeds.get(), self.match_limit.get(),
                    self.match_command_limit.get(), self.match_workers.get(),
                )
            else:
                command = batch_command(
                    checkpoint, output, control,
                    self.experiment.get(), self.budget.get(), self.limit.get(),
                    self.condition.get(), self.attack_mode.get(), self.workers.get(),
                )
            log_path = Path(temp.name) / 'runner.log'
            log_file = log_path.open('w', encoding='utf-8')
            env = os.environ.copy()
            env["CRUCIBLE_WORKER_LOG"] = str(log_path)
            env["PYTHONPATH"] = str(Path(__file__).resolve().parents[1]) + os.pathsep + env.get("PYTHONPATH", "")
            self.process = subprocess.Popen(command, stdout=log_file, stderr=subprocess.STDOUT, env=env,
                                            creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
            self._run_kind = 'batch'
            self.temp = temp
            self.control = control
            self.output = output
            self.log_path = log_path
            self.log_file = log_file
        except (ValueError, OSError) as exc:
            if log_file is not None:
                log_file.close()
            if temp is not None:
                temp.cleanup()
            messagebox.showerror('Cannot start experiment', str(exc))
            return
        self._set_running_state(True, allow_stop=True)
        self.status.set('Running. Startup validates saved results before processing new jobs.')
        self.poll()

    def verify_report(self, directory=None):
        if self.process:
            return
        if directory is None:
            directory = filedialog.askdirectory(
                title='Choose exported report folder to verify',
                initialdir=str(self.report.parent) if self.report else None,
            )
            if not directory:
                return
        temp = None
        log_file = None
        try:
            if not str(directory).strip():
                raise ValueError('Choose an exported report folder first')
            target = Path(directory).expanduser().resolve()
            workers = self.match_workers.get() if self.active_mode() == 'matches' else self.workers.get()
            command = verify_command(target, workers=workers)
            temp = tempfile.TemporaryDirectory(prefix='crucible-verify-')
            log_path = Path(temp.name) / 'verify.log'
            log_file = log_path.open('w', encoding='utf-8')
            env = os.environ.copy()
            env["CRUCIBLE_WORKER_LOG"] = str(log_path)
            env["PYTHONPATH"] = str(Path(__file__).resolve().parents[1]) + os.pathsep + env.get("PYTHONPATH", "")
            self.process = subprocess.Popen(command, stdout=log_file, stderr=subprocess.STDOUT, env=env,
                                            creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
            self._run_kind = 'verify'
            self.temp = temp
            self.control = None
            self.output = target
            self.log_path = log_path
            self.log_file = log_file
        except (ValueError, OSError) as exc:
            if log_file is not None:
                log_file.close()
            if temp is not None:
                temp.cleanup()
            messagebox.showerror('Cannot verify report', str(exc))
            return
        self._set_running_state(True, allow_stop=False)
        self.status.set(f'Verifying exported report in {target.name}...')
        self.poll()

    def stop(self, request):
        if self.process and self.control is not None:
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
        run_kind = self._run_kind
        self.process = None
        self._run_kind = None
        self.log_file.close()
        self.temp.cleanup()
        if run_kind == 'verify':
            lines = [line.strip() for line in text.splitlines() if line.strip()]
            detail = lines[-1] if lines else ''
            if code == 0:
                self.status.set(detail or 'Exported report verified.')
            else:
                suffix = f': {detail}' if detail else ''
                self.status.set(f'Verification failed (exit {code}){suffix}')
        else:
            import json
            summary_path = self.output / 'summary.json'
            try:
                progress = json.loads(summary_path.read_text(encoding='utf-8'))['progress']
                status_label = progress['run_status'].replace('_', ' ').capitalize()
                if 'requested_jobs' in progress:
                    self.status.set(
                        f"{status_label}: {progress['saved_jobs']}/{progress['requested_jobs']} saved "
                        f"({progress['completed_matches']} finished matches); "
                        f"{progress['pending_jobs']} pending; {progress['error_attempts']} recorded errors."
                    )
                else:
                    self.status.set(
                        f"{status_label}: {progress['completed_combats']}/{progress['requested_combats']} completed; "
                        f"{progress['pending_combats']} pending; {progress['error_attempts']} recorded errors."
                    )
            except (OSError, ValueError, KeyError):
                self.status.set(f'Runner stopped (exit {code}). See log for errors; saved jobs remain resumable.')
            report = self.output / 'report.html'
            if report.is_file():
                self.report = report
                self.open_button.configure(state='normal')
        self._set_running_state(False)
        if self.closing:
            self.root.destroy()

    def inspect_replays(self):
        directory = filedialog.askdirectory(title='Choose exported run folder',
            initialdir=str(self.report.parent) if self.report else None)
        if not directory:
            return
        try:
            raw_workers = self.match_workers.get() if self.active_mode() == 'matches' else self.workers.get()
            workers = _parse_positive_int(raw_workers, 'Workers')
        except ValueError as exc:
            messagebox.showerror('Cannot inspect replays', str(exc))
            return
        self.inspect_button.configure(state='disabled')
        self.status.set('Verifying replays before opening inspector...')
        results = queue.Queue()
        def load():
            from .replay import load_replays
            try:
                results.put((load_replays(directory, workers=workers), None))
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
                from .replay import ReplayWindow, is_match_record
                ReplayWindow(self.root, records)
                if records and is_match_record(records[0]):
                    self.status.set(f'Opened {len(records)} verified full-match records.')
                else:
                    self.status.set(f'Opened {len(records)} verified public combat replays.')
        self.root.after(100, poll_load)

    def open_report(self):
        if self.report:
            webbrowser.open(self.report.as_uri())

    def close(self):
        if self.process:
            self.closing = True
            if self._run_kind == 'verify':
                self.process.terminate()
                self.status.set('Closing after cancelling report verification.')
            else:
                self.stop('pause')
        else:
            self.root.destroy()


def main():
    root = tk.Tk()
    LabWindow(root)
    root.mainloop()


if __name__ == '__main__':
    main()
