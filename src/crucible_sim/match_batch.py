"""Resumable SQLite full-match batch runner and reports on the real crucible_core engine."""

from concurrent.futures import ProcessPoolExecutor
from concurrent.futures.process import BrokenProcessPool
from contextlib import closing
import csv
from datetime import datetime, timezone
import hashlib
import html
import json
import os
import platform
import sqlite3
from pathlib import Path

from crucible_content.practice import pack_hash
from crucible_core import CombatError
from crucible_core.coverage import MATCH_COVERAGE
from crucible_play.package_eval import POLICIES, evaluate_game, study_content
from crucible_play.persistence import runtime_fingerprint
from .cli import canonical, digest

MATCH_BATCH_SCHEMA = 1
_MAX_WINDOWS_WORKERS = 61


def _platform_max_workers() -> int:
    if os.name == "nt":
        return _MAX_WINDOWS_WORKERS
    return max(1, (os.cpu_count() or 1) * 4)


def _execute_match_job(job: dict, fp: str) -> tuple[str, str | None, str | None]:
    """Top-level picklable worker for Windows spawn ProcessPoolExecutor."""
    try:
        return "completed", canonical(run_match_job(job, fp=fp)), None
    except Exception as exc:
        return "error", None, f"{type(exc).__name__}: {exc}"


def _commit_match_attempt(
    db: sqlite3.Connection,
    ordinal: int,
    status: str,
    record: str | None,
    error: str | None,
) -> None:
    if status == "completed" and record is not None:
        db.execute("INSERT INTO results VALUES (?, ?)", (ordinal, record))
    db.execute(
        "INSERT INTO attempts (ordinal, status, error, recorded_at) VALUES (?, ?, ?, ?)",
        (ordinal, status, error, datetime.now(timezone.utc).isoformat()),
    )
    db.commit()


def _module_bytes(module) -> bytes:
    source = Path(module.__file__)
    if source.suffix == ".py" and source.is_file():
        return source.read_bytes()
    import marshal
    return marshal.dumps(module.__loader__.get_code(module.__name__))


def match_runtime_fingerprint() -> str:
    """Fingerprint covering core runtime, evaluator, policies, and study content."""
    import crucible_content.practice as practice_mod
    import crucible_play.opponent as opp_mod
    import crucible_play.package_eval as eval_mod
    import crucible_play.package_opponent as pkg_opp_mod
    import crucible_play.session as session_mod
    import crucible_play.tactics as tactics_mod

    pool, decks = study_content()
    h = hashlib.sha256()
    h.update(runtime_fingerprint().encode("utf-8"))
    for mod in (practice_mod, session_mod, eval_mod, opp_mod, pkg_opp_mod, tactics_mod):
        h.update(_module_bytes(mod))
    h.update(pack_hash(pool).encode("utf-8"))
    h.update(canonical(decks).encode("utf-8"))
    return h.hexdigest()


def build_match_jobs(
    players: int = 2,
    seeds: list[str] | tuple[str, ...] = ("match-0",),
    deck: str = "package",
    policy: str = "baseline",
    command_limit: int = 4000,
) -> list[dict]:
    """Generate balanced seat-rotation jobs across every seat P1..P{players} for each seed."""
    if type(players) is not int or players not in (2, 3, 4):
        raise CombatError("players must be 2, 3, or 4")
    if deck not in ("control", "package"):
        raise CombatError("deck must be 'control' or 'package'")
    if policy not in POLICIES:
        raise CombatError(f"unknown policy {policy!r}; choose from {POLICIES}")
    if type(command_limit) is not int or command_limit < 1:
        raise CombatError("command_limit must be a positive integer")
    if not seeds:
        raise CombatError("at least one seed is required")
    if len(set(seeds)) != len(seeds):
        raise CombatError("duplicate seeds are not allowed")

    seats = tuple(f"P{i + 1}" for i in range(players))
    jobs: list[dict] = []
    for seed in seeds:
        if not isinstance(seed, str) or not seed:
            raise CombatError(f"seed must be a nonempty string: {seed!r}")
        for seat in seats:
            jobs.append({
                "players": players,
                "seed": seed,
                "seat": seat,
                "deck": deck,
                "policy": policy,
                "command_limit": command_limit,
            })
    return jobs


def _expected_job_id(job: dict, fp: str | None = None) -> str:
    return digest({"runtime": match_runtime_fingerprint() if fp is None else fp, "job": job})


def run_match_job(job: dict, *, fp: str | None = None) -> dict:
    """Execute one full match through crucible_play.package_eval.evaluate_game."""
    raw = evaluate_game(
        players=job["players"],
        seed=job["seed"],
        seat=job["seat"],
        deck=job["deck"],
        policy=job["policy"],
        limit=job["command_limit"],
    )
    normalized = json.loads(canonical(raw))
    job_id = _expected_job_id(job, fp)
    return {
        "schema_version": MATCH_BATCH_SCHEMA,
        "job_id": job_id,
        "status": "completed_match",
        "job": job,
        "result": normalized,
        "result_hash": digest(normalized),
    }


def _validate_saved_record(raw_record: str, expected_job: dict, fp: str) -> None:
    try:
        rec = json.loads(raw_record)
    except json.JSONDecodeError as exc:
        raise CombatError("corrupt checkpoint record JSON") from exc
    if not isinstance(rec, dict):
        raise CombatError("checkpoint record must be a JSON object")
    expected_keys = {"schema_version", "job_id", "status", "job", "result", "result_hash"}
    if set(rec.keys()) != expected_keys:
        raise CombatError("checkpoint record envelope mismatch")
    if rec["schema_version"] != MATCH_BATCH_SCHEMA or rec["status"] != "completed_match":
        raise CombatError("checkpoint record schema/status mismatch")
    if rec["job"] != expected_job:
        raise CombatError("checkpoint record job mismatch")
    if rec["job_id"] != _expected_job_id(expected_job, fp):
        raise CombatError("checkpoint record job_id mismatch")
    if rec["result_hash"] != digest(rec["result"]):
        raise CombatError("checkpoint record result_hash mismatch")
    if raw_record != canonical(rec):
        raise CombatError("checkpoint record non-canonical encoding")


def run_match_batch(
    path: Path,
    jobs: list[dict],
    limit: int = 100,
    *,
    progress=None,
    control=None,
    workers: int = 1,
) -> list[dict]:
    """Run or resume a bounded full-match batch with atomic SQLite Checkpoints."""
    if type(limit) is not int or limit < 1:
        raise CombatError("limit must be a positive integer")
    if type(workers) is not int or workers < 1:
        raise CombatError("workers must be a positive integer")
    if len({digest(j) for j in jobs}) != len(jobs):
        raise CombatError("duplicate match jobs are not allowed")
    fp = match_runtime_fingerprint()
    path.parent.mkdir(parents=True, exist_ok=True)
    pin = canonical({
        "schema": MATCH_BATCH_SCHEMA,
        "kind": "matches",
        "runtime": fp,
        "jobs": digest(jobs),
    })

    with closing(sqlite3.connect(path)) as db:
        db.execute("CREATE TABLE IF NOT EXISTS metadata (id INTEGER PRIMARY KEY, pin TEXT NOT NULL)")
        db.execute("CREATE TABLE IF NOT EXISTS results (ordinal INTEGER PRIMARY KEY, record TEXT NOT NULL)")
        row = db.execute("SELECT pin FROM metadata WHERE id=1").fetchone()
        if row and row[0] != pin:
            raise CombatError("checkpoint inputs or runtime differ; use a new checkpoint")
        if not row:
            db.execute("INSERT INTO metadata VALUES (1, ?)", (pin,))
            db.commit()
        saved = dict(db.execute("SELECT ordinal, record FROM results"))
        if set(saved) - set(range(len(jobs))):
            raise CombatError("invalid checkpoint job ordinal")
        for ordinal, raw_record in saved.items():
            _validate_saved_record(raw_record, jobs[ordinal], fp)
        db.execute(
            "CREATE TABLE IF NOT EXISTS attempts ("
            "id INTEGER PRIMARY KEY, ordinal INTEGER NOT NULL, "
            "status TEXT NOT NULL, error TEXT, recorded_at TEXT NOT NULL)"
        )
        db.commit()

        pending = [(ordinal, job) for ordinal, job in enumerate(jobs) if ordinal not in saved]
        completed = 0
        effective_workers = min(workers, len(pending), limit, _platform_max_workers()) if pending else 1

        if effective_workers <= 1:
            for ordinal, job in pending:
                request = control() if control else None
                if request not in (None, "pause", "cancel"):
                    raise CombatError("control must return None, pause or cancel")
                if request:
                    if progress:
                        progress({
                            "status": "paused" if request == "pause" else "cancelled",
                            "attempted_this_batch": completed,
                        })
                    break
                status, record, error = _execute_match_job(job, fp)
                _commit_match_attempt(db, ordinal, status, record, error)
                completed += 1
                if progress:
                    progress({
                        "ordinal": ordinal,
                        "status": status,
                        "error": error,
                        "attempted_this_batch": completed,
                    })
                if completed >= limit:
                    break
        else:
            idx = 0
            pool = ProcessPoolExecutor(max_workers=effective_workers)
            try:
                while idx < len(pending) and completed < limit:
                    request = control() if control else None
                    if request not in (None, "pause", "cancel"):
                        raise CombatError("control must return None, pause or cancel")
                    if request:
                        if progress:
                            progress({
                                "status": "paused" if request == "pause" else "cancelled",
                                "attempted_this_batch": completed,
                            })
                        break
                    chunk_size = min(effective_workers, limit - completed, len(pending) - idx)
                    chunk = pending[idx : idx + chunk_size]
                    idx += chunk_size
                    futures = []
                    pool_broken = False
                    for ordinal, job in chunk:
                        if pool_broken:
                            futures.append((ordinal, None, "BrokenProcessPool: worker pool terminated"))
                            continue
                        try:
                            futures.append((ordinal, pool.submit(_execute_match_job, job, fp), None))
                        except Exception as exc:
                            pool_broken = True
                            futures.append((ordinal, None, f"{type(exc).__name__}: {exc}"))
                    for ordinal, fut, submit_err in futures:
                        if submit_err is not None:
                            status, record, error = "error", None, submit_err
                        else:
                            try:
                                status, record, error = fut.result()
                            except Exception as exc:
                                if isinstance(exc, BrokenProcessPool):
                                    pool_broken = True
                                status, record, error = "error", None, f"{type(exc).__name__}: {exc}"
                        _commit_match_attempt(db, ordinal, status, record, error)
                        completed += 1
                        if progress:
                            progress({
                                "ordinal": ordinal,
                                "status": status,
                                "error": error,
                                "attempted_this_batch": completed,
                            })
                    if pool_broken and idx < len(pending) and completed < limit:
                        pool.shutdown(wait=False, cancel_futures=True)
                        pool = ProcessPoolExecutor(max_workers=effective_workers)
            finally:
                pool.shutdown(wait=True)

        return [
            json.loads(r[0])
            for r in db.execute("SELECT record FROM results ORDER BY ordinal")
        ]


def match_checkpoint_status(path: Path) -> dict:
    """Read match checkpoint progress without modifying the database."""
    if not path.is_file():
        raise CombatError("checkpoint does not exist")
    with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)) as db:
        rows = list(db.execute("SELECT ordinal, record FROM results ORDER BY ordinal"))
        saved_jobs = len(rows)
        completed_matches = sum(
            1 for _, raw in rows if json.loads(raw)["result"]["status"] == "completed"
        )
        exists = db.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='attempts'"
        ).fetchone()
        attempts = [
            dict(zip(("ordinal", "status", "error", "recorded_at"), row))
            for row in db.execute("SELECT ordinal, status, error, recorded_at FROM attempts ORDER BY id")
        ] if exists else []
        failed = {a["ordinal"] for a in attempts if a["status"] == "error"}
        finished = {ordinal for ordinal, _ in rows}
        return {
            "saved_jobs": saved_jobs,
            "completed_matches": completed_matches,
            "incomplete_matches": saved_jobs - completed_matches,
            "recorded_attempts": len(attempts),
            "error_attempts": sum(a["status"] == "error" for a in attempts),
            "failed_jobs_pending_retry": len(failed - finished),
            "attempts": attempts,
        }


def summarize_match_records(records: list[dict]) -> dict:
    total = len(records)
    completed = sum(1 for r in records if r["result"]["status"] == "completed")
    incomplete = total - completed
    experimental_wins = 0
    draws = 0
    winner_by_seat: dict[str, int] = {}
    turns: list[int] = []
    commands: list[int] = []

    for r in records:
        res = r["result"]
        turns.append(res["global_turns"])
        commands.append(res["commands"])
        outcome = res.get("result")
        if outcome is None:
            continue
        if outcome.get("kind") == "draw":
            draws += 1
        else:
            winner = outcome.get("winner")
            if winner:
                winner_by_seat[winner] = winner_by_seat.get(winner, 0) + 1
                if winner == r["job"]["seat"]:
                    experimental_wins += 1

    return {
        "kind": "matches",
        "coverage_version": MATCH_COVERAGE.get("version"),
        "total_matches": total,
        "completed_matches": completed,
        "incomplete_matches": incomplete,
        "experimental_seat_wins": experimental_wins,
        "rules_draws": draws,
        "winner_by_seat": dict(sorted(winner_by_seat.items())),
        "turn_stats": {
            "min": min(turns) if turns else 0,
            "max": max(turns) if turns else 0,
            "mean": round(sum(turns) / total, 2) if total else 0.0,
        },
        "command_stats": {
            "min": min(commands) if commands else 0,
            "max": max(commands) if commands else 0,
            "mean": round(sum(commands) / total, 2) if total else 0.0,
        },
        "interpretation": (
            "Bot study on local practice rules; does not establish finalized card balance or human playtest results."
        ),
    }


def export_match_report(
    records: list[dict],
    output: Path,
    experiment: str,
    progress: dict | None = None,
) -> None:
    if output.exists():
        raise CombatError("output already exists; choose a new directory")
    summary = summarize_match_records(records)
    manifest = {
        "schema_version": MATCH_BATCH_SCHEMA,
        "kind": "matches",
        "experiment": experiment,
        "coverage": {
            "version": MATCH_COVERAGE["version"],
            "full_match_enabled": MATCH_COVERAGE["full_match_enabled"],
            "implemented": list(MATCH_COVERAGE["implemented"]),
            "excluded": list(MATCH_COVERAGE["excluded"]),
        },
        "runtime_fingerprint": match_runtime_fingerprint(),
        "python_version": platform.python_version(),
        "record_count": len(records),
    }
    if progress is not None:
        manifest["progress"] = progress
        summary["progress"] = progress

    output.mkdir(parents=True)
    (output / "manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    (output / "summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    with (output / "results.jsonl").open("w", encoding="utf-8") as fh:
        for r in records:
            fh.write(canonical(r) + "\n")
    with (output / "results.csv").open("w", newline="", encoding="utf-8") as fh:
        fields = [
            "job_id", "players", "seed", "seat", "deck", "policy",
            "status", "winner", "starting_seat", "global_turns", "commands", "result_hash",
        ]
        writer = csv.DictWriter(fh, fieldnames=fields)
        writer.writeheader()
        for r in records:
            j = r["job"]
            res = r["result"]
            outcome = res.get("result") or {}
            writer.writerow({
                "job_id": r["job_id"],
                "players": j["players"],
                "seed": j["seed"],
                "seat": j["seat"],
                "deck": j["deck"],
                "policy": j["policy"],
                "status": res["status"],
                "winner": outcome.get("winner") or outcome.get("kind") or "incomplete",
                "starting_seat": res["starting_seat"],
                "global_turns": res["global_turns"],
                "commands": res["commands"],
                "result_hash": r["result_hash"],
            })

    rows = "".join(
        f"<tr><td>{html.escape(r['job']['seed'])}</td><td>{html.escape(r['job']['seat'])}</td>"
        f"<td>{html.escape(r['job']['deck'])} / {html.escape(r['job']['policy'])}</td>"
        f"<td>{html.escape(r['result']['status'])}</td>"
        f"<td>{html.escape(str((r['result'].get('result') or {}).get('winner') or (r['result'].get('result') or {}).get('kind') or 'incomplete'))}</td>"
        f"<td>{r['result']['global_turns']}</td><td>{r['result']['commands']}</td>"
        f"<td>{html.escape(r['result_hash'][:12])}</td></tr>"
        for r in records
    )
    document = (
        "<!doctype html><html lang='en'><meta charset='utf-8'>"
        "<meta name='viewport' content='width=device-width,initial-scale=1'>"
        "<title>Crucible full-match batch report</title><style>"
        "body{font:16px system-ui;max-width:1150px;margin:2rem auto;padding:1rem}"
        "td,th{padding:.5rem;border-bottom:1px solid #ccc;text-align:left}"
        "table{border-collapse:collapse;width:100%}</style>"
        "<h1>Crucible full-match batch report</h1>"
        f"<p><strong>{html.escape(summary['interpretation'])}</strong></p>"
        f"<p>{summary['total_matches']} matches ({summary['completed_matches']} completed, "
        f"{summary['incomplete_matches']} incomplete): experimental-seat wins={summary['experimental_seat_wins']}, "
        f"draws={summary['rules_draws']}. Turns min/mean/max="
        f"{summary['turn_stats']['min']}/{summary['turn_stats']['mean']}/{summary['turn_stats']['max']}.</p>"
        "<h2>Summary</h2><pre>" + html.escape(json.dumps(summary, indent=2)) + "</pre>"
        "<h2>Matches</h2><table><thead><tr><th>Seed</th><th>Seat</th><th>Deck / Policy</th>"
        "<th>Status</th><th>Outcome</th><th>Turns</th><th>Commands</th><th>Hash</th></tr></thead><tbody>"
        + rows + "</tbody></table></html>"
    )
    (output / "report.html").write_text(document, encoding="utf-8")


def verify_match_export(directory: Path, *, workers: int = 1) -> int:
    """Re-execute every exported match via evaluate_game and reject any canonical mismatch."""
    if type(workers) is not int or workers < 1:
        raise CombatError("workers must be a positive integer")
    manifest = json.loads((directory / "manifest.json").read_text(encoding="utf-8"))
    if manifest.get("kind") != "matches":
        raise CombatError("export is not a match batch")
    fp = match_runtime_fingerprint()
    if manifest.get("runtime_fingerprint") != fp:
        raise CombatError("runtime version differs; replay with the recorded revision")

    entries: list[tuple[int, str, dict]] = []
    seen_ids: set[str] = set()
    with (directory / "results.jsonl").open(encoding="utf-8") as fh:
        for line in fh:
            raw_line = line.rstrip("\r\n")
            if not raw_line:
                continue
            record_num = len(entries) + 1
            r = json.loads(raw_line)
            if not isinstance(r, dict) or "job" not in r or "job_id" not in r:
                raise CombatError(f"invalid match job at record {record_num}")
            job_id = r["job_id"]
            if not isinstance(job_id, str) or job_id in seen_ids:
                raise CombatError(f"match replay divergence/duplicate at record {record_num}")
            seen_ids.add(job_id)
            entries.append((record_num, raw_line, r["job"]))

    if len(entries) != manifest["record_count"]:
        raise CombatError("match record count mismatch")

    effective_workers = min(workers, len(entries), _platform_max_workers()) if entries else 1
    if effective_workers <= 1:
        for record_num, raw_line, job in entries:
            try:
                actual_raw = canonical(run_match_job(job, fp=fp))
            except (KeyError, TypeError, ValueError) as exc:
                raise CombatError(f"invalid match job at record {record_num}: {exc}") from exc
            if raw_line != actual_raw:
                raise CombatError(f"match replay divergence/duplicate at record {record_num}")
    else:
        pool = ProcessPoolExecutor(max_workers=effective_workers)
        try:
            futures = []
            for record_num, raw_line, job in entries:
                try:
                    futures.append((record_num, raw_line, pool.submit(_execute_match_job, job, fp)))
                except Exception as exc:
                    raise CombatError(f"match verification worker failed at record {record_num}: {exc}") from exc
            for record_num, raw_line, fut in futures:
                try:
                    status, actual_raw, err = fut.result()
                except Exception as exc:
                    raise CombatError(f"match verification worker failed at record {record_num}: {exc}") from exc
                if status != "completed" or actual_raw is None:
                    raise CombatError(f"invalid match job at record {record_num}: {err}")
                if raw_line != actual_raw:
                    raise CombatError(f"match replay divergence/duplicate at record {record_num}")
        finally:
            pool.shutdown(wait=True, cancel_futures=True)

    return len(entries)
