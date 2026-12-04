<#
.SYNOPSIS
    Zero-token-idle GitHub poller for Codex on SD_Desktop.
.DESCRIPTION
    Checks sdellin12/Game via the gh CLI for actionable Codex work (approved codex/* PRs
    to merge, REQUEST_CHANGES on codex/* PRs, antigravity/* PRs needing review, unblocked
    ready-for-agent issues, or explicit Next-for-Codex handoffs on Issue #75).
    Exits 0 immediately without invoking Codex when no actionable state has changed.
.EXAMPLE
    powershell -NoProfile -ExecutionPolicy Bypass -File scripts\codex_poll.ps1 -DryRun
.EXAMPLE
    # Windows Task Scheduler (every 20 minutes):
    # Program: powershell.exe
    # Arguments: -NoProfile -WindowStyle Hidden -ExecutionPolicy Bypass -File "C:\path\to\Game\scripts\codex_poll.ps1"
#>
[CmdletBinding()]
param(
    [string]$RepoPath = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path,
    [string]$Repo = "sdellin12/Game",
    [int]$BoardIssue = 75,
    [string]$CodexCommand = "codex",
    [switch]$DryRun,
    [switch]$Force
)

Set-StrictMode -Version Latest
$ErrorActionPreference = "Stop"

$LockPath = Join-Path $env:TEMP "crucible-codex-poll.lock"
$StatePath = Join-Path $env:TEMP "crucible-codex-poll.state"
$LogDir = Join-Path $RepoPath "lab-runs"
$LogPath = Join-Path $LogDir "codex-poll.log"

function Write-Log {
    param([string]$Message)
    if (-not (Test-Path $LogDir)) {
        New-Item -ItemType Directory -Path $LogDir -Force | Out-Null
    }
    $stamp = (Get-Date).ToUniversalTime().ToString("yyyy-MM-ddTHH:mm:ssZ")
    $line = "[$stamp] $Message"
    Add-Content -Path $LogPath -Value $line -Encoding UTF8
    Write-Output $line
}

function Get-Sha256 {
    param([string]$Text)
    $sha = [System.Security.Cryptography.SHA256]::Create()
    try {
        $bytes = [System.Text.Encoding]::UTF8.GetBytes($Text)
        $hash = $sha.ComputeHash($bytes)
        return ([System.BitConverter]::ToString($hash) -replace "-", "").ToLowerInvariant()
    } finally {
        $sha.Dispose()
    }
}

# Prevent overlapping runs (clear stale lock older than 45 minutes)
if (Test-Path $LockPath) {
    $age = (Get-Date) - (Get-Item $LockPath).LastWriteTime
    if ($age.TotalMinutes -lt 45) {
        Write-Log "SKIP: previous codex_poll run is still active (lock age $([int]$age.TotalMinutes)m)."
        exit 0
    }
    Remove-Item -Path $LockPath -Force -ErrorAction SilentlyContinue
}

Set-Content -Path $LockPath -Value $PID -Encoding ASCII
try {
    Push-Location $RepoPath
    try {
        # Fetch GitHub state using gh CLI (0 LLM tokens)
        $prsRaw = & gh pr list --repo $Repo --state open --json number,title,headRefName,labels,updatedAt,comments 2>&1
        if ($LASTEXITCODE -ne 0) { throw "gh pr list failed: $prsRaw" }
        $issuesRaw = & gh issue list --repo $Repo --state open --json number,title,labels,updatedAt 2>&1
        if ($LASTEXITCODE -ne 0) { throw "gh issue list failed: $issuesRaw" }
        $boardRaw = & gh issue view $BoardIssue --repo $Repo --json comments 2>&1
        if ($LASTEXITCODE -ne 0) { throw "gh issue view #$BoardIssue failed: $boardRaw" }

        $prs = @($prsRaw | ConvertFrom-Json)
        $issues = @($issuesRaw | ConvertFrom-Json)
        $board = $boardRaw | ConvertFrom-Json

        $actionable = New-Object System.Collections.Generic.List[string]

        # 1. Check codex/* PRs for Antigravity verdict (APPROVE / REQUEST_CHANGES)
        foreach ($pr in $prs) {
            $labelNames = @($pr.labels | ForEach-Object { $_.name })
            $lastComment = if ($pr.comments.Count -gt 0) { $pr.comments[$pr.comments.Count - 1] } else { $null }
            $lastBody = if ($lastComment) { [string]$lastComment.body } else { "" }

            if ($pr.headRefName -like "codex/*") {
                if ($lastBody -match "(?i)\b(APPROVE|REQUEST_CHANGES)\b") {
                    $actionable.Add("codex-pr#$($pr.number):$($Matches[1].ToUpper()):$($lastComment.id)")
                }
            } elseif ($pr.headRefName -like "antigravity/*" -and ($labelNames -contains "needs-review")) {
                # Needs Codex review if no comment yet or latest comment is not a Codex verdict
                $alreadyVerdict = ($lastBody -match "(?i)(^|\n)\s*(\*\*)?Verdict:(\*\*)?\s*\`?(APPROVE|REQUEST_CHANGES)\`?\b") -or
                                  ($lastBody -match "(?i)^\s*(APPROVE|REQUEST_CHANGES)\s*[—\-:]")
                if (-not $alreadyVerdict) {
                    $marker = if ($lastComment) { $lastComment.id } else { $pr.updatedAt }
                    $actionable.Add("review-pr#$($pr.number):$marker")
                }
            }
        }

        # 2. Check if Codex already has an in-progress issue
        $codexInProgress = @($issues | Where-Object {
            (@($_.labels | ForEach-Object { $_.name }) -contains "in-progress:codex")
        })

        # 3. Check unblocked ready-for-agent issues when Codex is idle
        if ($codexInProgress.Count -eq 0) {
            foreach ($issue in $issues) {
                if ($issue.number -eq $BoardIssue) { continue }
                $l = @($issue.labels | ForEach-Object { $_.name })
                if (($l -contains "ready-for-agent") -and
                    -not ($l -contains "coordination-board") -and
                    -not ($l -contains "in-progress:antigravity") -and
                    -not ($l -contains "in-progress:codex") -and
                    -not ($l -contains "needs-review") -and
                    -not ($l -contains "ready-for-human")) {
                    $blockedBy = (& gh api "repos/$Repo/issues/$($issue.number)" --jq ".issue_dependencies_summary.blocked_by" 2>$null)
                    if ([string]$blockedBy -eq "0" -or [string]::IsNullOrWhiteSpace($blockedBy)) {
                        $actionable.Add("claim-issue#$($issue.number):$($issue.updatedAt)")
                    }
                }
            }
        }

        # 4. Check Coordination Board #75 latest handoff for explicit Next for Codex
        if ($board.comments.Count -gt 0) {
            $latestBoard = $board.comments[$board.comments.Count - 1]
            $body = [string]$latestBoard.body
            if ($body -match "(?i)-\s*\*\*Agent:\*\*\s*antigravity" -and
                $body -match "(?i)-\s*\*\*Next for Codex:\*\*\s*(.+)") {
                $nextLine = $Matches[1].Trim()
                if ($nextLine -and ($nextLine -notmatch "(?i)^none\.?$")) {
                    $actionable.Add("board#$($BoardIssue):$($latestBoard.id)")
                }
            }
        }

        if ($actionable.Count -eq 0) {
            Write-Log "IDLE: no actionable Codex work on $Repo."
            exit 0
        }

        $fingerprint = Get-Sha256 (($actionable | Sort-Object) -join "|")
        $previous = if (Test-Path $StatePath) { (Get-Content -Path $StatePath -Raw).Trim() } else { "" }
        if (-not $Force -and $fingerprint -eq $previous) {
            Write-Log "SKIP: actionable state unchanged ($fingerprint)."
            exit 0
        }

        $summary = ($actionable -join ", ")
        Write-Log "ACTIONABLE: $summary"

        if ($DryRun) {
            Write-Log "DRY-RUN: would invoke '$CodexCommand exec' for [$summary]."
            exit 0
        }

        $prompt = @"
Scheduled multi-agent turn for Codex on $Repo (SD_Desktop).
Read AGENTS.md and docs/agents/multi-agent-workflow.md (including Section 3: Agent Coordination Board #$BoardIssue) and follow every rule strictly:
- Author != Reviewer (never self-approve; never push directly to main or to antigravity/* branches).
- Anti-nitpick rule: block only on real bugs, spec/ADR/glossary violations, or failing tests.
- Max 2 review rounds: if still disagreed after 2 rounds, swap needs-review -> ready-for-human.
- Never claim or close Coordination Board #$BoardIssue.

Actionable items detected: $summary

Execute in priority order:
1. Check open codex/* PRs: merge any APPROVED by Antigravity (gh pr merge <pr> --merge --delete-branch) and fast-forward main; address any REQUEST_CHANGES.
2. Review any open antigravity/* PRs labeled needs-review (run focused tests + py -3 scripts/audit_docs.py + git diff --check, then post one concise APPROVE or REQUEST_CHANGES comment).
3. If you have no in-progress:codex issue and an unblocked ready-for-agent issue exists (excluding #$BoardIssue), claim it with in-progress:codex on codex/issue-<n>-<slug>, implement, test, and open a needs-review PR.
4. If you took any action, post one concise <!-- HANDOFF --> comment on #$BoardIssue stating Done, Next for Codex, Next for Antigravity, and Notes. Do not post if no action was taken.
"@

        & $CodexCommand exec --cd $RepoPath $prompt 2>&1 | Tee-Object -FilePath $LogPath -Append
        if ($LASTEXITCODE -ne 0) {
            throw "$CodexCommand exec exited with code $LASTEXITCODE"
        }

        Set-Content -Path $StatePath -Value $fingerprint -Encoding ASCII
        Write-Log "DONE: turn completed cleanly ($fingerprint)."
    } finally {
        Pop-Location
    }
} finally {
    Remove-Item -Path $LockPath -Force -ErrorAction SilentlyContinue
}
