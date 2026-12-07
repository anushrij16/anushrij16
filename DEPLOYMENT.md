# Deployment and Maintenance

Run these blocks in order in one PowerShell session with GitHub access. The initial implementation is committed locally. The remote destination and workflows still require live verification.

## 1. Verify identity and look up the destination

    $profilePath = 'C:\Users\anu34\GitHub-Profile-Upgrade\anushrij16'
    $profileRepo = 'anushrij16/anushrij16'
    $profileUrl = 'https://github.com/anushrij16/anushrij16.git'
    Set-Location -LiteralPath $profilePath
    gh auth status --hostname github.com
    $identityJson = gh api user --jq '{login,id}'
    if ($LASTEXITCODE -ne 0) { throw 'GitHub identity check failed.' }
    $identity = $identityJson | ConvertFrom-Json
    if ($identity.login -cne 'anushrij16') { throw 'Wrong GitHub account.' }
    $commitAddress = "$($identity.id)+anushrij16@users.noreply.github.com"
    $lookup = gh api "repos/$profileRepo" 2>&1
    $lookupExit = $LASTEXITCODE
    $lookupText = $lookup | Out-String
    if ($lookupExit -ne 0 -and $lookupText -notmatch '\bHTTP 404\b') { throw 'Repository lookup failed. Resolve the error before continuing.' }
    $mustCreate = $lookupExit -ne 0
    if (-not $mustCreate) {
        $metadata = $lookupText | ConvertFrom-Json
        if ($metadata.full_name -cne $profileRepo -or $metadata.private) { throw 'Unexpected destination or private repository. Review before continuing.' }
        $metadata | Select-Object full_name, default_branch, private
    }

If sign-in fails, use gh auth login --hostname github.com --web and repeat step 1.

## 2. Review the local release and create the remote only if absent

    python -m unittest discover -s tests -v
    if ($LASTEXITCODE -ne 0) { throw 'Tests failed.' }
    git status --short
    git show --stat --oneline HEAD
    $releaseFiles = @(git ls-tree -r --name-only HEAD)
    if ($LASTEXITCODE -ne 0) { throw 'Local release commit is missing.' }
    $releaseFiles
    gh auth setup-git --hostname github.com
    if ($LASTEXITCODE -ne 0) { throw 'Git credential setup failed.' }
    if ($mustCreate) {
        gh repo create $profileRepo --public --description 'Developer portfolio and public project directory'
        if ($LASTEXITCODE -ne 0) { throw 'Creation failed. Recheck the destination.' }
    }
    $destinationJson = gh repo view $profileRepo --json nameWithOwner,isPrivate,defaultBranchRef
    if ($LASTEXITCODE -ne 0) { throw 'Could not verify the destination.' }
    $destination = $destinationJson | ConvertFrom-Json
    if ($destination.nameWithOwner -cne $profileRepo -or $destination.isPrivate) { throw 'Invalid publishing destination.' }
    $branch = if ($destination.defaultBranchRef.name) { $destination.defaultBranchRef.name } else { 'main' }
    $remoteRefs = @(git ls-remote $profileUrl)
    if ($LASTEXITCODE -ne 0) { throw 'Remote reference lookup failed.' }
    $remoteRefs

## 3A. Push if the remote has no refs

    $currentRefs = @(git ls-remote $profileUrl)
    if ($LASTEXITCODE -ne 0 -or $currentRefs.Count -ne 0) { throw 'The remote is unavailable or has history. Review it before pushing.' }
    git push $profileUrl "HEAD:refs/heads/$branch"
    if ($LASTEXITCODE -ne 0) { throw 'Push failed. Do not force push.' }

## 3B. If the remote has history, inspect and merge in a separate checkout

    $mergePath = Join-Path (Split-Path -Parent $profilePath) ('profile-merge-' + [guid]::NewGuid().ToString('N'))
    git clone --branch $branch $profileUrl $mergePath
    if ($LASTEXITCODE -ne 0) { throw 'Clone failed. Check the remote default branch.' }
    git -C $mergePath log -5 --oneline
    git -C $mergePath ls-files
    $existingReadme = Join-Path $mergePath 'README.md'
    if (Test-Path -LiteralPath $existingReadme) { Get-Content -Raw -LiteralPath $existingReadme }
    $overlaps = @()
    foreach ($relative in $releaseFiles) {
        $source = Join-Path $profilePath $relative
        $target = Join-Path $mergePath $relative
        if (Test-Path -LiteralPath $target) {
            if ((Get-FileHash -LiteralPath $source).Hash -ne (Get-FileHash -LiteralPath $target).Hash) {
                $overlaps += $relative
            }
        } else {
            New-Item -ItemType Directory -Force -Path (Split-Path -Parent $target) | Out-Null
            Copy-Item -LiteralPath $source -Destination $target
        }
    }
    foreach ($relative in $overlaps) {
        git diff --no-index -- (Join-Path $mergePath $relative) (Join-Path $profilePath $relative)
    }

Merge each overlapping file by hand in the separate checkout, retaining existing README sections and assets. Bring over the new marker pairs and LinkedIn links. Review overlapping workflows and configurations. Then run:

    Set-Location -LiteralPath $mergePath
    python -m unittest discover -s tests -v
    if ($LASTEXITCODE -ne 0) { throw 'Merged profile tests failed.' }
    git add -- $releaseFiles
    if ($LASTEXITCODE -ne 0) { throw 'Staging failed.' }
    git diff --cached --check
    if ($LASTEXITCODE -ne 0) { throw 'Fix staged formatting before continuing.' }
    git diff --cached --stat
    git diff --cached --name-only

After reviewing the staged files:

    git -c 'user.name=Anushri J' -c "user.email=$commitAddress" commit -m 'Publish developer profile and automation'
    if ($LASTEXITCODE -ne 0) { throw 'Commit failed. If there are no changes, check whether the release is already present.' }
    git push $profileUrl "HEAD:refs/heads/$branch"
    if ($LASTEXITCODE -ne 0) { throw 'Push failed. Review remote changes or branch rules. Do not force push.' }

## 4. Verify the default branch and activate Actions if needed

    $defaultBranch = gh repo view $profileRepo --json defaultBranchRef --jq .defaultBranchRef.name
    if ($LASTEXITCODE -ne 0 -or $defaultBranch -cne $branch) { throw 'Default branch needs review.' }
    $actions = gh api "repos/$profileRepo/actions/permissions" --jq .enabled
    if ($LASTEXITCODE -ne 0) { throw 'Could not read Actions settings.' }
    if ($actions -eq 'false') {
        gh api --method PUT "repos/$profileRepo/actions/permissions" -F enabled=true
        if ($LASTEXITCODE -ne 0) { throw 'Could not enable Actions.' }
    }
    foreach ($workflow in 'update-profile.yml', 'snake.yml') {
        $state = gh api "repos/$profileRepo/actions/workflows/$workflow" --jq .state
        if ($LASTEXITCODE -ne 0) { throw "Could not read $workflow. Check workflow indexing and retry." }
        if ($state -ne 'active') {
            gh workflow enable $workflow --repo $profileRepo
            if ($LASTEXITCODE -ne 0) { throw "Could not enable $workflow." }
        }
    }
    gh workflow list --repo $profileRepo --all

Keep existing branch rules and workflow policy. Any rules that prevent generated-file commits require separate review.

## 5. Dispatch and watch both workflows sequentially

    function Invoke-ProfileWorkflow {
        param([string]$Workflow)
        $before = @(gh run list --repo $profileRepo --workflow $Workflow --branch $branch --event workflow_dispatch --limit 30 --json databaseId --jq '.[].databaseId')
        if ($LASTEXITCODE -ne 0) { throw "Could not list runs for $Workflow." }
        gh workflow run $Workflow --repo $profileRepo --ref $branch
        if ($LASTEXITCODE -ne 0) { throw "Dispatch failed for $Workflow." }
        $newRuns = @()
        for ($check = 0; $check -lt 20 -and $newRuns.Count -eq 0; $check++) {
            Start-Sleep -Seconds 3
            $recent = @(gh run list --repo $profileRepo --workflow $Workflow --branch $branch --event workflow_dispatch --limit 30 --json databaseId --jq '.[].databaseId')
            if ($LASTEXITCODE -ne 0) { throw "Could not verify dispatch for $Workflow." }
            $newRuns = @($recent | Where-Object { $_ -notin $before })
        }
        if ($newRuns.Count -ne 1) { throw "Could not identify a unique new run for $Workflow. Review the Actions page." }
        gh run watch $newRuns[0] --repo $profileRepo --exit-status
        if ($LASTEXITCODE -ne 0) { throw "$Workflow failed. Review the run logs." }
        gh run view $newRuns[0] --repo $profileRepo --json name,status,conclusion,url
    }
    Invoke-ProfileWorkflow 'update-profile.yml'
    Invoke-ProfileWorkflow 'snake.yml'

## 6. Verify published content and the six-hour configuration

    git fetch $profileUrl $branch
    if ($LASTEXITCODE -ne 0) { throw 'Unable to fetch deployed content.' }
    $published = (git show 'FETCH_HEAD:README.md') -join [Environment]::NewLine
    if ($LASTEXITCODE -ne 0) { throw 'Published README missing.' }
    $schedule = git show 'FETCH_HEAD:.github/workflows/update-profile.yml'
    if ($LASTEXITCODE -ne 0 -or -not ($schedule -match '17 \*/6 \* \* \*')) { throw 'Six-hour schedule missing.' }
    $workflowState = gh api "repos/$profileRepo/actions/workflows/update-profile.yml" --jq .state
    if ($LASTEXITCODE -ne 0 -or $workflowState -ne 'active') { throw 'Scheduled workflow is not active.' }
    $evidenceJson = (git show 'FETCH_HEAD:generated/project-evidence.json') -join [Environment]::NewLine
    if ($LASTEXITCODE -ne 0) { throw 'Project evidence missing.' }
    $active = @(($evidenceJson | ConvertFrom-Json).repositories | Where-Object { $_.tree })
    $directory = [regex]::Match($published, '(?s)<!-- BEGIN: directory -->(.*?)<!-- END: directory -->').Groups[1].Value
    foreach ($project in $active) {
        if ([regex]::Matches($directory, [regex]::Escape($project.url + ')')).Count -ne 1) { throw "Missing or duplicate project: $($project.name)" }
    }
    if ($published -notlike "*$($active.Count) projects in the active directory*" -or $published -notmatch 'Share of GitHub-reported language bytes') { throw 'Project statistics need review.' }
    foreach ($file in 'assets/contribution-snake-dark.svg', 'assets/contribution-snake-light.svg', 'generated/contributions.json') {
        git cat-file -e "FETCH_HEAD:$file"
        if ($LASTEXITCODE -ne 0) { throw "Published file missing: $file" }
    }
    $linkedin = 'https://www.linkedin.com/in/anushri-j-549a64323/'
    if ([regex]::Matches($published, [regex]::Escape($linkedin)).Count -ne 2) { throw 'LinkedIn destinations need review.' }
    git rev-parse FETCH_HEAD
    Start-Process 'https://github.com/anushrij16'

Click the LinkedIn badge from the live profile and verify the supplied destination. Check the animation in both themes and compare the directory with the current public inventory. Record the deployed commit and both successful workflow run URLs in IMPLEMENTATION_STATUS.md. The active workflow and cron confirm the schedule configuration. GitHub can delay scheduled runs.

## Maintenance

Update config/skills.json for confirmed skills and config/projects.json for featured projects. Future public projects with meaningful files and supported technology evidence appear after the next successful refresh. Use **Run workflow** for an immediate refresh. For a local-only update, run python scripts/update_profile.py and python scripts/update_contributions.py from the profile root.

A failed run leaves the last successfully published files available. Review the run logs and retry after fixing the problem. If a push conflicts with a newer default-branch commit, rerun against the updated branch.

On the public profile, select **Customize your pins** and choose DevPilot-AI, MausamIQ, AI-Gesture-mouse, EXPENSE-TRACKER, Mausam-Website, and Autopilot-ai. If Mausam-Website duplicates the MausamIQ work, leave that spot open until a distinct project is verified.
