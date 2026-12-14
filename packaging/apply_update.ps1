param(
    [Parameter(Mandatory=$true)][string]$InstallDir,
    [string]$DeltaZip,
    [string]$FromVersion,
    [string]$ToVersion,
    [int]$TargetProcessId = 0,
    [ValidateRange(1, 90)][int]$ExitWaitSeconds = 90,
    [string]$DownloadedZip = '',
    [string]$DownloadedDigest = '',
    [switch]$NoRestart,
    [switch]$Recover,
    [switch]$AcceptCurrent
)
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.IO.Compression.FileSystem
$installRoot = [IO.Path]::GetFullPath($InstallDir).TrimEnd('\')
$updateLog = Join-Path $installRoot 'crash.log'
function Write-UpdateLog([string]$message) {
    $line = '[{0}] INFO updater: {1}' -f (Get-Date -Format 'yyyy-MM-dd HH:mm:ss'), $message
    try { [IO.File]::AppendAllText($updateLog, $line + [Environment]::NewLine, [Text.Encoding]::UTF8) }
    catch { Write-Warning $line }
}
Write-UpdateLog "start from=$FromVersion to=$ToVersion process=$TargetProcessId"
$tempParent = [IO.Path]::GetFullPath([IO.Path]::GetTempPath()).TrimEnd('\')
$tempRoot = Join-Path $tempParent ('wt-update-' + [guid]::NewGuid().ToString('N'))
if (-not ([IO.Path]::GetFullPath($tempRoot).StartsWith($tempParent + '\', [StringComparison]::OrdinalIgnoreCase))) {
    throw 'Invalid temporary directory'
}
New-Item -ItemType Directory -Path $tempRoot | Out-Null
$recoveryRoot = Join-Path $installRoot '.wt-update'
$lockPath = Join-Path $installRoot '.wt-update.lock'
$updateLock = $null

function Assert-InstallationIdle {
    $running = @(Get-Process | Where-Object {
        try { $_.Path -and [IO.Path]::GetDirectoryName([IO.Path]::GetFullPath($_.Path)) -ieq $installRoot } catch { $false }
    })
    if ($running.Count) {
        throw 'Close all clients in this installation before updating'
    }
}

function Save-State([string]$value) {
    $state = @{schema=1; from_version=$FromVersion; to_version=$ToVersion; phase=$value}
    $pendingState = Join-Path $recoveryRoot 'state.pending.json'
    $state | ConvertTo-Json | Set-Content -LiteralPath $pendingState -Encoding UTF8
    $stateFile = Join-Path $recoveryRoot 'state.json'
    $stateStream = [IO.File]::Open($pendingState, 'Open', 'ReadWrite', 'None')
    try { $stateStream.Flush($true) } finally { $stateStream.Dispose() }
    if (Test-Path -LiteralPath $stateFile) { [IO.File]::Replace($pendingState, $stateFile, [NullString]::Value) }
    else { [IO.File]::Move($pendingState, $stateFile) }
}

function Safe-Target([string]$relative) {
    if ([string]::IsNullOrWhiteSpace($relative) -or $relative.StartsWith('/') -or
        $relative.Contains('\') -or $relative.Contains(':') -or
        @($relative.Split('/')) -contains '..' -or @($relative.Split('/')) -contains '.') {
        throw "Unsafe update path: $relative"
    }
    if ($relative -in @('config.json', 'crash.log', 'crash.log.1', 'crash.log.2', 'crash.log.3', 'fatal.log', 'fatal.log.1')) { throw "Protected file: $relative" }
    if ($relative.Split('/')[0] -ieq 'stickers') { throw "Protected user sticker path: $relative" }
    if ($relative.Split('/')[0] -in @('.wt-update', '.wt-update.lock')) { throw 'Protected recovery path' }
    $target = [IO.Path]::GetFullPath((Join-Path $installRoot ($relative -replace '/', '\')))
    if (-not $target.StartsWith($installRoot + '\', [StringComparison]::OrdinalIgnoreCase)) {
        throw "Update path escaped the installation: $relative"
    }
    $ancestor = $target
    while ($ancestor -and $ancestor -ne $installRoot) {
        if (Test-Path -LiteralPath $ancestor) {
            if ((Get-Item -LiteralPath $ancestor -Force).Attributes -band [IO.FileAttributes]::ReparsePoint) {
                throw 'Linked update paths are not supported'
            }
        }
        $ancestor = Split-Path $ancestor
    }
    return $target
}

function Check-Hash([string]$path, [string]$expected) {
    if (-not (Test-Path -LiteralPath $path -PathType Leaf)) { throw "Missing file: $path" }
    $stream = [IO.File]::OpenRead($path)
    $sha = [Security.Cryptography.SHA256]::Create()
    try {
        $actual = [BitConverter]::ToString($sha.ComputeHash($stream)).Replace('-', '').ToLowerInvariant()
    } finally {
        $sha.Dispose()
        $stream.Dispose()
    }
    if ($actual -ne $expected.ToLowerInvariant()) { throw "SHA256 mismatch: $path" }
}

function Remove-VerifiedDownload {
    try {
        $path = [IO.Path]::GetFullPath($DownloadedZip)
        $name = [IO.Path]::GetFileName($path)
        if ($name -notin @("${ToVersion}.zip", "${FromVersion}-to-${ToVersion}.delta.zip") -or
            [IO.Path]::GetFileName([IO.Path]::GetDirectoryName($path)) -ine 'WatchingTogether' -or
            $DownloadedDigest -notmatch '^sha256:[a-fA-F0-9]{64}$') {
            Write-UpdateLog 'download retained: not a managed update archive'
            return
        }
        $item = Get-Item -LiteralPath $path
        if ($item.PSIsContainer -or ($item.Attributes -band [IO.FileAttributes]::ReparsePoint)) {
            Write-UpdateLog 'download retained: not a regular file'
            return
        }
        Check-Hash $path $DownloadedDigest.Substring(7)
        Remove-Item -LiteralPath $path
        Write-UpdateLog "download removed after confirmed startup: $name"
    } catch {
        Write-UpdateLog "download cleanup skipped: $($_.Exception.GetType().Name)"
    }
}

function Wait-ClientExit([int]$processId, [int]$seconds) {
    if ($processId -eq $PID) { throw 'Cannot wait for the updater itself' }
    $client = $null
    try {
        $client = [Diagnostics.Process]::GetProcessById($processId)
    } catch [ArgumentException] {
        Write-UpdateLog "client already exited process=$processId"
        return
    }
    $watch = [Diagnostics.Stopwatch]::StartNew()
    try {
        Write-UpdateLog "waiting for client process=$processId timeout_seconds=$seconds"
        # Wait on this process object's exit state. A fresh PID lookup after
        # Wait-Process is neither an exit check nor safe against PID reuse.
        # Access/handle errors must reach the log instead of being silenced.
        if (-not $client.WaitForExit($seconds * 1000)) {
            throw "Client exit timed out after $seconds seconds; no application files changed"
        }
        Write-UpdateLog "client exit confirmed process=$processId elapsed_ms=$($watch.ElapsedMilliseconds)"
    } finally {
        $client.Dispose()
    }
}

function Remove-OwnedTemporary([string]$path, [string]$fileName, [string]$prefix) {
    try {
        if (-not $path) { return }
        $full = [IO.Path]::GetFullPath($path)
        $folder = [IO.Path]::GetDirectoryName($full)
        if ([IO.Path]::GetFileName($full) -ne $fileName -or
            [IO.Path]::GetDirectoryName($folder).TrimEnd('\') -ine $tempParent -or
            -not [IO.Path]::GetFileName($folder).StartsWith($prefix)) { return }
        if ((Get-Item -LiteralPath $folder).Attributes -band [IO.FileAttributes]::ReparsePoint) { return }
        if (Test-Path -LiteralPath $full -PathType Leaf) { Remove-Item -LiteralPath $full -Force }
        if (-not @(Get-ChildItem -LiteralPath $folder -Force).Count) { Remove-Item -LiteralPath $folder }
    } catch { Write-UpdateLog 'temporary cleanup deferred' }
}

function Restore-PreviousVersion {
    $script:keepRecovery = $true
    # Validate every original before restoring even one file.
    foreach ($item in $affected) {
        $null = Safe-Target ([string]$item.path)
        if ($item.old_sha256) {
            $saved = Join-Path $backup (([string]$item.path) -replace '/', '\')
            Check-Hash $saved ([string]$item.old_sha256)
        }
    }
    foreach ($item in $affected) {
        $target = Safe-Target ([string]$item.path)
        $saved = Join-Path $backup (([string]$item.path) -replace '/', '\')
        if ($item.old_sha256) {
            New-Item -ItemType Directory -Force -Path (Split-Path $target) | Out-Null
            Copy-Item -LiteralPath $saved -Destination $target -Force
        } elseif (Test-Path -LiteralPath $target -PathType Leaf) {
            Remove-Item -LiteralPath $target -Force
        }
    }
    $script:committed = $false
    $script:keepRecovery = $false
    Write-UpdateLog 'previous application files restored'
}

$backup = Join-Path $recoveryRoot 'backup'
$stage = Join-Path $recoveryRoot 'stage'
$committed = $false
$keepRecovery = $false
$newClient = $null
$archive = $null
$phase = 'waiting_for_exit'
$clientExited = $TargetProcessId -le 0
$ownsRecovery = $false
try {
    $phase = 'acquiring_lock'
    $updateLock = [IO.File]::Open($lockPath, 'OpenOrCreate', 'ReadWrite', 'None')
    $phase = 'waiting_for_exit'
    if ($TargetProcessId -gt 0) {
        Wait-ClientExit $TargetProcessId $ExitWaitSeconds
        $clientExited = $true
    }
    if (Test-Path -LiteralPath $recoveryRoot) {
        if ((Get-Item -LiteralPath $recoveryRoot -Force).Attributes -band [IO.FileAttributes]::ReparsePoint) {
            throw 'Recovery directory must not be a link'
        }
        if (-not ($Recover -or $AcceptCurrent)) { throw 'Unfinished update exists; use the recovery controls first' }
        $state = Get-Content -LiteralPath (Join-Path $recoveryRoot 'state.json') -Raw | ConvertFrom-Json
        if ($state.schema -ne 1 -or $state.from_version -notmatch '^(beta|test|v)\d+\.\d+\.\d+$' -or
            $state.to_version -notmatch '^(beta|test|v)\d+\.\d+\.\d+$') { throw 'Invalid recovery state' }
        if ($AcceptCurrent -and ($ToVersion -ne $state.to_version -or $state.phase -ne 'installed')) {
            throw 'Only the installed new version can be accepted'
        }
        $FromVersion = $state.from_version
        $ToVersion = $state.to_version
        if ($Recover) {
            $running = @(Get-Process | Where-Object {
                $_.Path -and [IO.Path]::GetDirectoryName([IO.Path]::GetFullPath($_.Path)) -ieq $installRoot
            })
            if ($running.Count) { throw 'Close all clients in this installation before recovery' }
        }
        $ownsRecovery = $true
        $keepRecovery = $true
        if ($Recover -and $state.phase -ne 'preparing') {
            $manifest = Get-Content -LiteralPath (Join-Path $recoveryRoot 'manifest.json') -Raw | ConvertFrom-Json
            if ($manifest.from_version -ne $FromVersion -or $manifest.to_version -ne $ToVersion) {
                throw 'Recovery manifest version mismatch'
            }
            $affected = @($manifest.files) + @($manifest.removed)
            Restore-PreviousVersion
        }
        $keepRecovery = $false
        if ($Recover -and -not $NoRestart) {
            $oldExe = Safe-Target ('超时空会夜机' + $FromVersion + '.exe')
            if (Test-Path -LiteralPath $oldExe -PathType Leaf) {
                Start-Process -FilePath $oldExe -WorkingDirectory $installRoot
            }
        }
        return
    }
    if ($Recover -or $AcceptCurrent) { throw 'No update recovery is available' }
    if ($FromVersion -notmatch '^(beta|test|v)\d+\.\d+\.\d+$' -or
        $ToVersion -notmatch '^(beta|test|v)\d+\.\d+\.\d+$') { throw 'Invalid update versions' }
    Assert-InstallationIdle
    New-Item -ItemType Directory -Path $backup, $stage | Out-Null
    $ownsRecovery = $true
    Save-State 'preparing'
    Copy-Item -LiteralPath $PSCommandPath -Destination (Join-Path $recoveryRoot 'apply_update.ps1')
    '@echo off', 'powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0apply_update.ps1" -InstallDir "%~dp0.." -Recover', 'pause' |
        Set-Content -LiteralPath (Join-Path $recoveryRoot 'recover.cmd') -Encoding ASCII
    '@echo off', 'choice /C YN /M "Keep the current version and delete the recovery backup?"', 'if errorlevel 2 exit /b',
        ('powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0apply_update.ps1" -InstallDir "%~dp0.." -AcceptCurrent -ToVersion ' + $ToVersion + ' -NoRestart'), 'pause' |
        Set-Content -LiteralPath (Join-Path $recoveryRoot 'keep-current.cmd') -Encoding ASCII
    $phase = 'reading_manifest'
    $archive = [IO.Compression.ZipFile]::OpenRead([IO.Path]::GetFullPath($DeltaZip))
    $manifestEntry = $archive.GetEntry('manifest.json')
    if ($null -eq $manifestEntry) { throw 'Missing update manifest' }
    $reader = New-Object IO.StreamReader($manifestEntry.Open(), [Text.Encoding]::UTF8)
    try { $manifest = $reader.ReadToEnd() | ConvertFrom-Json } finally { $reader.Dispose() }
    if ($manifest.schema -ne 1 -or $manifest.from_version -ne $FromVersion -or
        $manifest.to_version -ne $ToVersion) { throw 'Update version mismatch' }
    Write-UpdateLog "manifest verified changed=$(@($manifest.files).Count) removed=$(@($manifest.removed).Count)"
    $affected = @($manifest.files) + @($manifest.removed)
    $seen = @{}
    $phase = 'validating_files'
    foreach ($item in $affected) {
        $relative = [string]$item.path
        if ($seen.ContainsKey($relative)) { throw "Duplicate update path: $relative" }
        $seen[$relative] = $true
        $target = Safe-Target $relative
        if ($null -eq $item.old_sha256 -or $item.old_sha256 -eq '') {
            if (Test-Path -LiteralPath $target) { throw "Unexpected existing file: $relative" }
        } else {
            Check-Hash $target ([string]$item.old_sha256)
            $saved = Join-Path $backup ($relative -replace '/', '\')
            New-Item -ItemType Directory -Force -Path (Split-Path $saved) | Out-Null
            Copy-Item -LiteralPath $target -Destination $saved
            Check-Hash $saved ([string]$item.old_sha256)
        }
    }
    $phase = 'staging_files'
    foreach ($item in $manifest.files) {
        $relative = [string]$item.path
        $entry = $archive.GetEntry('files/' + $relative)
        if ($null -eq $entry) { throw "Missing update file: $relative" }
        $staged = Join-Path $stage ($relative -replace '/', '\')
        New-Item -ItemType Directory -Force -Path (Split-Path $staged) | Out-Null
        $source = $entry.Open()
        $destination = [IO.File]::Create($staged)
        try { $source.CopyTo($destination) } finally { $destination.Dispose(); $source.Dispose() }
        Check-Hash $staged ([string]$item.sha256)
    }
    $manifest | ConvertTo-Json -Depth 20 | Set-Content -LiteralPath (Join-Path $recoveryRoot 'manifest.json') -Encoding UTF8
    Assert-InstallationIdle
    try {
        $keepRecovery = $true
        Save-State 'installing'
        $phase = 'committing_files'
        foreach ($item in $manifest.files) {
            $target = Safe-Target ([string]$item.path)
            $staged = Join-Path $stage (([string]$item.path) -replace '/', '\')
            New-Item -ItemType Directory -Force -Path (Split-Path $target) | Out-Null
            Copy-Item -LiteralPath $staged -Destination $target -Force
        }
        foreach ($item in $manifest.removed) {
            $target = Safe-Target ([string]$item.path)
            Remove-Item -LiteralPath $target -Force
        }
        $committed = $true
        Save-State 'installed'
        Write-UpdateLog 'files committed'
    } finally {
        if (-not $committed) {
            Restore-PreviousVersion
        }
    }
    if (-not $NoRestart) {
        $phase = 'restarting'
        $newExe = Safe-Target ('超时空会夜机' + $ToVersion + '.exe')
        if (-not (Test-Path -LiteralPath $newExe -PathType Leaf)) { throw 'Updated EXE missing' }
        if ($null -ne $archive) {
            $archive.Dispose()
            $archive = $null
        }
        $receipt = Join-Path $tempRoot 'client-ready.txt'
        $previousReceipt = $env:WATCHING_TOGETHER_UPDATE_READY
        try {
            $env:WATCHING_TOGETHER_UPDATE_READY = $receipt
            $newClient = Start-Process -FilePath $newExe -WorkingDirectory $installRoot -PassThru
        } finally {
            $env:WATCHING_TOGETHER_UPDATE_READY = $previousReceipt
        }
        try {
            $confirmed = $false
            $startup = [Diagnostics.Stopwatch]::StartNew()
            while (-not $newClient.HasExited -and $startup.ElapsedMilliseconds -lt 20000) {
                if ((Test-Path -LiteralPath $receipt -PathType Leaf) -and
                    (Get-Content -LiteralPath $receipt -Raw -ErrorAction SilentlyContinue) -ceq "$($newClient.Id) $ToVersion") {
                    $confirmed = $true
                    break
                }
                Start-Sleep -Milliseconds 200
            }
            if ($confirmed -and -not $newClient.HasExited) {
                $keepRecovery = $false
                if ($DownloadedZip) { Remove-VerifiedDownload }
            } else {
                Write-UpdateLog "startup not confirmed; recovery retained at $recoveryRoot; run recover.cmd after closing the client"
                if ($newClient.HasExited) {
                    Restore-PreviousVersion
                    $oldExe = Safe-Target ('超时空会夜机' + $FromVersion + '.exe')
                    if (Test-Path -LiteralPath $oldExe -PathType Leaf) {
                        Start-Process -FilePath $oldExe -WorkingDirectory $installRoot
                    }
                }
            }
        } finally {
            $newClient.Dispose()
        }
    }
    if ($NoRestart) { $keepRecovery = $false }
} catch {
    if ($committed -and $null -eq $newClient) {
        try { Restore-PreviousVersion } catch { Write-UpdateLog "restore failed; recovery retained at $recoveryRoot" }
    }
    $detail = $_.Exception
    while ($null -ne $detail.InnerException) { $detail = $detail.InnerException }
    Write-UpdateLog "failed phase=$phase type=$($detail.GetType().Name) message=$($detail.Message)"
    if (-not $NoRestart -and -not $AcceptCurrent) {
        $oldExe = Safe-Target ('超时空会夜机' + $FromVersion + '.exe')
        if ($clientExited -and -not $committed -and -not $keepRecovery -and (Test-Path -LiteralPath $oldExe -PathType Leaf)) {
            Start-Process -FilePath $oldExe -WorkingDirectory $installRoot
        }
        $message = if ($phase -eq 'acquiring_lock') {
            '无法开始更新：另一个更新程序正在运行，或安装目录不可写。尚未修改程序文件，请关闭重复的更新程序或检查目录权限，再重新打开原客户端。'
        } elseif ($committed) {
            '更新文件已安装，但新版本未能自动启动。请在原目录手动打开新版客户端。详细原因已记录在 crash.log。'
        } elseif (-not $clientExited) {
            '旧客户端未能正常退出，尚未修改程序文件。请关闭所有旧客户端窗口及后台进程后再升级；旧版本无法退出时，可改用完整便携包并保留 config.json 和 stickers。详细原因已记录在 crash.log。'
        } else {
            '更新未完成，已尝试恢复原程序文件。详细原因已记录在 crash.log；请检查日志或使用完整便携包升级，保留 config.json 和 stickers。'
        }
        Add-Type -AssemblyName System.Windows.Forms
        [System.Windows.Forms.MessageBox]::Show(
            $message,
            '超时空会夜机') | Out-Null
    }
    throw
} finally {
    if ($null -ne $archive) { $archive.Dispose() }
    Remove-Item -LiteralPath $tempRoot -Recurse -Force
    if ($ownsRecovery -and -not $keepRecovery) {
        Remove-Item -LiteralPath $recoveryRoot -Recurse -Force
    } elseif ($ownsRecovery) {
        if (Test-Path -LiteralPath $stage) { Remove-Item -LiteralPath $stage -Recurse -Force }
        Write-UpdateLog "recovery retained: $recoveryRoot; run recover.cmd after closing all clients"
    }
    if ($updateLock) { $updateLock.Dispose() }
    Remove-OwnedTemporary $DeltaZip 'portable.delta.zip' 'wt-full-update-'
    Remove-OwnedTemporary $PSCommandPath 'apply_update.ps1' 'wt-update-helper-'
    Remove-OwnedTemporary $PSCommandPath 'apply_update.ps1' 'wt-recovery-helper-'
    Write-UpdateLog 'finished'
}
