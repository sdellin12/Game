<#
.SYNOPSIS
    Zero-token-idle GitHub poller for Codex on SD_Desktop.
.DESCRIPTION
    Checks sdellin12/Game via the gh CLI for actionable Codex work (tagged
    cross-agent verdicts on codex/* PRs, antigravity/* PRs needing review on
    their current head, unblocked ready-for-agent issues, or complete 5-line
    <!-- HANDOFF --> comments with Next for Codex on Issue #75). Holds an
    exclusive OS file lock for the entire run and exits 0 silently with zero
    repo writes and zero LLM tokens when idle or unchanged.
.EXAMPLE
    powershell.exe -NoProfile -ExecutionPolicy Bypass -File scripts\codex_poll.ps1 -DryRun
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

function Acquire-ExclusiveLock {
    param([string]$Path)
    try {
        $stream = [System.IO.File]::Open(
            $Path,
            [System.IO.FileMode]::OpenOrCreate,
            [System.IO.FileAccess]::ReadWrite,
            [System.IO.FileShare]::None
        )
        $stream.SetLength(0)
        $payload = [System.Text.Encoding]::ASCII.GetBytes("$PID")
        $stream.Write($payload, 0, $payload.Length)
        $stream.Flush()
        return $stream
    } catch [System.IO.IOException] {
        return $null
    }
}

function Get-StructuredVerdict {
    param([string]$Body)
    if ([string]::IsNullOrWhiteSpace($Body)) {
        return $null
    }
    if ($Body -match "(?im)^\s*(\*\*)?Verdict:(\*\*)?\s*`?(APPROVE|REQUEST_CHANGES)`?\b") {
        return $Matches[3].ToUpperInvariant()
    }
    if ($Body -match "(?im)^\s*(APPROVE|REQUEST_CHANGES)\s*[-:]") {
        return $Matches[1].ToUpperInvariant()
    }
    return $null
}

function Get-LatestCrossAgentVerdict {
    param(
        [object]$Pr,
        [string]$ExpectedReviewer,
        [Nullable[DateTimeOffset]]$LatestCommitDate
    )
    $comments = @($Pr.comments)
    for ($i = $comments.Count - 1; $i -ge 0; $i--) {
        $comment = $comments[$i]
        if ($null -ne $LatestCommitDate -and $comment.createdAt) {
            $commentDate = [DateTimeOffset]::Parse([string]$comment.createdAt)
            if ($commentDate -lt $LatestCommitDate) {
                break
            }
        }
        $body = [string]$comment.body
        $verdict = Get-StructuredVerdict -Body $body
        if ($null -eq $verdict) {
            continue
        }
        # Require explicit reviewer tag matching ExpectedReviewer (fail closed on untagged/self-authored verdicts).
        if ($body -match "(?i)<!--\s*REVIEWER:\s*(antigravity|codex)\s*-->") {
            if ($Matches[1].ToLowerInvariant() -eq $ExpectedReviewer.ToLowerInvariant()) {
                return @{
                    Verdict   = $verdict
                    CommentId = [string]$comment.id
                }
            }
        }
    }
    return $null
}

function Get-LatestHandoff {
    param([object[]]$Comments)
    for ($i = $Comments.Count - 1; $i -ge 0; $i--) {
        $comment = $Comments[$i]
        $body = [string]$comment.body
        if ($body -notmatch "(?i)<!--\s*HANDOFF\s*-->") {
            continue
        }
        $hasAgent = $body -match "(?im)^\s*-\s*\*\*Agent:\*\*\s*(antigravity|codex)\s*$"
        $agent = if ($hasAgent) { $Matches[1].ToLowerInvariant() } else { "" }
        $hasDone = $body -match "(?im)^\s*-\s*\*\*Done:\*\*\s*\S"
        $hasNextCodex = $body -match "(?im)^\s*-\s*\*\*Next for Codex:\*\*\s*(.+)$"
        $nextCodex = if ($hasNextCodex) { $Matches[1].Trim() } else { "" }
        $hasNextAg = $body -match "(?im)^\s*-\s*\*\*Next for Antigravity:\*\*\s*\S"
        $hasNotes = $body -match "(?im)^\s*-\s*\*\*Notes:\*\*\s*\S"
        if ($hasAgent -and $hasDone -and $hasNextCodex -and $hasNextAg -and $hasNotes) {
            return @{
                CommentId = [string]$comment.id
                Agent     = $agent
                NextCodex = $nextCodex
            }
        }
    }
    return $null
}

# Hold an exclusive OS file handle for the entire process lifetime (atomic, auto-released on exit/crash).
$lockStream = Acquire-ExclusiveLock -Path $LockPath
if ($null -eq $lockStream) {
    exit 0
}

try {
    Push-Location $RepoPath
    try {
        # Fetch GitHub state using gh CLI (0 LLM tokens)
        $prsRaw = & gh pr list --repo $Repo --state open --json number,title,author,headRefName,headRefOid,labels,updatedAt,comments,commits 2>&1
        if ($LASTEXITCODE -ne 0) { throw "gh pr list failed: $prsRaw" }
        $issuesRaw = & gh issue list --repo $Repo --state open --json number,title,labels,updatedAt 2>&1
        if ($LASTEXITCODE -ne 0) { throw "gh issue list failed: $issuesRaw" }
        $boardRaw = & gh issue view $BoardIssue --repo $Repo --json comments 2>&1
        if ($LASTEXITCODE -ne 0) { throw "gh issue view #$BoardIssue failed: $boardRaw" }

        $prs = @($prsRaw | ConvertFrom-Json)
        $issues = @($issuesRaw | ConvertFrom-Json)
        $board = $boardRaw | ConvertFrom-Json

        $actionable = New-Object System.Collections.Generic.List[string]

        # 1. Check open PRs using latest tagged cross-agent verdict on the current head
        foreach ($pr in $prs) {
            $labelNames = @($pr.labels | ForEach-Object { $_.name })
            $headOid = [string]$pr.headRefOid

            $latestCommitDate = $null
            if ($pr.commits.Count -gt 0) {
                $lastCommit = $pr.commits[$pr.commits.Count - 1]
                if ($lastCommit.committedDate) {
                    $latestCommitDate = [DateTimeOffset]::Parse([string]$lastCommit.committedDate)
                }
            }

            if ($pr.headRefName -like "codex/*") {
                # Trigger on latest tagged Antigravity verdict on/after the current head commit.
                $verdictInfo = Get-LatestCrossAgentVerdict -Pr $pr -ExpectedReviewer "antigravity" -LatestCommitDate $latestCommitDate
                if ($null -ne $verdictInfo) {
                    $actionable.Add("codex-pr#$($pr.number):$($verdictInfo.Verdict):$($headOid):$($verdictInfo.CommentId)")
                }
            } elseif ($pr.headRefName -like "antigravity/*" -and ($labelNames -contains "needs-review")) {
                # Needs Codex review if no tagged Codex verdict exists on/after the current head commit.
                $codexVerdict = Get-LatestCrossAgentVerdict -Pr $pr -ExpectedReviewer "codex" -LatestCommitDate $latestCommitDate
                if ($null -eq $codexVerdict) {
                    $actionable.Add("review-pr#$($pr.number):$($headOid)")
                }
            }
        }

        # 2. Check if Codex already has an in-progress issue
        $codexInProgress = @($issues | Where-Object {
            (@($_.labels | ForEach-Object { $_.name }) -contains "in-progress:codex")
        })

        # 3. Check unblocked ready-for-agent issues when Codex is idle (fail closed on API error)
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
                    $blockedOut = & gh api "repos/$Repo/issues/$($issue.number)" --jq ".issue_dependencies_summary.blocked_by" 2>&1
                    if ($LASTEXITCODE -eq 0 -and ([string]$blockedOut).Trim() -eq "0") {
                        $actionable.Add("claim-issue#$($issue.number):$($issue.updatedAt)")
                    }
                }
            }
        }

        # 4. Check Coordination Board #75 for latest complete 5-line <!-- HANDOFF --> from Antigravity
        $handoff = Get-LatestHandoff -Comments @($board.comments)
        if ($null -ne $handoff -and $handoff.Agent -eq "antigravity") {
            if ($handoff.NextCodex -and ($handoff.NextCodex -notmatch "(?i)^none\.?$")) {
                $actionable.Add("board#$($BoardIssue):$($handoff.CommentId)")
            }
        }

        # Silent zero-change exit when idle
        if ($actionable.Count -eq 0) {
            exit 0
        }

        $fingerprint = Get-Sha256 (($actionable | Sort-Object) -join "|")
        $previous = if (Test-Path $StatePath) { (Get-Content -Path $StatePath -Raw).Trim() } else { "" }
        if (-not $Force -and $fingerprint -eq $previous) {
            exit 0
        }

        $summary = ($actionable -join ", ")
        if ($DryRun) {
            Write-Output "DRY-RUN: actionable [$summary] (fingerprint $fingerprint)."
            exit 0
        }

        Write-Log "ACTIONABLE: $summary"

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
2. Review any open antigravity/* PRs labeled needs-review (run focused tests + py -3 scripts/audit_docs.py + git diff --check, then post one concise APPROVE or REQUEST_CHANGES comment starting with '<!-- REVIEWER: codex -->').
3. If you have no in-progress:codex issue and an unblocked ready-for-agent issue exists (excluding #$BoardIssue), claim it with in-progress:codex on codex/issue-<n>-<slug>, implement, test, and open a needs-review PR.
4. If you took any action, post one comment on #$BoardIssue using this exact 5-line format (do not post if no action was taken):
<!-- HANDOFF -->
- **Agent:** codex
- **Done:** <PR/commit/verdict>
- **Next for Codex:** <PR to review/merge, issue to claim, or none>
- **Next for Antigravity:** <PR to review/merge, issue to claim, or none>
- **Notes:** <sequencing/conflict notes or none>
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
    $lockStream.Dispose()
}
