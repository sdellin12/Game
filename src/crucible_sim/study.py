"""Multi-configuration full-match study runner and aggregate report exporter."""

import csv
import html
import io
import json
import math
from pathlib import Path
import shutil
import uuid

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
        f"- Status: **{summary.get('run_status', 'completed')}** | "
        f"Saved: **{totals['saved_matches']}/{totals['requested_matches']}** | "
        f"Completed: **{totals['completed_matches']}/{totals['requested_matches']}** | "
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


STUDY_CSV_FIELDS = (
    "slug",
    "players",
    "deck",
    "policy",
    "requested_matches",
    "saved_matches",
    "completed_matches",
    "incomplete_matches",
    "rules_draws",
    "experimental_seat_wins",
    "p1_wins",
    "p2_wins",
    "p3_wins",
    "p4_wins",
    "mean_turns",
    "verified_matches",
    "failed_jobs_pending_retry",
)


def render_study_csv(summary: dict) -> str:
    buf = io.StringIO()
    writer = csv.writer(buf, lineterminator="\n")
    writer.writerow(STUDY_CSV_FIELDS)
    for row in summary["rows"]:
        players = row["players"]
        wins = row["winner_by_seat"]
        writer.writerow([
            row["slug"],
            players,
            row["deck"],
            row["policy"],
            row["requested_matches"],
            row["saved_matches"],
            row["completed_matches"],
            row["incomplete_matches"],
            row["rules_draws"],
            row["experimental_seat_wins"],
            wins.get("P1", 0) if players >= 1 else "",
            wins.get("P2", 0) if players >= 2 else "",
            wins.get("P3", 0) if players >= 3 else "",
            wins.get("P4", 0) if players >= 4 else "",
            row["mean_turns"],
            "" if row["verified_matches"] is None else row["verified_matches"],
            row["failed_jobs_pending_retry"],
        ])
    return buf.getvalue()


def render_study_html(summary: dict) -> str:
    params = summary["parameters"]
    totals = summary["totals"]
    players_str = html.escape(",".join(str(p) for p in params["players"]))
    decks_str = html.escape(",".join(str(d) for d in params["decks"]))
    policies_str = html.escape(",".join(str(pol) for pol in params["policies"]))
    verify_line = (
        f"<p>Deterministic replay verification: "
        f"<strong>{totals['verified_matches']}/{totals['saved_matches']}</strong> verified.</p>"
        if params["verify"] else ""
    )
    config_rows = "".join(
        "<tr>"
        f"<td><a href='{html.escape(str(row['slug']), quote=True)}/report.html'>"
        f"{html.escape(str(row['slug']))}</a></td>"
        f"<td>{row['players']}</td>"
        f"<td>{html.escape(str(row['deck']))}</td>"
        f"<td>{html.escape(str(row['policy']))}</td>"
        f"<td>{row['saved_matches']}</td>"
        f"<td>{row['experimental_seat_wins']}</td>"
        f"<td>{html.escape(_format_wins(row['winner_by_seat'], row['players']))}</td>"
        f"<td>{row['mean_turns']:.2f}</td>"
        f"<td>{row['incomplete_matches']}</td>"
        f"<td>{html.escape('n/a' if row['verified_matches'] is None else str(row['verified_matches']))}</td>"
        "</tr>"
        for row in summary["rows"]
    )
    agg_rows = "".join(
        "<tr>"
        f"<td>{int(players_key)}p</td>"
        f"<td>{agg['saved_matches']}</td>"
        f"<td>{agg['completed_matches']}</td>"
        f"<td>{agg['incomplete_matches']}</td>"
        f"<td>{html.escape(_format_wins(agg['winner_by_seat'], int(players_key)))}</td>"
        "</tr>"
        for players_key, agg in summary["aggregate_wins_by_players"].items()
    )
    return (
        "<!doctype html><html lang='en'><meta charset='utf-8'>"
        "<meta name='viewport' content='width=device-width,initial-scale=1'>"
        "<title>Crucible full-match study report</title><style>"
        "body{font:16px system-ui;max-width:1150px;margin:2rem auto;padding:1rem}"
        "td,th{padding:.5rem;border-bottom:1px solid #ccc;text-align:left}"
        "table{border-collapse:collapse;width:100%;margin-bottom:1.5rem}</style>"
        "<h1>Crucible full-match study report</h1>"
        f"<p>Coverage version: <code>{html.escape(str(summary['coverage_version']))}</code> | "
        f"Players: <code>{players_str}</code> | Decks: <code>{decks_str}</code> | "
        f"Policies: <code>{policies_str}</code> | Seeds: <code>{params['seeds']}</code> | "
        f"Command limit: <code>{params['command_limit']}</code> | Workers: <code>{params['workers']}</code></p>"
        f"<p>Status: <strong>{html.escape(str(summary.get('run_status', 'completed')))}</strong> | "
        f"Saved: <strong>{totals['saved_matches']}/{totals['requested_matches']}</strong> | "
        f"Completed: <strong>{totals['completed_matches']}/{totals['requested_matches']}</strong> | "
        f"Incomplete: <strong>{totals['incomplete_matches']}</strong> | "
        f"Rules draws: <strong>{totals['rules_draws']}</strong></p>"
        f"{verify_line}"
        "<h2>Per-Configuration Results</h2>"
        "<table><thead><tr><th>Configuration</th><th>Players</th><th>Deck</th><th>Policy</th>"
        "<th>Matches</th><th>Exp. seat wins</th><th>Wins by seat</th><th>Mean turns</th>"
        "<th>Incomplete</th><th>Verified</th></tr></thead>"
        f"<tbody>{config_rows}</tbody></table>"
        "<h2>Aggregate Wins by Player Count</h2>"
        "<table><thead><tr><th>Players</th><th>Total matches</th><th>Completed</th>"
        "<th>Incomplete</th><th>Aggregate wins by seat</th></tr></thead>"
        f"<tbody>{agg_rows}</tbody></table>"
        "<h2>Methodological Limits</h2>"
        f"<p>{html.escape(str(summary['methodology_note']))}</p>"
        "</html>"
    )


VALID_STUDY_RUN_STATUSES = ("completed", "paused", "cancelled", "incomplete")


def _read_study_control(control) -> str | None:
    if control is None:
        return None
    value = control()
    if value is None:
        return None
    if value not in ("pause", "cancel"):
        raise CombatError("control callback must return None, 'pause', or 'cancel'")
    return value


def _validate_resume_directory(
    output: Path,
    *,
    players: tuple[int, ...],
    decks: tuple[str, ...],
    policies: tuple[str, ...],
    seeds: int,
    command_limit: int,
) -> None:
    if not output.is_dir():
        raise CombatError("resume target exists and is not a directory")
    summary_path = output / "study_summary.json"
    if not summary_path.is_file():
        raise CombatError("cannot resume study: study_summary.json not found")
    try:
        prior = json.loads(summary_path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise CombatError(f"cannot resume study: invalid study_summary.json: {exc}") from exc
    if not isinstance(prior, dict) or prior.get("kind") != "match_study":
        raise CombatError("cannot resume study: directory is not a match_study export")
    if prior.get("coverage_version") != MATCH_COVERAGE["version"]:
        raise CombatError(
            f"cannot resume study: coverage version mismatch "
            f"(expected {MATCH_COVERAGE['version']}, got {prior.get('coverage_version')!r})"
        )
    prior_params = prior.get("parameters")
    if not isinstance(prior_params, dict):
        raise CombatError("cannot resume study: missing parameters in study_summary.json")
    expected_params = {
        "players": list(players),
        "decks": list(decks),
        "policies": list(policies),
        "seeds": seeds,
        "command_limit": command_limit,
    }
    for key, expected_value in expected_params.items():
        if prior_params.get(key) != expected_value:
            raise CombatError(
                f"cannot resume study: parameter {key!r} mismatch "
                f"(prior {prior_params.get(key)!r} != requested {expected_value!r})"
            )


def _export_config_report_safe(
    records: list[dict],
    config_out: Path,
    experiment: str,
    *,
    progress: dict,
    replace_existing: bool,
) -> None:
    if not replace_existing or not config_out.exists():
        export_match_report(records, config_out, experiment, progress=progress)
        return
    token = uuid.uuid4().hex
    staging = config_out.parent / f".{config_out.name}.tmp-{token}"
    backup = config_out.parent / f".{config_out.name}.bak-{token}"
    moved_old = False
    try:
        export_match_report(records, staging, experiment, progress=progress)
        config_out.rename(backup)
        moved_old = True
        staging.rename(config_out)
        shutil.rmtree(backup, ignore_errors=True)
    except Exception:
        if moved_old and not config_out.exists() and backup.exists():
            try:
                backup.rename(config_out)
            except OSError:
                pass
        raise
    finally:
        if staging.exists():
            shutil.rmtree(staging, ignore_errors=True)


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
    resume: bool = False,
    control=None,
    progress=None,
) -> dict:
    """Run or resume a deterministic multi-config full-match study and export aggregate summaries."""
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
    if type(verify) is not bool:
        raise CombatError("verify must be a boolean")
    if type(resume) is not bool:
        raise CombatError("resume must be a boolean")

    output = Path(output)
    if resume:
        if not output.exists():
            raise CombatError("cannot resume study: output directory does not exist")
        _validate_resume_directory(
            output,
            players=players,
            decks=decks,
            policies=policies,
            seeds=seeds,
            command_limit=command_limit,
        )
    else:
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

    stop_status: str | None = None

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

                if stop_status is None:
                    req = _read_study_control(control)
                    if req is not None:
                        stop_status = "paused" if req == "pause" else "cancelled"
                        if progress is not None:
                            progress({"status": stop_status, "slug": slug})

                cfg_stop: str | None = stop_status
                if stop_status is None:
                    def _child_progress(event, _slug=slug):
                        nonlocal stop_status, cfg_stop
                        if event.get("status") in ("paused", "cancelled"):
                            stop_status = event["status"]
                            cfg_stop = event["status"]
                        if progress is not None:
                            progress({**event, "slug": _slug})

                    records = run_match_batch(
                        ckpt,
                        jobs,
                        limit=len(jobs),
                        progress=_child_progress,
                        control=control,
                        workers=workers,
                    )
                    cfg_progress = match_checkpoint_status(ckpt)
                elif ckpt.is_file():
                    # Validate existing checkpoint and read already-saved records without running new jobs.
                    records = run_match_batch(
                        ckpt,
                        jobs,
                        limit=len(jobs),
                        control=lambda: "pause",
                        workers=1,
                    )
                    cfg_progress = match_checkpoint_status(ckpt)
                else:
                    records = []
                    cfg_progress = {
                        "completed_matches": 0,
                        "error_attempts": 0,
                        "failed_jobs_pending_retry": 0,
                    }

                cfg_progress.update(
                    requested_jobs=len(jobs),
                    pending_jobs=len(jobs) - len(records),
                    run_status=cfg_stop or ("completed" if len(records) == len(jobs) else "incomplete"),
                )
                _export_config_report_safe(
                    records,
                    config_out,
                    f"matches {p}p {deck} ({policy})",
                    progress=cfg_progress,
                    replace_existing=resume,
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
                    "failed_jobs_pending_retry": cfg_progress["failed_jobs_pending_retry"],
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
    if stop_status is not None:
        run_status = stop_status
    elif (
        totals["saved_matches"] == totals["requested_matches"]
        and totals["failed_jobs_pending_retry"] == 0
    ):
        run_status = "completed"
    else:
        run_status = "incomplete"

    study_summary = {
        "kind": "match_study",
        "coverage_version": MATCH_COVERAGE["version"],
        "run_status": run_status,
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
    (output / "study_summary.csv").write_text(
        render_study_csv(study_summary), encoding="utf-8", newline="\n"
    )
    (output / "report.html").write_text(
        render_study_html(study_summary), encoding="utf-8", newline="\n"
    )
    return study_summary


def _validate_study_slug(slug: object) -> str:
    if (
        not isinstance(slug, str)
        or not slug
        or slug in (".", "..")
        or "/" in slug
        or "\\" in slug
        or Path(slug).name != slug
    ):
        raise CombatError(f"invalid study configuration slug: {slug!r}")
    return slug


def verify_study_export(directory: Path, *, workers: int = 1) -> int:
    """Deterministically replay-verify an exported multi-config match study."""
    if type(workers) is not int or workers < 1:
        raise CombatError("workers must be a positive integer")
    directory = Path(directory)
    summary_path = directory / "study_summary.json"
    if not summary_path.is_file():
        raise CombatError("study_summary.json not found in study directory")
    try:
        summary = json.loads(summary_path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise CombatError(f"invalid study_summary.json: {exc}") from exc
    if not isinstance(summary, dict) or summary.get("kind") != "match_study":
        raise CombatError("study_summary.json is not a match_study report")
    if summary.get("coverage_version") != MATCH_COVERAGE["version"]:
        raise CombatError(
            f"study coverage version mismatch: expected {MATCH_COVERAGE['version']}, "
            f"got {summary.get('coverage_version')!r}"
        )
    if "run_status" in summary and summary["run_status"] not in VALID_STUDY_RUN_STATUSES:
        raise CombatError(f"study_summary.json has invalid run_status: {summary['run_status']!r}")

    params = summary.get("parameters")
    if not isinstance(params, dict) or not isinstance(params.get("verify"), bool):
        raise CombatError("study_summary.json has invalid parameters")
    param_players = params.get("players")
    if (
        not isinstance(param_players, list)
        or not param_players
        or any(type(p) is not int or p not in VALID_PLAYERS for p in param_players)
        or len(set(param_players)) != len(param_players)
    ):
        raise CombatError("study_summary.json has invalid parameters.players")
    param_decks = params.get("decks")
    if (
        not isinstance(param_decks, list)
        or not param_decks
        or any(d not in VALID_DECKS for d in param_decks)
        or len(set(param_decks)) != len(param_decks)
    ):
        raise CombatError("study_summary.json has invalid parameters.decks")
    param_policies = params.get("policies")
    if (
        not isinstance(param_policies, list)
        or not param_policies
        or any(pol not in POLICIES for pol in param_policies)
        or len(set(param_policies)) != len(param_policies)
    ):
        raise CombatError("study_summary.json has invalid parameters.policies")
    param_seeds = params.get("seeds")
    if type(param_seeds) is not int or param_seeds < 1:
        raise CombatError("study_summary.json has invalid parameters.seeds")
    if type(params.get("command_limit")) is not int or params["command_limit"] < 1:
        raise CombatError("study_summary.json has invalid parameters.command_limit")
    if type(params.get("workers")) is not int or params["workers"] < 1:
        raise CombatError("study_summary.json has invalid parameters.workers")

    expected_slugs = {
        f"p{p}-{d}-{pol}"
        for p in param_players
        for d in param_decks
        for pol in param_policies
    }
    rows = summary.get("rows")
    if not isinstance(rows, list) or not rows:
        raise CombatError("study_summary.json must contain a non-empty rows list")

    seen_slugs: set[str] = set()
    child_run_statuses: list[str] = []
    expected_agg: dict[str, dict] = {}
    total_verified = 0

    for row in rows:
        if not isinstance(row, dict):
            raise CombatError("study_summary.json contains a non-object row")
        slug = _validate_study_slug(row.get("slug"))
        if slug in seen_slugs:
            raise CombatError(f"duplicate study configuration slug: {slug!r}")
        if slug not in expected_slugs:
            raise CombatError(f"unexpected study configuration slug not in parameters: {slug!r}")
        seen_slugs.add(slug)

        players = row.get("players")
        if type(players) is not int or players not in VALID_PLAYERS:
            raise CombatError(f"invalid study row players value: {players!r}")
        deck = row.get("deck")
        if deck not in VALID_DECKS:
            raise CombatError(f"invalid study row deck value: {deck!r}")
        policy = row.get("policy")
        if policy not in POLICIES:
            raise CombatError(f"invalid study row policy value: {policy!r}")
        if slug != f"p{players}-{deck}-{policy}":
            raise CombatError(f"study row slug {slug!r} does not match configuration p{players}-{deck}-{policy}")
        if type(row.get("requested_matches")) is not int or row["requested_matches"] != param_seeds * players:
            raise CombatError(f"invalid study row requested_matches for {slug}")
        if type(row.get("failed_jobs_pending_retry")) is not int or row["failed_jobs_pending_retry"] < 0:
            raise CombatError(f"invalid study row failed_jobs_pending_retry for {slug}")

        cfg_dir = directory / slug
        if not cfg_dir.is_dir():
            raise CombatError(f"missing study configuration directory: {slug}")
        verified_count = verify_match_export(cfg_dir, workers=workers)
        try:
            cfg_summary = json.loads((cfg_dir / "summary.json").read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            raise CombatError(f"invalid summary.json in {slug}: {exc}") from exc

        expected_seat_wins = {
            f"P{i}": cfg_summary["winner_by_seat"].get(f"P{i}", 0)
            for i in range(1, players + 1)
        }
        expected_verified_row = verified_count if params["verify"] else None
        checks = {
            "saved_matches": cfg_summary["total_matches"],
            "completed_matches": cfg_summary["completed_matches"],
            "incomplete_matches": cfg_summary["incomplete_matches"],
            "rules_draws": cfg_summary["rules_draws"],
            "experimental_seat_wins": cfg_summary["experimental_seat_wins"],
            "winner_by_seat": expected_seat_wins,
            "mean_turns": cfg_summary["turn_stats"]["mean"],
            "verified_matches": expected_verified_row,
        }
        cfg_progress = cfg_summary.get("progress")
        if isinstance(cfg_progress, dict):
            if "requested_jobs" in cfg_progress:
                checks["requested_matches"] = cfg_progress["requested_jobs"]
            if "failed_jobs_pending_retry" in cfg_progress:
                checks["failed_jobs_pending_retry"] = cfg_progress["failed_jobs_pending_retry"]
            if "run_status" in cfg_progress:
                child_status = cfg_progress["run_status"]
                if child_status not in VALID_STUDY_RUN_STATUSES:
                    raise CombatError(f"invalid child run_status in {slug}: {child_status!r}")
                req_jobs = cfg_progress.get("requested_jobs", row["requested_matches"])
                failed_jobs = cfg_progress.get("failed_jobs_pending_retry", row["failed_jobs_pending_retry"])
                if "pending_jobs" in cfg_progress and cfg_progress["pending_jobs"] != req_jobs - verified_count:
                    raise CombatError(f"child pending_jobs mismatch in {slug}")
                child_done = verified_count == req_jobs and failed_jobs == 0
                if child_done and child_status != "completed":
                    raise CombatError(
                        f"child run_status {child_status!r} in {slug} contradicts completed progress"
                    )
                if not child_done and child_status == "completed":
                    raise CombatError(
                        f"child run_status 'completed' in {slug} contradicts incomplete progress"
                    )
                child_run_statuses.append(child_status)
        if verified_count != cfg_summary["total_matches"]:
            raise CombatError(f"verified match count mismatch in {slug}")
        for field, expected_value in checks.items():
            if row.get(field) != expected_value:
                raise CombatError(f"study_summary.json row {slug!r} field {field!r} mismatch")

        bucket = expected_agg.setdefault(
            str(players),
            {
                "saved_matches": 0,
                "completed_matches": 0,
                "incomplete_matches": 0,
                "winner_by_seat": {f"P{i}": 0 for i in range(1, players + 1)},
            },
        )
        bucket["saved_matches"] += row["saved_matches"]
        bucket["completed_matches"] += row["completed_matches"]
        bucket["incomplete_matches"] += row["incomplete_matches"]
        for seat, count in expected_seat_wins.items():
            bucket["winner_by_seat"][seat] += count
        total_verified += verified_count

    if seen_slugs != expected_slugs:
        missing = sorted(expected_slugs - seen_slugs)
        raise CombatError(f"study_summary.json is missing expected configurations: {missing}")

    expected_totals = {
        "configurations": len(rows),
        "requested_matches": sum(r["requested_matches"] for r in rows),
        "saved_matches": sum(r["saved_matches"] for r in rows),
        "completed_matches": sum(r["completed_matches"] for r in rows),
        "incomplete_matches": sum(r["incomplete_matches"] for r in rows),
        "rules_draws": sum(r["rules_draws"] for r in rows),
        "verified_matches": total_verified if params["verify"] else None,
        "failed_jobs_pending_retry": sum(r["failed_jobs_pending_retry"] for r in rows),
    }
    if summary.get("totals") != expected_totals:
        raise CombatError("study_summary.json totals do not match verified configuration summaries")
    if summary.get("aggregate_wins_by_players") != expected_agg:
        raise CombatError("study_summary.json aggregate_wins_by_players does not match verified rows")
    if "run_status" in summary:
        if "cancelled" in child_run_statuses:
            expected_run_status = "cancelled"
        elif "paused" in child_run_statuses:
            expected_run_status = "paused"
        elif (
            expected_totals["saved_matches"] == expected_totals["requested_matches"]
            and expected_totals["failed_jobs_pending_retry"] == 0
        ):
            expected_run_status = "completed"
        else:
            expected_run_status = "incomplete"
        if summary["run_status"] != expected_run_status:
            raise CombatError(
                f"study_summary.json run_status {summary['run_status']!r} does not match "
                f"verified configuration progress ({expected_run_status!r})"
            )

    md_path = directory / "study_summary.md"
    if not md_path.is_file():
        raise CombatError("study_summary.md not found in study directory")
    try:
        expected_md = render_study_markdown(summary)
        actual_md = md_path.read_text(encoding="utf-8")
    except (KeyError, TypeError, ValueError, OSError) as exc:
        raise CombatError(f"study_summary.md verification failed: {exc}") from exc
    if actual_md != expected_md:
        raise CombatError("study_summary.md does not match study_summary.json")

    csv_path = directory / "study_summary.csv"
    if not csv_path.is_file():
        raise CombatError("study_summary.csv not found in study directory")
    try:
        expected_csv = render_study_csv(summary)
        actual_csv = csv_path.read_text(encoding="utf-8")
    except (KeyError, TypeError, ValueError, OSError) as exc:
        raise CombatError(f"study_summary.csv verification failed: {exc}") from exc
    if actual_csv != expected_csv:
        raise CombatError("study_summary.csv does not match study_summary.json")

    html_path = directory / "report.html"
    if not html_path.is_file():
        raise CombatError("report.html not found in study directory")
    try:
        expected_html = render_study_html(summary)
        actual_html = html_path.read_text(encoding="utf-8")
    except (KeyError, TypeError, ValueError, OSError) as exc:
        raise CombatError(f"report.html verification failed: {exc}") from exc
    if actual_html != expected_html:
        raise CombatError("report.html does not match study_summary.json")

    return total_verified


def _reject_nonfinite_json(token: str) -> None:
    raise ValueError(f"non-finite JSON constant: {token}")


def _validate_compare_row(row: object, label: str) -> str:
    if not isinstance(row, dict):
        raise CombatError(f"{label} study_summary.json contains a non-object row")
    slug = _validate_study_slug(row.get("slug"))
    players = row.get("players")
    if type(players) is not int or players not in VALID_PLAYERS:
        raise CombatError(f"invalid {label} row players for {slug!r}")
    deck = row.get("deck")
    if deck not in VALID_DECKS:
        raise CombatError(f"invalid {label} row deck for {slug!r}")
    policy = row.get("policy")
    if policy not in POLICIES:
        raise CombatError(f"invalid {label} row policy for {slug!r}")
    if slug != f"p{players}-{deck}-{policy}":
        raise CombatError(
            f"{label} row slug {slug!r} does not match configuration p{players}-{deck}-{policy}"
        )
    for key in ("saved_matches", "experimental_seat_wins", "incomplete_matches"):
        val = row.get(key)
        if type(val) is not int or val < 0:
            raise CombatError(f"invalid {label} row {key!r} for {slug!r}")
    saved_matches = row["saved_matches"]
    incomplete_matches = row["incomplete_matches"]
    experimental_seat_wins = row["experimental_seat_wins"]
    if incomplete_matches > saved_matches:
        raise CombatError(f"invalid {label} row incomplete_matches > saved_matches for {slug!r}")
    completed_matches = saved_matches - incomplete_matches
    if experimental_seat_wins > completed_matches:
        raise CombatError(f"invalid {label} row experimental_seat_wins > completed_matches for {slug!r}")
    mean_turns = row.get("mean_turns")
    if type(mean_turns) not in (int, float) or not math.isfinite(mean_turns) or mean_turns < 0:
        raise CombatError(f"invalid {label} row 'mean_turns' for {slug!r}")
    wins = row.get("winner_by_seat")
    expected_seats = {f"P{i}" for i in range(1, players + 1)}
    if (
        not isinstance(wins, dict)
        or set(wins) != expected_seats
        or any(type(count) is not int or count < 0 for count in wins.values())
    ):
        raise CombatError(f"invalid {label} row 'winner_by_seat' for {slug!r}")
    total_seat_wins = sum(wins.values())
    if total_seat_wins > completed_matches or experimental_seat_wins > total_seat_wins:
        raise CombatError(f"invalid {label} row 'winner_by_seat' sum for {slug!r}")
    return slug


def _load_study_summary_for_compare(directory: Path, label: str) -> dict:
    directory = Path(directory)
    summary_path = directory / "study_summary.json"
    if not summary_path.is_file():
        raise CombatError(f"{label} study_summary.json not found in {directory}")
    try:
        summary = json.loads(
            summary_path.read_text(encoding="utf-8"),
            parse_constant=_reject_nonfinite_json,
        )
    except (OSError, ValueError) as exc:
        raise CombatError(f"invalid {label} study_summary.json: {exc}") from exc
    if not isinstance(summary, dict) or summary.get("kind") != "match_study":
        raise CombatError(f"{label} directory is not a match_study report")
    if "run_status" in summary and summary["run_status"] not in VALID_STUDY_RUN_STATUSES:
        raise CombatError(f"{label} study_summary.json has invalid run_status: {summary['run_status']!r}")
    rows = summary.get("rows")
    if not isinstance(rows, list) or not rows:
        raise CombatError(f"{label} study_summary.json must contain a non-empty rows list")
    totals = summary.get("totals")
    if not isinstance(totals, dict):
        raise CombatError(f"{label} study_summary.json is missing a valid totals object")
    for key in ("saved_matches", "completed_matches", "incomplete_matches", "rules_draws"):
        val = totals.get(key)
        if type(val) is not int or val < 0:
            raise CombatError(f"{label} study_summary.json has invalid totals.{key}")
    if totals["completed_matches"] + totals["incomplete_matches"] != totals["saved_matches"]:
        raise CombatError(f"{label} study_summary.json totals completed+incomplete != saved_matches")
    if totals["rules_draws"] > totals["completed_matches"]:
        raise CombatError(f"{label} study_summary.json totals rules_draws > completed_matches")
    return summary


def compare_study_exports(
    baseline_dir: Path,
    candidate_dir: Path,
    *,
    verify: bool = False,
    workers: int = 1,
) -> dict:
    """Compare two exported multi-config match studies fail-closed."""
    if type(verify) is not bool:
        raise CombatError("verify must be a boolean")
    if type(workers) is not int or workers < 1:
        raise CombatError("workers must be a positive integer")
    baseline_dir = Path(baseline_dir)
    candidate_dir = Path(candidate_dir)
    if verify:
        verify_study_export(baseline_dir, workers=workers)
        verify_study_export(candidate_dir, workers=workers)

    base = _load_study_summary_for_compare(baseline_dir, "baseline")
    cand = _load_study_summary_for_compare(candidate_dir, "candidate")

    base_by_slug = {}
    for row in base["rows"]:
        slug = _validate_compare_row(row, "baseline")
        if slug in base_by_slug:
            raise CombatError(f"duplicate slug in baseline study: {slug!r}")
        base_by_slug[slug] = row
    cand_by_slug = {}
    for row in cand["rows"]:
        slug = _validate_compare_row(row, "candidate")
        if slug in cand_by_slug:
            raise CombatError(f"duplicate slug in candidate study: {slug!r}")
        cand_by_slug[slug] = row

    for label, summary_obj in (("baseline", base), ("candidate", cand)):
        summary_rows = summary_obj["rows"]
        summary_totals = summary_obj["totals"]
        if summary_totals["saved_matches"] != sum(r["saved_matches"] for r in summary_rows):
            raise CombatError(f"{label} study_summary.json totals.saved_matches does not match rows")
        if summary_totals["incomplete_matches"] != sum(r["incomplete_matches"] for r in summary_rows):
            raise CombatError(f"{label} study_summary.json totals.incomplete_matches does not match rows")

    if set(base_by_slug) != set(cand_by_slug):
        only_base = sorted(set(base_by_slug) - set(cand_by_slug))
        only_cand = sorted(set(cand_by_slug) - set(base_by_slug))
        raise CombatError(
            f"study configuration sets differ (baseline-only={only_base}, candidate-only={only_cand})"
        )

    rows = []
    for base_row in base["rows"]:
        slug = base_row["slug"]
        cand_row = cand_by_slug[slug]
        players = base_row["players"]
        if (cand_row.get("players"), cand_row.get("deck"), cand_row.get("policy")) != (
            players,
            base_row["deck"],
            base_row["policy"],
        ):
            raise CombatError(f"configuration mismatch for {slug!r}")
        seat_deltas = {
            f"P{i}": cand_row["winner_by_seat"].get(f"P{i}", 0) - base_row["winner_by_seat"].get(f"P{i}", 0)
            for i in range(1, players + 1)
        }
        rows.append({
            "slug": slug,
            "players": players,
            "deck": base_row["deck"],
            "policy": base_row["policy"],
            "baseline_saved_matches": base_row["saved_matches"],
            "candidate_saved_matches": cand_row["saved_matches"],
            "saved_matches_delta": cand_row["saved_matches"] - base_row["saved_matches"],
            "baseline_experimental_seat_wins": base_row["experimental_seat_wins"],
            "candidate_experimental_seat_wins": cand_row["experimental_seat_wins"],
            "experimental_seat_wins_delta": cand_row["experimental_seat_wins"] - base_row["experimental_seat_wins"],
            "baseline_mean_turns": base_row["mean_turns"],
            "candidate_mean_turns": cand_row["mean_turns"],
            "mean_turns_delta": round(cand_row["mean_turns"] - base_row["mean_turns"], 4),
            "incomplete_matches_delta": cand_row["incomplete_matches"] - base_row["incomplete_matches"],
            "winner_by_seat_delta": seat_deltas,
        })

    totals_delta = {
        "configurations": len(rows),
        "saved_matches_delta": cand["totals"]["saved_matches"] - base["totals"]["saved_matches"],
        "completed_matches_delta": cand["totals"]["completed_matches"] - base["totals"]["completed_matches"],
        "incomplete_matches_delta": cand["totals"]["incomplete_matches"] - base["totals"]["incomplete_matches"],
        "rules_draws_delta": cand["totals"]["rules_draws"] - base["totals"]["rules_draws"],
        "experimental_seat_wins_delta": sum(r["experimental_seat_wins_delta"] for r in rows),
    }

    return {
        "kind": "match_study_comparison",
        "verified": verify,
        "baseline": {
            "directory": str(baseline_dir),
            "coverage_version": base.get("coverage_version"),
            "run_status": base.get("run_status", "completed"),
            "totals": base["totals"],
        },
        "candidate": {
            "directory": str(candidate_dir),
            "coverage_version": cand.get("coverage_version"),
            "run_status": cand.get("run_status", "completed"),
            "totals": cand["totals"],
        },
        "totals_delta": totals_delta,
        "rows": rows,
        "methodology_note": METHODOLOGY_NOTE,
    }


def _signed(value: int) -> str:
    return f"+{value}" if value > 0 else str(value)


def render_study_comparison_markdown(comparison: dict) -> str:
    td = comparison["totals_delta"]
    lines = [
        "# Combat Lab Study Comparison",
        "",
        f"- Baseline: `{comparison['baseline']['directory']}` (coverage `v{comparison['baseline']['coverage_version']}`, status `{comparison['baseline']['run_status']}`)",
        f"- Candidate: `{comparison['candidate']['directory']}` (coverage `v{comparison['candidate']['coverage_version']}`, status `{comparison['candidate']['run_status']}`)",
        f"- Replay-verified before compare: `{comparison['verified']}`",
        f"- Totals delta: saved `{_signed(td['saved_matches_delta'])}`, "
        f"completed `{_signed(td['completed_matches_delta'])}`, "
        f"incomplete `{_signed(td['incomplete_matches_delta'])}`, "
        f"exp-seat wins `{_signed(td['experimental_seat_wins_delta'])}`",
        "",
        "## Per-Configuration Deltas (Candidate − Baseline)",
        "",
        "| Config | Exp-seat wins (B → C) | Delta | Mean turns (B → C) | Delta | Seat-win deltas |",
        "|---|---:|---:|---:|---:|---|",
    ]
    for row in comparison["rows"]:
        seat_delta_str = ", ".join(
            f"P{i} {_signed(row['winner_by_seat_delta'].get(f'P{i}', 0))}"
            for i in range(1, row["players"] + 1)
        )
        turns_delta = row["mean_turns_delta"]
        turns_delta_str = f"+{turns_delta:.2f}" if turns_delta > 0 else f"{turns_delta:.2f}"
        lines.append(
            f"| `{row['slug']}` | "
            f"{row['baseline_experimental_seat_wins']} → {row['candidate_experimental_seat_wins']} | "
            f"{_signed(row['experimental_seat_wins_delta'])} | "
            f"{row['baseline_mean_turns']:.2f} → {row['candidate_mean_turns']:.2f} | "
            f"{turns_delta_str} | {seat_delta_str} |"
        )
    lines.extend([
        "",
        "## Methodological Limits",
        "",
        comparison["methodology_note"],
        "",
    ])
    return "\n".join(lines)
