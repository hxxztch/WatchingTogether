param(
    [string]$ClientExe,
    [string]$InstallDir,
    [ValidateSet('auto','stable','test')][string]$Channel = 'auto',
    [string]$TargetVersion,
    [string]$PackageZip,
    [int]$LauncherProcessId = 0,
    [switch]$CheckOnly,
    [switch]$Recover,
    [switch]$NonInteractive,
    [switch]$NoRestart
)
$ErrorActionPreference = 'Stop'
[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
. "$PSScriptRoot\repair_core.ps1"
$work = $null
try {
    if ($LauncherProcessId -gt 0) {
        $launcher = Get-Process -Id $LauncherProcessId -ErrorAction SilentlyContinue
        if ($launcher -and -not $launcher.WaitForExit(10000)) { throw '修复助手启动进程尚未退出，请重试。' }
    }
    if (-not $NonInteractive) { Add-Type -AssemblyName System.Windows.Forms }
    if (-not $ClientExe -and -not $InstallDir) {
        $candidates = @(Get-ChildItem -LiteralPath (Split-Path $PSScriptRoot) -Filter '*.exe' | Where-Object { $_.Name -match '^超时空会夜机(beta|test|v)\d+\.\d+\.\d+\.exe$' })
        if ($candidates.Count -eq 1) { $ClientExe = $candidates[0].FullName }
    }
    if (-not $ClientExe -and -not $InstallDir -and -not $NonInteractive) {
        $dialog = New-Object Windows.Forms.FolderBrowserDialog
        try {
            $dialog.Description = '选择会夜机安装目录（客户端 EXE 丢失时也可修复）'
            if ($dialog.ShowDialog() -eq 'OK') { $InstallDir = $dialog.SelectedPath }
        } finally { $dialog.Dispose() }
    }
    if ($InstallDir) {
        $install = (Resolve-Path -LiteralPath $InstallDir).Path
        $from = $null
    } elseif ($ClientExe) {
        $ClientExe = (Resolve-Path -LiteralPath $ClientExe).Path
        if ([IO.Path]::GetFileName($ClientExe) -notmatch '^超时空会夜机(?<version>(beta|test|v)\d+\.\d+\.\d+)\.exe$') { throw '请选择保留原始版本名称的客户端 EXE。' }
        $from = $Matches.version
        $install = Split-Path $ClientExe
    } else {
        if ($NonInteractive) { throw '请指定 ClientExe 或 InstallDir。' }
        return
    }
    if (-not $CheckOnly -and ($Recover -or (Test-Path -LiteralPath (Join-Path $install '.wt-update')))) {
        $embedded = Join-Path $PSScriptRoot 'apply_update.ps1'
        $kind = & $embedded -InstallDir $install -InspectRecovery
        if ($kind -eq 'busy') { throw '更新程序仍在运行或目录不可读，请稍后重试。' }
        if ($kind -eq 'incomplete') {
            throw '恢复数据不完整，已保留原目录。请将完整便携包解压到新目录，再复制原目录的 config.json 与 stickers。'
        }
        if ($Recover -or $kind -in @('installing','installed','prepared')) {
            if ($NonInteractive -and -not $Recover) { throw '存在未确认的更新。请先运行更新修复助手并选择恢复旧版。' }
            $prompt = if ($kind -eq 'prepared') { '上次更新停在准备阶段，是否清理未安装的临时文件？' }
                      else { '检测到上次更新未完成。是否先恢复更新前的版本？个人配置和收藏表情将保留。' }
            if (-not $NonInteractive -and [Windows.Forms.MessageBox]::Show(
                $prompt, '更新修复助手', 'YesNo', 'Question') -ne 'Yes') { return }
            # Recover offline even when the previous installer never wrote recover.cmd.
            & powershell.exe -NoProfile -ExecutionPolicy Bypass -File $embedded -InstallDir $install -Recover -NoRestart
            if ($LASTEXITCODE -ne 0) {
                throw '无法完成恢复。请关闭所有客户端并检查 crash.log，原备份已保留。'
            }
            if (-not $NonInteractive) {
                $null = [Windows.Forms.MessageBox]::Show('已完成恢复，可以重新打开客户端或再次运行更新修复助手。', '更新修复助手')
            }
            return
        }
    }
    if (-not $from) { $from = Get-RepairInstalledVersion $install }
    if ($Channel -eq 'auto') {
        $Channel = if (($TargetVersion -and $TargetVersion.StartsWith('test')) -or (-not $TargetVersion -and $from.StartsWith('test'))) { 'test' } else { 'stable' }
        if (-not $TargetVersion) {
            try {
                $config = Get-Content -LiteralPath (Join-Path $install 'config.json') -Raw -Encoding UTF8 | ConvertFrom-Json
                if ($config.update_channel -in @('stable','test')) { $Channel = $config.update_channel }
            } catch {}
        }
        if (-not $NonInteractive -and -not $TargetVersion) {
            $form = New-Object Windows.Forms.Form
            try {
                $form.Text = '更新修复助手：选择更新通道'; $form.Width = 360; $form.Height = 160
                $form.StartPosition = 'CenterScreen'
                $combo = New-Object Windows.Forms.ComboBox
                $combo.DropDownStyle = 'DropDownList'; $combo.SetBounds(20,20,300,30)
                $null = $combo.Items.AddRange(@('稳定版','测试版'))
                $combo.SelectedIndex = if ($Channel -eq 'test') { 1 } else { 0 }
                $button = New-Object Windows.Forms.Button
                $button.Text = '检查最新版本'; $button.SetBounds(190,65,130,30); $button.DialogResult = 'OK'
                $form.Controls.AddRange(@($combo,$button)); $form.AcceptButton = $button
                if ($form.ShowDialog() -ne 'OK') { return }
                $Channel = if ($combo.SelectedIndex -eq 1) { 'test' } else { 'stable' }
            } finally { $form.Dispose() }
        }
    }
    Write-Host '正在检查 GitHub 最新版本…'
    $selected = Select-RepairRelease (Get-RepairReleases) $Channel $TargetVersion
    $to = $selected.tag
    if (-not $TargetVersion -and ($from.StartsWith('test') -eq $to.StartsWith('test')) -and
        [version]($from -replace '^(beta|test|v)', '') -gt [version]($to -replace '^(beta|test|v)', '')) { throw '远端版本早于本机版本，已停止自动更新。' }
    if ($CheckOnly) {
        [pscustomobject]@{current=$from; target=$to; channel=$Channel; asset=$selected.asset.name; digest=$selected.asset.digest} | ConvertTo-Json
        return
    }
    $running = @(Get-Process | Where-Object { try { $_.Path -and (Split-Path $_.Path) -eq $install } catch { $false } })
    if ($running.Count) { throw '请先关闭该目录中的客户端，再运行修复助手。' }
    if (-not $NonInteractive) {
        if ([Windows.Forms.MessageBox]::Show("将使用官方完整包更新或修复：$from → $to。`n保留个人配置和收藏表情。是否继续？", '更新修复助手', 'YesNo', 'Question') -ne 'Yes') { return }
    }
    $work = Join-Path ([IO.Path]::GetTempPath()) ('wt-full-update-' + [guid]::NewGuid().ToString('N'))
    $null = New-Item -ItemType Directory -Path $work
    $updater = Join-Path $work 'apply_update.ps1'
    Copy-Item -LiteralPath (Join-Path $PSScriptRoot 'apply_update.ps1') -Destination $updater
    if (-not $PackageZip) { $PackageZip = Receive-RepairAsset $selected.asset (Join-Path $env:USERPROFILE 'Downloads\WatchingTogether') }
    $prepared = Join-Path $work 'portable.delta.zip'
    Write-Host '正在校验并准备完整包…'
    Convert-RepairFullPackage $PackageZip $install $from $to $selected.asset.digest $prepared
    $arguments = @('-NoProfile','-ExecutionPolicy','Bypass','-File',$updater,'-InstallDir',$install,'-FromVersion',$from,'-ToVersion',$to,'-DeltaZip',$prepared)
    if ($NoRestart) { $arguments += '-NoRestart' }
    & powershell.exe @arguments
    if ($LASTEXITCODE -ne 0) { throw '安装未完成，请查看上述错误和安装目录中的恢复入口。' }
} catch {
    if (-not $NonInteractive) { $null = [Windows.Forms.MessageBox]::Show($_.Exception.Message, '更新修复助手', 'OK', 'Error') }
    Write-Error $_
    exit 1
} finally {
    if ($work -and (Test-Path -LiteralPath $work)) {
        foreach ($name in @('portable.delta.zip','apply_update.ps1')) {
            $owned = Join-Path $work $name
            if (Test-Path -LiteralPath $owned -PathType Leaf) {
                Remove-Item -LiteralPath $owned -Force -ErrorAction SilentlyContinue
            }
        }
        if (-not @(Get-ChildItem -LiteralPath $work -Force).Count) {
            Remove-Item -LiteralPath $work -ErrorAction SilentlyContinue
        }
    }
    $helperParent = [IO.Path]::GetFullPath([IO.Path]::GetTempPath()).TrimEnd('\')
    if ($LauncherProcessId -gt 0 -and (Split-Path $PSScriptRoot) -eq $helperParent -and
        (Split-Path $PSScriptRoot -Leaf) -match '^wt-repair-[a-f0-9]{32}$') {
        foreach ($name in @('repair_current.ps1','repair_core.ps1','apply_update.ps1')) {
            Remove-Item -LiteralPath (Join-Path $PSScriptRoot $name) -Force -ErrorAction SilentlyContinue
        }
        if (-not @(Get-ChildItem -LiteralPath $PSScriptRoot -Force).Count) {
            # PowerShell's location and the Windows working directory are separate.
            Set-Location -LiteralPath $helperParent
            [Environment]::CurrentDirectory = $helperParent
            Remove-Item -LiteralPath $PSScriptRoot -ErrorAction SilentlyContinue
        }
    }
}
