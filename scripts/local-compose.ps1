# Windows Docker Desktop can create a missing bind source even with
# create_host_path: false. Check the resolved paths on Windows first.
$ErrorActionPreference = 'Stop'
Push-Location (Split-Path $PSScriptRoot -Parent)
try {
    $config = docker compose -f compose.yaml config --format json
    if ($LASTEXITCODE) { throw 'Invalid Compose configuration' }
    $services = ($config | ConvertFrom-Json).services
    $settings = $services.backend.environment
    if ($settings.APP_ENV -ne 'development' -or
        $settings.PUBLIC_HOST -ne 'http://localhost' -or
        $settings.PUBLIC_BASE_URL -ne 'http://localhost' -or
        $settings.DATABASE_PATH -ne '/data/orders.db') {
        throw 'Expected local HTTP development settings and /data/orders.db'
    }

    $repo = (Get-Location).Path + '\'
    $paths = @()
    foreach ($mount in ($services.backend.volumes + $services.frontend.volumes)) {
        $source = $mount.source
        if ($source -notmatch '^[A-Za-z]:[\\/]' -or
            !(Test-Path -LiteralPath $source -PathType Container)) {
            throw "Missing local directory: $source"
        }
        $path = (Get-Item -LiteralPath $source).FullName.TrimEnd('\') + '\'
        if ($path.StartsWith($repo, [StringComparison]::OrdinalIgnoreCase) -or
            $repo.StartsWith($path, [StringComparison]::OrdinalIgnoreCase) -or
            $paths -contains $path) {
            throw "Use separate directories outside the repository: $source"
        }
        $paths += $path
    }
    docker compose -f compose.yaml @args
    if ($LASTEXITCODE) { throw "Compose exited with code $LASTEXITCODE" }
} finally {
    Pop-Location
}
