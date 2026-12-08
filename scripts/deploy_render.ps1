$ErrorActionPreference = 'Stop'

$branchName = (git branch --show-current).Trim()
if (-not $branchName) { throw 'Could not determine the current Git branch.' }
Write-Host "This pushes '$branchName' to origin and may trigger a Render deployment."
$confirmation = Read-Host 'Continue? (y/N)'
if ($confirmation -notmatch '^(y|yes)$') {
    Write-Host 'Push cancelled.'
    exit 0
}

Write-Host "Pushing branch '$branchName'."
git push origin $branchName
if ($LASTEXITCODE -ne 0) { throw 'git push failed.' }
Write-Host 'Push completed. Follow the deployment in the Render Dashboard.'
