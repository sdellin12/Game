"""Multi-configuration full-match study runner and aggregate report exporter."""

import json
from pathlib import Path

from crucible_core import CombatError
from crucible_core.coverage import MATCH_COVERAGE
from crucible_play.package_eval import POLICIES
from .match_batch import (
    build_match_jobs,
    export_match_report,
    match_checkpoint_status,
    run_match_batch,
    verify_match_export,
)

VALID_PLAYERS = (2, 3, 4)
VALID_DECKS = ("control", "package")

METHODOLOGY_NOTE = (
    "Deterministic local bot study on crucible_core; does not prove card balance "
    "or replace human playtesting. Each seed rotation runs one match per seat, so "
    "the seed count is the number of independent seed blocks and rotated games "
    "within a block are correlated. In control/baseline mirrors, rotating the "
    "experimental seat changes neither deck nor policy, repeating the same seeded "
    "games across seat labels; in control/budgeted, seat rotation changes which "
    "seat uses choose_budgeted_move."
)


def _split_unique_csv(raw: str, label: str) -> list[str]:
    if not isinstance(raw, str) or not raw.strip():
        raise CombatError(f"{label} must be a non-empty comma-separated list")
    parts = [part.strip() for part in raw.split(",")]
    if any(not part for part in parts):
        raise CombatError(f"{label} contains an empty entry: {raw!r}")
    if len(set(parts)) != len(parts):
        raise CombatError(f"{label} contains duplicate entries: {raw!r}")
    return parts


def parse_players_arg(raw: str) -> tuple[int, ...]:
    values: list[int] = []
    for token in _split_unique_csv(raw, "players"):
        try:
            value = int(token)
        except ValueError as exc:
            raise CombatError(f"players must contain integers from {VALID_PLAYERS}: {token!r}") from exc
        if value not in VALID_PLAYERS:
            raise CombatError(f"players must be in {VALID_PLAYERS}: got {value}")
        values.append(value)
    if len(set(values)) != len(values):
        raise CombatError(f"players contains duplicate entries: {raw!r}")
    return tuple(values)


def parse_decks_arg(raw: str) -> tuple[str, ...]:
    values = _split_unique_csv(raw, "decks")
    for deck in values:
        if deck not in VALID_DECKS:
            raise CombatError(f"unknown deck {deck!r}; choose from {VALID_DECKS}")
    return tuple(values)


def parse_policies_arg(raw: str) -> tuple[str, ...]:
    values = _split_unique_csv(raw, "policies")
    for policy in values:
        if policy not in POLICIES:
            raise CombatError(f"unknown policy {policy!r}; choose from {POLICIES}")
    return tuple(values)


def _format_wins(winner_by_seat: dict[str, int], players: int) -> str:
    return ", ".join(f"P{i} {winner_by_seat.get(f'P{i}', 0)}" for i in range(1, players + 1))


def render_study_markdown(summary: dict) -> str:
    params = summary["parameters"]
    totals = summary["totals"]
    lines = [
        "# Combat Lab Full-Match Study Summary",
        "",
        f"- Coverage version: `{summary['coverage_version']}`",
        f"- Players: `{','.join(str(p) for p in params['players'])}` | "
        f"Decks: `{','.join(params['decks'])}` | "
        f"Policies: `{','.join(params['policies'])}`",
        f"- Seeds per config: `{params['seeds']}` | "
        f"Command limit: `{params['command_limit']}` | "
        f"Workers: `{params['workers']}`",
        f"- Completed: **{totals['completed_matches']}/{totals['requested_matches']}** | "
        f"Incomplete: **{totals['incomplete_matches']}** | "
        f"Rules draws: **{totals['rules_draws']}**",
    ]
    if params["verify"]:
        lines.append(
            f"- Deterministic replay verification: **{totals['verified_matches']}/{totals['saved_matches']}** verified"
        )
    lines.extend([
        "",
        "## Per-Configuration Results",
        "",
        "| Players | Deck | Policy | Matches | Wins by seat | Mean turns | Incomplete | Verified |",
        "|---:|---|---|---:|---|---:|---:|---:|",
    ])
    for row in summary["rows"]:
        verified_cell = str(row["verified_matches"]) if row["verified_matches"] is not None else "n/a"
        wins_cell = _format_wins(row["winner_by_seat"], row["players"])
        lines.append(
            f"| {row['players']} | {row['deck']} | {row['policy']} | "
            f"{row['saved_matches']} | {wins_cell} | {row['mean_turns']:.2f} | "
            f"{row['incomplete_matches']} | {verified_cell} |"
        )
    lines.extend([
        "",
        "## Aggregate Wins by Player Count",
        "",
        "| Players | Total matches | Completed | Incomplete | Aggregate wins by seat |",
        "|---:|---:|---:|---:|---|",
    ])
    for players_key, agg in summary["aggregate_wins_by_players"].items():
        players_int = int(players_key)
        lines.append(
            f"| {players_int}p | {agg['saved_matches']} | {agg['completed_matches']} | "
            f"{agg['incomplete_matches']} | {_format_wins(agg['winner_by_seat'], players_int)} |"
        )
    lines.extend([
        "",
        "## Methodological Limits",
        "",
        summary["methodology_note"],
        "",
    ])
    return "\n".join(lines)


def run_match_study(
    output: Path,
    *,
    players: tuple[int, ...] = VALID_PLAYERS,
    decks: tuple[str, ...] = VALID_DECKS,
    policies: tuple[str, ...] = ("baseline", "budgeted"),
    seeds: int = 6,
    command_limit: int = 4000,
    workers: int = 1,
    verify: bool = False,
) -> dict:
    """Run a deterministic multi-config full-match study and export aggregate summaries."""
    if not players or any(type(p) is not int or p not in VALID_PLAYERS for p in players):
        raise CombatError(f"players must be non-empty integers from {VALID_PLAYERS}")
    if len(set(players)) != len(players):
        raise CombatError("duplicate players entries are not allowed")
    if not decks or any(d not in VALID_DECKS for d in decks):
        raise CombatError(f"decks must be non-empty values from {VALID_DECKS}")
    if len(set(decks)) != len(decks):
        raise CombatError("duplicate decks entries are not allowed")
    if not policies or any(pol not in POLICIES for pol in policies):
        raise CombatError(f"policies must be non-empty values from {POLICIES}")
    if len(set(policies)) != len(policies):
        raise CombatError("duplicate policies entries are not allowed")
    if type(seeds) is not int or seeds < 1:
        raise CombatError("seeds must be a positive integer")
    if type(command_limit) is not int or command_limit < 1:
        raise CombatError("command_limit must be a positive integer")
    if type(workers) is not int or workers < 1:
        raise CombatError("workers must be a positive integer")
    if output.exists():
        raise CombatError("output already exists; choose a new directory")

    output.mkdir(parents=True)
    seed_names = [f"match-{i}" for i in range(seeds)]
    rows: list[dict] = []
    agg_by_players: dict[str, dict] = {
        str(p): {
            "saved_matches": 0,
            "completed_matches": 0,
            "incomplete_matches": 0,
            "winner_by_seat": {f"P{i}": 0 for i in range(1, p + 1)},
        }
        for p in players
    }

    for p in players:
        for deck in decks:
            for policy in policies:
                slug = f"p{p}-{deck}-{policy}"
                ckpt = output / f"{slug}.sqlite"
                config_out = output / slug
                jobs = build_match_jobs(
                    players=p,
                    seeds=seed_names,
                    deck=deck,
                    policy=policy,
                    command_limit=command_limit,
                )
                records = run_match_batch(ckpt, jobs, limit=len(jobs), workers=workers)
                progress = match_checkpoint_status(ckpt)
                progress.update(
                    requested_jobs=len(jobs),
                    pending_jobs=len(jobs) - len(records),
                    run_status="completed" if len(records) == len(jobs) else "incomplete",
                )
                export_match_report(
                    records,
                    config_out,
                    f"matches {p}p {deck} ({policy})",
                    progress=progress,
                )
                verified_count = (
                    verify_match_export(config_out, workers=workers) if verify else None
                )
                cfg_summary = json.loads((config_out / "summary.json").read_text(encoding="utf-8"))
                seat_wins = {
                    f"P{i}": cfg_summary["winner_by_seat"].get(f"P{i}", 0)
                    for i in range(1, p + 1)
                }
                row = {
                    "slug": slug,
                    "players": p,
                    "deck": deck,
                    "policy": policy,
                    "requested_matches": len(jobs),
                    "saved_matches": cfg_summary["total_matches"],
                    "completed_matches": cfg_summary["completed_matches"],
                    "incomplete_matches": cfg_summary["incomplete_matches"],
                    "rules_draws": cfg_summary["rules_draws"],
                    "experimental_seat_wins": cfg_summary["experimental_seat_wins"],
                    "winner_by_seat": seat_wins,
                    "mean_turns": cfg_summary["turn_stats"]["mean"],
                    "verified_matches": verified_count,
                    "failed_jobs_pending_retry": progress["failed_jobs_pending_retry"],
                }
                rows.append(row)
                bucket = agg_by_players[str(p)]
                bucket["saved_matches"] += row["saved_matches"]
                bucket["completed_matches"] += row["completed_matches"]
                bucket["incomplete_matches"] += row["incomplete_matches"]
                for seat, count in seat_wins.items():
                    bucket["winner_by_seat"][seat] += count

    totals = {
        "configurations": len(rows),
        "requested_matches": sum(r["requested_matches"] for r in rows),
        "saved_matches": sum(r["saved_matches"] for r in rows),
        "completed_matches": sum(r["completed_matches"] for r in rows),
        "incomplete_matches": sum(r["incomplete_matches"] for r in rows),
        "rules_draws": sum(r["rules_draws"] for r in rows),
        "verified_matches": sum(r["verified_matches"] for r in rows) if verify else None,
        "failed_jobs_pending_retry": sum(r["failed_jobs_pending_retry"] for r in rows),
    }
    study_summary = {
        "kind": "match_study",
        "coverage_version": MATCH_COVERAGE["version"],
        "parameters": {
            "players": list(players),
            "decks": list(decks),
            "policies": list(policies),
            "seeds": seeds,
            "command_limit": command_limit,
            "workers": workers,
            "verify": verify,
        },
        "totals": totals,
        "aggregate_wins_by_players": agg_by_players,
        "rows": rows,
        "methodology_note": METHODOLOGY_NOTE,
    }
    (output / "study_summary.json").write_text(
        json.dumps(study_summary, indent=2), encoding="utf-8"
    )
    (output / "study_summary.md").write_text(
        render_study_markdown(study_summary), encoding="utf-8"
    )
    return study_summary
