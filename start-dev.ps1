param(
    [ValidateRange(1, 65535)]
    [int]$BackendPort = 8000
)

$ErrorActionPreference = 'Stop'
$root = $PSScriptRoot
$python = Join-Path $root 'server/.venv/Scripts/python.exe'
$vite = Join-Path $root 'web/node_modules/vite/bin/vite.js'
$node = (Get-Command node.exe -ErrorAction Stop).Source
$healthUrl = "http://127.0.0.1:$BackendPort/health"
$previousWsUrl = $env:VITE_WS_URL
$backend = $null
$backendLog = $null

function Test-SeaBackend {
    try {
        $health = Invoke-RestMethod -Uri $healthUrl -TimeoutSec 1
        return $health.status -eq 'ok' -and $health.source -eq 'sea-simulator'
    } catch {
        return $false
    }
}

Push-Location -LiteralPath $root
try {
    if (-not (Test-Path -LiteralPath $vite)) {
        throw 'Frontend dependencies are missing. Run: npm.cmd --prefix web ci'
    }

    if (-not (Test-SeaBackend)) {
        if (-not (Test-Path -LiteralPath $python)) {
            throw 'Python environment is missing. Run: py -m venv server/.venv, then install server/requirements.txt with its Python.'
        }
        $backendLog = [IO.Path]::GetTempFileName()
        $backend = Start-Process -FilePath $python -WorkingDirectory $root -WindowStyle Hidden -PassThru `
            -ArgumentList @('-m', 'uvicorn', 'server.main:app', '--host', '127.0.0.1', '--port', $BackendPort) `
            -RedirectStandardError $backendLog

        $ready = $false
        $deadline = [DateTime]::UtcNow.AddSeconds(20)
        do {
            $ready = Test-SeaBackend
            if ($ready -or $backend.HasExited) { break }
            Start-Sleep -Milliseconds 250
        } while ([DateTime]::UtcNow -lt $deadline)

        if (-not $ready) {
            Get-Content -LiteralPath $backendLog -ErrorAction SilentlyContinue
            throw "Backend did not start at $healthUrl. Check the output above."
        }
    }

    Write-Host "Backend ready: $healthUrl"
    Write-Host 'Open the Local URL shown by Vite. Press Ctrl+C to stop.'
    $env:VITE_WS_URL = "ws://127.0.0.1:$BackendPort/ws"
    Set-Location -LiteralPath (Join-Path $root 'web')
    & $node $vite --configLoader runner
    if ($LASTEXITCODE -ne 0) { throw "Vite exited with code $LASTEXITCODE." }
} finally {
    $env:VITE_WS_URL = $previousWsUrl
    if ($null -ne $backend -and -not $backend.HasExited) {
        & taskkill.exe /PID $backend.Id /T /F | Out-Null
    }
    if ($null -ne $backendLog) { Remove-Item -LiteralPath $backendLog -ErrorAction SilentlyContinue }
    Pop-Location
}
