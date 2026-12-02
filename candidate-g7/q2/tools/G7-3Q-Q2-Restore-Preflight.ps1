# G7-3Q-Q2: G5 restoration mapping and isolated rehearsal.
# No production files, registry values, process state, or installers are modified.
[CmdletBinding()]
param(
    [ValidateSet('Inspect','Simulate')]
    [string]$Mode = 'Inspect'
)
Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'

$local = $env:LOCALAPPDATA
$homeDir = $env:USERPROFILE
$work = Join-Path $local 'CodexAlertDev\G7-Integration\G7-Candidate-01'
$backup = Join-Path $work 'g5-precutover-backup'
$bridgeBackup = Join-Path $work 'g5-bridge-precutover-backup'
$manifestFile = Join-Path $backup 'backup-manifest.json'
$bridgeFile = Join-Path $work 'g5-bridge-backup-record.json'
$snapshotFile = Join-Path $backup 'registry-snapshot.json'
$installer = Join-Path $local 'CodexAlertDev\G7-Integration\G7-v1.2.2-Candidate-01\G7-3P-Release-Candidate-R01\Finish-Alert-Unified-v1.2.2-NOT-FOR-INSTALL.exe'
$expectedInstallerHash = '372241A45F027654532A45C56A63962618A7DA02A5DECFA5A02CD66C49F215F5'
$expectedG5Hash = '9F2FA9EB44CB5E528148D56388B4FFCCE3C151901AC00830EB06F3C9BD4F0413'
$g5Root = Join-Path $local 'Finish Alert Unified'
$chromeRoot = Join-Path $local 'FinishAlertDesktop\chrome-extension'
$stateRoot = Join-Path $local 'FinishAlertUnified'
$baselineRoot = Join-Path $stateRoot 'G5-Stable\RC3-20261125-183327'
$codexRoot = Join-Path $homeDir '.codex'
$bridgeRoot = Join-Path $stateRoot 'bridge\v1.2.1'

function Reject([string]$what) { throw $what }
function HashFile([string]$path) {
    if (-not (Test-Path -LiteralPath $path -PathType Leaf)) { Reject "FILE_MISSING: $path" }
    (Get-FileHash -LiteralPath $path -Algorithm SHA256).Hash
}
function RequireHash([string]$path,[string]$expected) {
    if ($expected -notmatch '^[a-fA-F0-9]{64}$') { Reject 'INVALID_EXPECTED_HASH' }
    if ((HashFile $path) -ine $expected) { Reject "HASH_MISMATCH: $path" }
}
function Canonical([string]$path) { [IO.Path]::GetFullPath($path) }
function Same([string]$a,[string]$b) {
    [string]::Equals((Canonical $a),(Canonical $b),[StringComparison]::OrdinalIgnoreCase)
}
function Within([string]$item,[string]$dir) {
    (Canonical $item).StartsWith(((Canonical $dir).TrimEnd('\','/')+'\'),[StringComparison]::OrdinalIgnoreCase)
}
function NoReparseInPath([string]$path) {
    $current = Canonical $path
    while ($current) {
        if (Test-Path -LiteralPath $current) {
            if (((Get-Item -LiteralPath $current -Force).Attributes -band [IO.FileAttributes]::ReparsePoint) -ne 0) {
                Reject "REPARSE_POINT_REJECTED: $current"
            }
        }
        $parent = Split-Path -Parent $current
        if (-not $parent -or $parent -eq $current) { break }
        $current = $parent
    }
}
function IsValidRelative([string]$relative) {
    -not [string]::IsNullOrWhiteSpace($relative) -and
    -not [IO.Path]::IsPathRooted($relative) -and
    -not $relative.Contains(':') -and
    -not ($relative -match '(^|[\\/])\.\.?([\\/]|$)') -and
    -not ($relative -match '[\x00-\x1f]')
}
function RegistryValue([string]$key,[string]$name) {
    if (-not (Test-Path -LiteralPath $key)) { return $null }
    (Get-Item -LiteralPath $key).GetValue($name,$null)
}

Write-Host "=== G7-3Q-Q2 RESTORE PREFLIGHT: $Mode ==="
foreach ($path in @($manifestFile,$bridgeFile,$snapshotFile)) { NoReparseInPath $path }
$m = Get-Content -LiteralPath $manifestFile -Raw | ConvertFrom-Json
$b = Get-Content -LiteralPath $bridgeFile -Raw | ConvertFrom-Json
$r = Get-Content -LiteralPath $snapshotFile -Raw | ConvertFrom-Json
if ($m.gate -cne 'G7-3C-4' -or $m.sourceVersion -cne '1.2.1' -or @($m.files).Count -ne 38) { Reject 'MAIN_BACKUP_CONTRACT_FAIL' }
if ($b.gate -cne 'G7-3C-7' -or @($b.files).Count -ne 3) { Reject 'BRIDGE_BACKUP_CONTRACT_FAIL' }
if ($r.uninstall.displayVersion -cne '1.2.1') { Reject 'REGISTRY_SNAPSHOT_CONTRACT_FAIL' }
RequireHash $installer $expectedInstallerHash
RequireHash (Join-Path $g5Root 'finish-alert-desktop.exe') $expectedG5Hash
Write-Host 'G5_AND_G7_PACKAGE_HASH_PASS'

$categories = [ordered]@{'installation'=0;'chrome-extension'=0;'codex'=0;'state'=0;'baseline'=0}
$mapping = [System.Collections.Generic.List[object]]::new()
$seenRel = [System.Collections.Generic.HashSet[string]]::new([StringComparer]::OrdinalIgnoreCase)
$seenDest = [System.Collections.Generic.HashSet[string]]::new([StringComparer]::OrdinalIgnoreCase)
foreach ($entry in @($m.files)) {
    $relative = [string]$entry.relative
    if (-not (IsValidRelative $relative) -or -not $seenRel.Add($relative)) { Reject "INVALID_BACKUP_RELATIVE: $relative" }
    $parts = @($relative -split '[\\/]')
    $category = $parts[0]
    if (-not $categories.Contains($category) -or $parts.Count -lt 2) { Reject "INVALID_BACKUP_CATEGORY: $relative" }
    $subpath = ($parts[1..($parts.Count-1)] -join '\')
    $root = switch ($category) {
        'installation' { $g5Root }
        'chrome-extension' { $chromeRoot }
        'codex' { $codexRoot }
        'state' { $stateRoot }
        'baseline' { $baselineRoot }
    }
    if ($category -eq 'codex' -and $subpath -cne 'hooks.json') { Reject 'UNEXPECTED_CODEX_TARGET' }
    if ($category -eq 'state' -and $subpath -cnotin @('release-state.json','install-location.txt')) { Reject 'UNEXPECTED_STATE_TARGET' }
    if ($category -eq 'baseline' -and $subpath -cne 'G5-integrated-baseline.json') { Reject 'UNEXPECTED_BASELINE_TARGET' }
    $source = Join-Path $backup $relative
    $destination = Join-Path $root $subpath
    if (-not (Within $source $backup) -or -not (Within $destination $root)) { Reject 'PATH_ESCAPE' }
    if (-not (Same $destination ([string]$entry.source))) { Reject "DESTINATION_SOURCE_FIELD_MISMATCH: $relative" }
    if (-not $seenDest.Add((Canonical $destination))) { Reject 'DUPLICATE_DESTINATION' }
    NoReparseInPath $source
    NoReparseInPath $destination
    RequireHash $source ([string]$entry.sha256)
    $mapping.Add([pscustomobject]@{Category=$category;Relative=$relative;Backup=$source;Destination=$destination;Sha256=[string]$entry.sha256})
    $categories[$category]++
}
if ($categories['installation'] -ne 13 -or $categories['chrome-extension'] -ne 21 -or $categories['codex'] -ne 1 -or $categories['state'] -ne 2 -or $categories['baseline'] -ne 1) { Reject 'MAIN_BACKUP_CATEGORY_COUNTS_FAIL' }
Write-Host 'G5_MAIN_BACKUP_38_MAPPING_AND_HASH_PASS'

$bridgeAllowed = @('finish-alert-bridge.exe','com.corsenne.finish_alert.json','bridge-config.json')
$bridgeSeen = [System.Collections.Generic.HashSet[string]]::new([StringComparer]::OrdinalIgnoreCase)
foreach ($entry in @($b.files)) {
    $name = [string]$entry.name
    if ($name -cnotin $bridgeAllowed -or -not $bridgeSeen.Add($name)) { Reject "UNEXPECTED_BRIDGE_NAME: $name" }
    $source = Join-Path $bridgeBackup $name
    $destination = Join-Path $bridgeRoot $name
    NoReparseInPath $source
    NoReparseInPath $destination
    RequireHash $source ([string]$entry.sha256)
    $mapping.Add([pscustomobject]@{Category='bridge';Relative=('external-bridge\'+$name);Backup=$source;Destination=$destination;Sha256=[string]$entry.sha256})
}
if ($bridgeSeen.Count -ne 3 -or $mapping.Count -ne 41) { Reject 'TOTAL_BACKUP_COUNT_FAIL' }
Write-Host 'G5_BRIDGE_BACKUP_3_MAPPING_AND_HASH_PASS'

$nativeKey = 'HKCU:\Software\Google\Chrome\NativeMessagingHosts\com.corsenne.finish_alert'
$runKey = 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Run'
$uninstallRaw = ([string]$r.uninstallKey).Trim().Replace('/','\')
$uninstallKey = $uninstallRaw

if ($uninstallKey.StartsWith('HKEY_CURRENT_USER\',[StringComparison]::OrdinalIgnoreCase)) {
    $uninstallKey = 'HKCU:\' + $uninstallKey.Substring('HKEY_CURRENT_USER\'.Length)
}
elseif ($uninstallKey.StartsWith('HKCU\',[StringComparison]::OrdinalIgnoreCase)) {
    $uninstallKey = 'HKCU:\' + $uninstallKey.Substring('HKCU\'.Length)
}

$expectedUninstallKey = 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Uninstall\Finish Alert Unified'

if (-not [string]::Equals(
    $uninstallKey,
    $expectedUninstallKey,
    [StringComparison]::OrdinalIgnoreCase
)) {
    Write-Host "SNAPSHOT_UNINSTALL_KEY=$uninstallRaw"
    Reject 'UNEXPECTED_UNINSTALL_KEY'
}

Write-Host 'REGISTRY_UNINSTALL_KEY_NORMALIZED_PASS'
if (-not (Same ([string]$r.nativeManifest) (Join-Path $bridgeRoot 'com.corsenne.finish_alert.json'))) { Reject 'NATIVE_MANIFEST_PATH_MISMATCH' }
$regChecks = [ordered]@{
    NativeManifest = [string]::Equals([string](RegistryValue $nativeKey ''),[string]$r.nativeManifest,[StringComparison]::OrdinalIgnoreCase)
    Autorun = ([string](RegistryValue $runKey 'FinishAlertUnified') -ceq [string]$r.autorun)
    DisplayName = ([string](RegistryValue $uninstallKey 'DisplayName') -ceq [string]$r.uninstall.displayName)
    DisplayVersion = ([string](RegistryValue $uninstallKey 'DisplayVersion') -ceq [string]$r.uninstall.displayVersion)
    InstallLocation = ([string](RegistryValue $uninstallKey 'InstallLocation') -ceq [string]$r.uninstall.installLocation)
    UninstallString = ([string](RegistryValue $uninstallKey 'UninstallString') -ceq [string]$r.uninstall.uninstallString)
}
$regChecks.GetEnumerator() | ForEach-Object { Write-Host ("REGISTRY_{0}={1}" -f $_.Key,$_.Value) }
if (@($regChecks.Values | Where-Object { -not $_ }).Count -gt 0) {
    Reject 'REGISTRY_BASELINE_MISMATCH_HOLD'
}
Write-Host 'G5_SNAPSHOT_REGISTRY_6_VALUES_PASS'

# File paths are authoritative only after comparison against G5 known roots.
# A rehearsal copies all 41 backed-up files into a new isolated directory,
# preserving the destination mapping only in memory. It never writes to actual destinations.
if ($Mode -eq 'Simulate') {
    $testRoot = Join-Path $work 'G7-3Q-Q2-restore-rehearsal'
    if (Test-Path -LiteralPath $testRoot) { Reject 'REHEARSAL_ALREADY_EXISTS_NO_OVERWRITE' }
    NoReparseInPath $work
    New-Item -ItemType Directory -Path $testRoot -ErrorAction Stop | Out-Null
    foreach ($entry in $mapping) {
        $dest = Join-Path $testRoot $entry.Relative
        if (-not (Within $dest $testRoot)) { Reject 'REHEARSAL_PATH_ESCAPE' }
        New-Item -ItemType Directory -Force -Path (Split-Path -Parent $dest) | Out-Null
        Copy-Item -LiteralPath $entry.Backup -Destination $dest -ErrorAction Stop
        RequireHash $dest $entry.Sha256
    }
    $restored = @(Get-ChildItem -LiteralPath $testRoot -File -Recurse)
    if ($restored.Count -ne 41) { Reject 'REHEARSAL_RESULT_COUNT_FAIL' }
    Write-Host 'G7_Q2_ISOLATED_RESTORE_41_PASS'
    Write-Host "REHEARSAL_DIRECTORY=$testRoot"
}
Write-Host 'G7_Q2_DESTINATION_MAPPING_41_PASS'
Write-Host 'G7_Q2_REGISTRY_PLAN_CHECK_PASS'
Write-Host 'NO_PRODUCTION_FILES_MODIFIED'
Write-Host 'NO_REGISTRY_MODIFIED'
Write-Host 'NO_PROCESSES_MODIFIED'
Write-Host 'NO_INSTALLER_EXECUTED'
Write-Host 'PRODUCTION_UPDATE_HOLD'
