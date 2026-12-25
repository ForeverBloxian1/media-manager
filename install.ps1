$ErrorActionPreference = "Stop"

function Find-Uv {
    $command = Get-Command uv -ErrorAction SilentlyContinue
    if ($command) { return $command.Source }
    foreach ($folder in ".local\bin", ".cargo\bin") {
        $candidate = Join-Path $HOME "$folder\uv.exe"
        if (Test-Path $candidate) { return $candidate }
    }
}

function Find-Source {
    if ($PSScriptRoot) {
        $project = Join-Path $PSScriptRoot "pyproject.toml"
        if ((Test-Path $project) -and (Select-String -Path $project -Pattern '^name = "media-manager"' -Quiet)) {
            return $PSScriptRoot
        }
    }
    return "media-manager @ https://github.com/ForeverBloxian1/media-manager/archive/refs/heads/main.tar.gz"
}

function Install-MediaManager {
    $uv = Find-Uv
    if (-not $uv) {
        Write-Host "Installing uv"
        powershell -NoProfile -ExecutionPolicy Bypass -Command "irm https://astral.sh/uv/install.ps1 | iex"
        $uv = Find-Uv
        if (-not $uv) { throw "Couldn't install uv." }
    }

    Write-Host "Installing media-manager"
    & $uv tool install --quiet --reinstall --managed-python --python 3.13 (Find-Source)
    if ($LASTEXITCODE -ne 0) { throw "Couldn't install media-manager." }

    $bin = (& $uv tool dir --bin | Out-String).Trim()
    $program = Join-Path $bin "media-manager.exe"
    & $program doctor --fix
    if ($LASTEXITCODE -ne 0) { Write-Host "Installed, but something above still needs attention." }

    $found = Get-Command media-manager -ErrorAction SilentlyContinue
    if (-not $found) {
        & $uv tool update-shell
        Write-Host "Open a new terminal, then run: media-manager --help"
    }
    elseif ($found.Source -ne $program) {
        Write-Host "Another program called media-manager is at $($found.Source)."
        Write-Host "Run this one with: $program"
    }
    else {
        Write-Host "Ready. Run: media-manager --help"
    }
}

Install-MediaManager
