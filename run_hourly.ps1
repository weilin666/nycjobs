$ErrorActionPreference = 'Stop'

Set-Location $PSScriptRoot

$envPath = Join-Path $PSScriptRoot '.env'
if (Test-Path $envPath) {
    Get-Content $envPath | ForEach-Object {
        $line = $_.Trim()
        if ($line -and -not $line.StartsWith('#')) {
            $pair = $line -split '=', 2
            if ($pair.Count -eq 2) {
                [Environment]::SetEnvironmentVariable($pair[0].Trim(), $pair[1].Trim(), 'Process')
            }
        }
    }
}

if (Get-Command py -ErrorAction SilentlyContinue) {
    py -3 job_watcher.py
} elseif (Get-Command python -ErrorAction SilentlyContinue) {
    python job_watcher.py
} else {
    throw 'Python was not found. Install Python 3 and ensure py.exe or python.exe is on PATH.'
}
