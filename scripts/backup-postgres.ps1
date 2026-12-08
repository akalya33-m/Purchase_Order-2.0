$ErrorActionPreference = 'Stop'

$pgDump = Get-Command pg_dump -ErrorAction SilentlyContinue
if (-not $pgDump) {
    throw "pg_dump was not found. Install PostgreSQL command-line tools and reopen PowerShell."
}
$pgRestore = Get-Command pg_restore -ErrorAction SilentlyContinue
if (-not $pgRestore) {
    throw "pg_restore was not found. Install PostgreSQL command-line tools and reopen PowerShell."
}j

$backupDirectory = Join-Path $env:USERPROFILE 'PurchaseOrderBackups'
New-Item -ItemType Directory -Path $backupDirectory -Force | Out-Null
$backupPath = Join-Path $backupDirectory ("purchase_order_{0}.backup" -f (Get-Date -Format 'yyyyMMdd_HHmmss'))

$secureUrl = Read-Host "Render External Database URL" -AsSecureString
$urlPointer = [Runtime.InteropServices.Marshal]::SecureStringToGlobalAllocUnicode($secureUrl)

try {
    $connectionString = [Runtime.InteropServices.Marshal]::PtrToStringUni($urlPointer)
    $databaseUri = [Uri]$connectionString
    if ($databaseUri.Scheme -notin @('postgres', 'postgresql')) {
        throw "The URL must use the postgres or postgresql scheme."
    }

    $userInfo = [Uri]::UnescapeDataString($databaseUri.UserInfo)
    $separator = $userInfo.IndexOf(':')
    if ($separator -lt 1) {
        throw "The database URL must contain a username and password."
    }

    $env:PGHOST = $databaseUri.Host
    $env:PGPORT = if ($databaseUri.IsDefaultPort) { '5432' } else { [string]$databaseUri.Port }
    $env:PGDATABASE = [Uri]::UnescapeDataString($databaseUri.AbsolutePath.TrimStart('/'))
    $env:PGUSER = $userInfo.Substring(0, $separator)
    $env:PGPASSWORD = $userInfo.Substring($separator + 1)
    $env:PGSSLMODE = 'require'

    & $pgDump.Source --format=custom --no-owner --no-acl --file $backupPath
    if ($LASTEXITCODE -ne 0) {
        throw "pg_dump failed with exit code $LASTEXITCODE."
    }
    if (-not (Test-Path -LiteralPath $backupPath) -or (Get-Item -LiteralPath $backupPath).Length -eq 0) {
        throw "pg_dump did not create a non-empty backup file."
    }
    & $pgRestore.Source --list $backupPath *> $null
    if ($LASTEXITCODE -ne 0) {
        throw "The generated backup archive did not pass pg_restore validation."
    }

    Write-Host "Backup created: $backupPath"
    Write-Host "Keep this file private and copy it to a second safe location."
}
catch {
    if (Test-Path -LiteralPath $backupPath) {
        Remove-Item -LiteralPath $backupPath -Force
    }
    throw
}
finally {
    [Runtime.InteropServices.Marshal]::ZeroFreeGlobalAllocUnicode($urlPointer)
    Remove-Item Env:PGPASSWORD -ErrorAction SilentlyContinue
    Remove-Item Env:PGHOST -ErrorAction SilentlyContinue
    Remove-Item Env:PGPORT -ErrorAction SilentlyContinue
    Remove-Item Env:PGDATABASE -ErrorAction SilentlyContinue
    Remove-Item Env:PGUSER -ErrorAction SilentlyContinue
    Remove-Item Env:PGSSLMODE -ErrorAction SilentlyContinue
    Remove-Variable connectionString, databaseUri, userInfo, separator, secureUrl -ErrorAction SilentlyContinue
}
