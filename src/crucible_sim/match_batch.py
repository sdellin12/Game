"""Resumable seat-rotated full-match batch runner, SQLite Checkpoints, and reports."""

from contextlib import closing
import csv
from datetime import datetime, timezone
import hashlib
import html
import json
import platform
import sqlite3
from pathlib import Path

from crucible_content import load_starter_decks
from crucible_core import (
    DeckSpec, MATCH_COVERAGE_MANIFEST, MatchError, verify_match_replay,
)
from .cli import canonical, digest
from .match_driver import run_match

MATCH_BATCH_SCHEMA = 1


def _module_bytes(module) -> bytes:
    source = Path(module.__file__)
    if source.suffix == ".py" and source.is_file():
        return source.read_bytes()
    import marshal
    return marshal.dumps(module.__loader__.get_code(module.__name__))


def match_engine_hash() -> str:
    """Deterministic SHA-256 across all core match & policy modules."""
    import crucible_core.combat as combat
    import crucible_core.match as match_mod
    import crucible_core.match_replay as replay_mod
    import crucible_core.observations as obs_mod
    import crucible_sim.match_driver as driver_mod
    import crucible_sim.policies as policies_mod

    h = hashlib.sha256()
    for mod in (combat, match_mod, obs_mod, replay_mod, policies_mod, driver_mod):
        h.update(_module_bytes(mod))
    return h.hexdigest()


def build_match_jobs(
    deck_a: str,
    deck_b: str,
    policy_a: str,
    policy_b: str,
    seeds: list[int] | tuple[int, ...],
    turn_limit: int = 60,
) -> list[dict]:
    """Generate balanced seat-rotation pairs (rotation 0 and 1) for every seed."""
    if not seeds:
        raise MatchError("at least one seed is required")
    if type(turn_limit) is not int or turn_limit < 1:
        raise MatchError("turn_limit must be an integer >= 1")
    jobs: list[dict] = []
    for seed in seeds:
        if type(seed) is not int or seed < 0:
            raise MatchError(f"invalid seed: {seed!r}")
        jobs.append({
            "seed": seed,
            "rotation": 0,
            "side_a": {"deck": deck_a, "policy": policy_a},
            "side_b": {"deck": deck_b, "policy": policy_b},
            "seat0_deck": deck_a,
            "seat1_deck": deck_b,
            "seat0_policy": policy_a,
            "seat1_policy": policy_b,
            "turn_limit": turn_limit,
        })
        jobs.append({
            "seed": seed,
            "rotation": 1,
            "side_a": {"deck": deck_a, "policy": policy_a},
            "side_b": {"deck": deck_b, "policy": policy_b},
            "seat0_deck": deck_b,
            "seat1_deck": deck_a,
            "seat0_policy": policy_b,
            "seat1_policy": policy_a,
            "turn_limit": turn_limit,
        })
    return jobs


def run_match_job(job: dict, deck_map: dict[str, DeckSpec]) -> dict:
    """Execute one seat-rotated match job and return a verifiable record."""
    d0 = deck_map[job["seat0_deck"]]
    d1 = deck_map[job["seat1_deck"]]
    res = run_match(
        (d0, d1),
        (job["seat0_policy"], job["seat1_policy"]),
        seed=job["seed"],
        turn_limit=job["turn_limit"],
    )
    if res.winner_seat is None:
        winner_side = None
    elif job["rotation"] == 0:
        winner_side = "side_a" if res.winner_seat == 0 else "side_b"
    else:
        winner_side = "side_b" if res.winner_seat == 0 else "side_a"

    job_id = digest({"engine": match_engine_hash(), "job": job})
    return {
        "schema_version": MATCH_BATCH_SCHEMA,
        "job_id": job_id,
        "status": "completed_match",
        "job": job,
        "outcome_status": res.outcome_status,
        "winner_seat": res.winner_seat,
        "winner_side": winner_side,
        "reason": res.reason,
        "turn_number": res.turn_number,
        "command_count": res.command_count,
        "starting_seat": res.starting_seat,
        "final_healths": list(res.final_healths),
        "deck_assumptions": list(res.deck_assumptions),
        "final_state_hash": res.final_state_hash,
        "replay": res.replay,
    }


def _deck_pin(deck_map: dict[str, DeckSpec], jobs: list[dict]) -> str:
    used = sorted({j["seat0_deck"] for j in jobs} | {j["seat1_deck"] for j in jobs})
    payload = {}
    for did in used:
        if did not in deck_map:
            raise MatchError(f"unknown deck_id: {did!r}")
        d = deck_map[did]
        payload[did] = {
            "allow_repeats": d.allow_repeats,
            "cards": [
                [c.card_id, c.cost, c.attack, c.max_health, list(c.keywords)]
                for c in d.cards
            ],
        }
    return digest(payload)


def run_match_batch(
    path: Path,
    jobs: list[dict],
    deck_map: dict[str, DeckSpec] | None = None,
    limit: int = 100,
    *,
    progress=None,
    control=None,
) -> list[dict]:
    """Run or resume a bounded match batch with atomic SQLite Checkpoints."""
    if type(limit) is not int or limit < 1:
        raise MatchError("limit must be a positive integer")
    decks = load_starter_decks() if deck_map is None else deck_map
    path.parent.mkdir(parents=True, exist_ok=True)
    pin = canonical({
        "schema": MATCH_BATCH_SCHEMA,
        "kind": "matches",
        "engine": match_engine_hash(),
        "decks": _deck_pin(decks, jobs),
        "jobs": digest(jobs),
    })

    with closing(sqlite3.connect(path)) as db:
        db.execute("CREATE TABLE IF NOT EXISTS metadata (id INTEGER PRIMARY KEY, pin TEXT NOT NULL)")
        db.execute("CREATE TABLE IF NOT EXISTS results (ordinal INTEGER PRIMARY KEY, record TEXT NOT NULL)")
        row = db.execute("SELECT pin FROM metadata WHERE id=1").fetchone()
        if row and row[0] != pin:
            raise MatchError("checkpoint inputs or engine differ; use a new checkpoint")
        if not row:
            db.execute("INSERT INTO metadata VALUES (1, ?)", (pin,))
            db.commit()
        saved = dict(db.execute("SELECT ordinal, record FROM results"))
        if set(saved) - set(range(len(jobs))):
            raise MatchError("invalid checkpoint job ordinal")
        for ordinal, raw_record in saved.items():
            rec = json.loads(raw_record)
            verify_match_replay(rec["replay"])
        db.execute(
            "CREATE TABLE IF NOT EXISTS attempts ("
            "id INTEGER PRIMARY KEY, ordinal INTEGER NOT NULL, "
            "status TEXT NOT NULL, error TEXT, recorded_at TEXT NOT NULL)"
        )
        db.commit()

        completed = 0
        for ordinal, job in enumerate(jobs):
            if ordinal in saved:
                continue
            request = control() if control else None
            if request not in (None, "pause", "cancel"):
                raise MatchError("control must return None, pause or cancel")
            if request:
                if progress:
                    progress({
                        "status": "paused" if request == "pause" else "cancelled",
                        "attempted_this_batch": completed,
                    })
                break
            error = None
            try:
                record = canonical(run_match_job(job, decks))
                status = "completed"
            except Exception as exc:
                status = "error"
                error = f"{type(exc).__name__}: {exc}"
            if status == "completed":
                db.execute("INSERT INTO results VALUES (?, ?)", (ordinal, record))
            db.execute(
                "INSERT INTO attempts (ordinal, status, error, recorded_at) VALUES (?, ?, ?, ?)",
                (ordinal, status, error, datetime.now(timezone.utc).isoformat()),
            )
            db.commit()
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

        return [
            json.loads(r[0])
            for r in db.execute("SELECT record FROM results ORDER BY ordinal")
        ]


def match_checkpoint_status(path: Path) -> dict:
    """Read match checkpoint progress without modifying the database."""
    if not path.is_file():
        raise MatchError("checkpoint does not exist")
    with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)) as db:
        completed = db.execute("SELECT count(*) FROM results").fetchone()[0]
        exists = db.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='attempts'"
        ).fetchone()
        attempts = [
            dict(zip(("ordinal", "status", "error", "recorded_at"), row))
            for row in db.execute("SELECT ordinal, status, error, recorded_at FROM attempts ORDER BY id")
        ] if exists else []
        failed = {a["ordinal"] for a in attempts if a["status"] == "error"}
        finished = {r[0] for r in db.execute("SELECT ordinal FROM results")}
        return {
            "completed_matches": completed,
            "recorded_attempts": len(attempts),
            "error_attempts": sum(a["status"] == "error" for a in attempts),
            "failed_jobs_pending_retry": len(failed - finished),
            "attempts": attempts,
        }


def summarize_match_records(records: list[dict]) -> dict:
    total = len(records)
    side_a_wins = sum(1 for r in records if r["winner_side"] == "side_a")
    side_b_wins = sum(1 for r in records if r["winner_side"] == "side_b")
    turn_limit_draws = sum(1 for r in records if r["reason"] == "turn-limit")
    rules_draws = sum(
        1 for r in records if r["outcome_status"] == "draw" and r["reason"] != "turn-limit"
    )
    seat0_wins = sum(1 for r in records if r["winner_seat"] == 0)
    seat1_wins = sum(1 for r in records if r["winner_seat"] == 1)
    first_starter_wins = sum(
        1 for r in records if r["winner_seat"] is not None and r["winner_seat"] == r["starting_seat"]
    )
    second_starter_wins = sum(
        1 for r in records if r["winner_seat"] is not None and r["winner_seat"] != r["starting_seat"]
    )
    turns = [r["turn_number"] for r in records]
    assumptions = sorted({a for r in records for a in r.get("deck_assumptions", [])})
    return {
        "coverage_level": MATCH_COVERAGE_MANIFEST["coverage_level"],
        "rules_version": MATCH_COVERAGE_MANIFEST["rules_version"],
        "total_matches": total,
        "side_a_wins": side_a_wins,
        "side_b_wins": side_b_wins,
        "rules_draws": rules_draws,
        "turn_limit_draws": turn_limit_draws,
        "seat0_wins": seat0_wins,
        "seat1_wins": seat1_wins,
        "first_starter_wins": first_starter_wins,
        "second_starter_wins": second_starter_wins,
        "turn_stats": {
            "min": min(turns) if turns else 0,
            "max": max(turns) if turns else 0,
            "mean": round(sum(turns) / total, 2) if total else 0.0,
        },
        "deck_assumptions": assumptions,
        "interpretation": (
            "Partial-match bot simulation on test candidates (not full-rules coverage or finalized card balance)."
        ),
    }


def export_match_report(
    records: list[dict],
    output: Path,
    experiment: str,
    progress: dict | None = None,
) -> None:
    if output.exists():
        raise MatchError("output already exists; choose a new directory")
    coverage = {
        "coverage_level": MATCH_COVERAGE_MANIFEST["coverage_level"],
        "rules_version": MATCH_COVERAGE_MANIFEST["rules_version"],
        "implemented": list(MATCH_COVERAGE_MANIFEST["implemented"]),
        "excluded": list(MATCH_COVERAGE_MANIFEST["excluded"]),
    }
    summary = summarize_match_records(records)
    manifest = {
        "schema_version": MATCH_BATCH_SCHEMA,
        "kind": "matches",
        "experiment": experiment,
        "coverage": coverage,
        "engine_sha256": match_engine_hash(),
        "runtime": platform.python_version(),
        "record_count": len(records),
    }
    if progress is not None:
        manifest["progress"] = progress
        summary["progress"] = progress

    output.mkdir(parents=True)
    (output / "manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    (output / "summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    with (output / "results.jsonl").open("w", encoding="utf-8") as f:
        for r in records:
            f.write(canonical(r) + "\n")
    with (output / "results.csv").open("w", newline="", encoding="utf-8") as f:
        fields = [
            "job_id", "seed", "rotation", "seat0_deck", "seat1_deck",
            "seat0_policy", "seat1_policy", "starting_seat",
            "outcome_status", "winner_seat", "winner_side", "reason",
            "turn_number", "command_count", "final_state_hash",
        ]
        writer = csv.DictWriter(f, fieldnames=fields)
        writer.writeheader()
        for r in records:
            j = r["job"]
            writer.writerow({
                "job_id": r["job_id"],
                "seed": j["seed"],
                "rotation": j["rotation"],
                "seat0_deck": j["seat0_deck"],
                "seat1_deck": j["seat1_deck"],
                "seat0_policy": j["seat0_policy"],
                "seat1_policy": j["seat1_policy"],
                "starting_seat": r["starting_seat"],
                "outcome_status": r["outcome_status"],
                "winner_seat": "" if r["winner_seat"] is None else r["winner_seat"],
                "winner_side": r["winner_side"] or "",
                "reason": r["reason"],
                "turn_number": r["turn_number"],
                "command_count": r["command_count"],
                "final_state_hash": r["final_state_hash"],
            })

    caveat = f"Partial-match simulation ({', '.join(summary['deck_assumptions']) or 'singleton'}); not finalized card balance."
    rows = "".join(
        f"<tr><td>{r['job']['seed']}</td><td>{r['job']['rotation']}</td>"
        f"<td>{html.escape(r['job']['seat0_deck'])} ({html.escape(r['job']['seat0_policy'])})</td>"
        f"<td>{html.escape(r['job']['seat1_deck'])} ({html.escape(r['job']['seat1_policy'])})</td>"
        f"<td>{html.escape(r['outcome_status'])} / {html.escape(r['reason'])}</td>"
        f"<td>{html.escape(str(r['winner_side'] or 'draw'))}</td>"
        f"<td>{r['turn_number']}</td>"
        f"<td>{html.escape(r['final_state_hash'][:12])}</td></tr>"
        for r in records
    )
    document = (
        "<!doctype html><html lang='en'><meta charset='utf-8'>"
        "<meta name='viewport' content='width=device-width,initial-scale=1'>"
        "<title>Crucible match experiment</title><style>"
        "body{font:16px system-ui;max-width:1150px;margin:2rem auto;padding:1rem}"
        "td,th{padding:.5rem;border-bottom:1px solid #ccc;text-align:left}"
        "table{border-collapse:collapse;width:100%}</style>"
        "<h1>Crucible match lab</h1>"
        f"<p><strong>{html.escape(caveat)}</strong></p>"
        f"<p>{summary['total_matches']} matches: Side A wins={summary['side_a_wins']}, "
        f"Side B wins={summary['side_b_wins']}, rules draws={summary['rules_draws']}, "
        f"turn-limit draws={summary['turn_limit_draws']}. "
        f"First-starter wins={summary['first_starter_wins']}, second-starter wins={summary['second_starter_wins']}. "
        f"Turns min/mean/max={summary['turn_stats']['min']}/{summary['turn_stats']['mean']}/{summary['turn_stats']['max']}.</p>"
        "<h2>Summary</h2><pre>" + html.escape(json.dumps(summary, indent=2)) + "</pre>"
        "<h2>Coverage</h2><pre>" + html.escape(json.dumps(coverage, indent=2)) + "</pre>"
        "<h2>Matches</h2><table><thead><tr><th>Seed</th><th>Rot</th><th>Seat 0</th><th>Seat 1</th>"
        "<th>Outcome</th><th>Winner</th><th>Turns</th><th>State hash</th></tr></thead><tbody>"
        + rows + "</tbody></table></html>"
    )
    (output / "report.html").write_text(document, encoding="utf-8")


def verify_match_export(directory: Path) -> int:
    """Verify every recorded match Replay in an exported directory."""
    manifest = json.loads((directory / "manifest.json").read_text(encoding="utf-8"))
    if manifest.get("kind") != "matches":
        raise MatchError("export is not a match batch")
    if manifest.get("engine_sha256") != match_engine_hash():
        raise MatchError("match engine version differs; replay with the recorded revision")
    count = 0
    seen_ids: set[str] = set()
    with (directory / "results.jsonl").open(encoding="utf-8") as f:
        for line in f:
            r = json.loads(line)
            if r["job_id"] in seen_ids:
                raise MatchError(f"duplicate match job_id at record {count + 1}")
            verify_match_replay(r["replay"])
            if r["replay"]["final_state_hash"] != r["final_state_hash"]:
                raise MatchError(f"state hash mismatch at record {count + 1}")
            seen_ids.add(r["job_id"])
            count += 1
    if count != manifest["record_count"]:
        raise MatchError("match record count mismatch")
    return count
