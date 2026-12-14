# Windows PowerShell 5.1 / .NET only. No client runtime is imported.
Add-Type -AssemblyName System.IO.Compression.FileSystem

function Get-RepairHash([string]$path) {
    $stream = [IO.File]::OpenRead($path)
    $hash = [Security.Cryptography.SHA256]::Create()
    try { return [BitConverter]::ToString($hash.ComputeHash($stream)).Replace('-', '').ToLowerInvariant() }
    finally { $hash.Dispose(); $stream.Dispose() }
}

function Open-RepairResponse([string]$url, [long]$offset = 0) {
    for ($redirect = 0; $redirect -le 5; $redirect++) {
        $uri = [Uri]$url
        if ($uri.Scheme -ne 'https' -or $uri.UserInfo -or $uri.Port -ne 443 -or
            -not ($uri.Host -in @('github.com', 'api.github.com', 'raw.githubusercontent.com') -or
                $uri.Host.EndsWith('.githubusercontent.com'))) { throw 'Untrusted update address' }
        $request = [Net.HttpWebRequest]::Create($uri)
        $request.UserAgent = 'WatchingTogether-IndependentRepair'
        $request.AllowAutoRedirect = $false
        $request.Timeout = 20000
        $request.ReadWriteTimeout = 20000
        $request.Headers['Accept-Encoding'] = 'identity'
        if ($offset) { $request.AddRange($offset) }
        $response = $request.GetResponse()
        if ([int]$response.StatusCode -in @(301,302,303,307,308)) {
            try { $url = [Uri]::new($uri, $response.Headers['Location']).AbsoluteUri }
            finally { $response.Dispose() }
        } else { return $response }
    }
    throw 'Too many update redirects'
}

function Read-RepairJson([string]$url) {
    $response = Open-RepairResponse $url
    $buffer = New-Object byte[] 65536
    $memory = New-Object IO.MemoryStream
    try {
        $inputStream = $response.GetResponseStream()
        while (($count = $inputStream.Read($buffer, 0, $buffer.Length)) -gt 0) {
            if ($memory.Length + $count -gt 4MB) { throw 'Release metadata too large' }
            $memory.Write($buffer, 0, $count)
        }
        $parsed = [Text.Encoding]::UTF8.GetString($memory.ToArray()) | ConvertFrom-Json
        foreach ($item in $parsed) { Write-Output $item }
    } finally { $response.Dispose(); $memory.Dispose() }
}

function Get-RepairReleases {
    $result = @()
    foreach ($url in @('https://api.github.com/repos/hxxztch/WatchingTogether/releases?per_page=100',
                       'https://raw.githubusercontent.com/hxxztch/WatchingTogether/update-feed/releases.json')) {
        try {
            $items = @(Read-RepairJson $url)
            if ($items.Count -and $items[0].tag_name) { $result += $items }
        } catch { Write-Warning ('Release endpoint unavailable: ' + $_.Exception.Message) }
    }
    if (-not $result.Count) { throw 'GitHub release metadata unavailable; try again later' }
    return $result
}

function Select-RepairRelease($releases, [string]$channel, [string]$target = '') {
    $matches = @($releases | Where-Object {
        -not $_.draft -and $_.tag_name -match '^(beta|test|v)\d+\.\d+\.\d+$' -and
        (($channel -eq 'test' -and $_.tag_name.StartsWith('test')) -or
         ($channel -eq 'stable' -and -not $_.tag_name.StartsWith('test'))) -and
        (-not $target -or $_.tag_name -eq $target)
    } | Sort-Object { [version]($_.tag_name -replace '^(beta|test|v)', '') } -Descending)
    foreach ($release in $matches) {
        $asset = @($release.assets | Where-Object { $_.name -eq ($release.tag_name + '.zip') })[0]
        if ($asset) {
            $null = Assert-RepairAsset $asset
            return [pscustomobject]@{tag=$release.tag_name; asset=$asset; release=$release}
        }
    }
    throw 'No full package is available for the selected channel/version'
}

function Assert-RepairAsset($asset) {
    if (-not $asset -or $asset.digest -notmatch '^sha256:[a-fA-F0-9]{64}$' -or
        $asset.browser_download_url -notmatch '^https://github\.com/hxxztch/WatchingTogether/releases/download/' -or
        [long]$asset.size -le 0 -or [long]$asset.size -gt 2GB) { throw 'Release asset lacks trusted URL, size or SHA256' }
}

function Receive-RepairAsset($asset, [string]$directory) {
    Assert-RepairAsset $asset
    if ($asset.name -notmatch '^(beta|test|v)\d+\.\d+\.\d+(?:-to-(beta|test|v)\d+\.\d+\.\d+\.delta)?\.zip$') { throw 'Invalid archive name' }
    $null = New-Item -ItemType Directory -Force -Path $directory
    $target = Join-Path $directory $asset.name
    $expected = $asset.digest.Substring(7).ToLowerInvariant()
    if ((Test-Path -LiteralPath $target -PathType Leaf) -and (Get-RepairHash $target) -eq $expected) { return $target }
    $partial = $target + '.part-' + $expected
    for ($attempt = 0; $attempt -lt 3; $attempt++) {
        $output = $response = $null
        try {
            $output = [IO.File]::Open($partial, 'OpenOrCreate', 'ReadWrite', 'None')
            $offset = $output.Length
            if ($offset -ge [long]$asset.size) { $output.SetLength(0); $offset = 0 }
            $response = Open-RepairResponse $asset.browser_download_url $offset
            if ([int]$response.StatusCode -eq 206) {
                $range = 'bytes {0}-{1}/{2}' -f $offset, ([long]$asset.size - 1), $asset.size
                if (-not $offset -or $response.Headers['Content-Range'] -cne $range) { throw 'Invalid download resume range' }
            } elseif ([int]$response.StatusCode -eq 200) {
                $offset = 0; $output.SetLength(0)
            } else { throw 'Unexpected download status' }
            $output.Position = $offset
            $inputStream = $response.GetResponseStream()
            $buffer = New-Object byte[] 1048576
            while (($count = $inputStream.Read($buffer, 0, $buffer.Length)) -gt 0) {
                if ($output.Position + $count -gt [long]$asset.size) { throw 'Download exceeds published size' }
                $output.Write($buffer, 0, $count)
                Write-Progress -Activity 'Downloading verified update' -Status $asset.name -PercentComplete ([int]($output.Position * 100 / [long]$asset.size))
            }
            if ($output.Length -ne [long]$asset.size) { throw 'Download interrupted' }
            $output.Dispose(); $output = $null
            if ((Get-RepairHash $partial) -ne $expected) {
                Remove-Item -LiteralPath $partial -Force
                throw 'Download SHA256 mismatch'
            }
            Move-Item -LiteralPath $partial -Destination $target -Force
            Write-Progress -Activity 'Downloading verified update' -Completed
            return $target
        } catch {
            if ($attempt -eq 2) { throw }
            Write-Warning 'Download interrupted; retrying with retained progress'
            Start-Sleep -Seconds ($attempt + 1)
        } finally {
            if ($response) { $response.Dispose() }
            if ($output) { $output.Dispose() }
        }
    }
}

function Assert-RepairPath([string]$name) {
    if (-not $name -or $name.StartsWith('/') -or $name -match '[\\:\x00-\x1f]' -or
        @($name.Split('/') | Where-Object { -not $_ -or $_ -in @('.', '..') -or $_ -match '[ .]$' -or
            $_ -match '^(?i:con|prn|aux|nul|com[1-9]|lpt[1-9])(?:\.|$)' }).Count) { throw 'Unsafe package path' }
    if ($name -in @('config.json','crash.log','crash.log.1','crash.log.2','crash.log.3','fatal.log','fatal.log.1') -or
        $name.Split('/')[0] -in @('stickers','.wt-update','.wt-update.lock')) { throw 'Protected personal/recovery path' }
}

function Get-RepairTarget([string]$install, [string]$relative) {
    Assert-RepairPath $relative
    $path = [IO.Path]::GetFullPath((Join-Path $install $relative))
    if (-not $path.StartsWith($install.TrimEnd('\') + '\', [StringComparison]::OrdinalIgnoreCase)) { throw 'Path escaped installation' }
    $ancestor = $path
    while ($ancestor -and $ancestor -ne $install) {
        if ((Test-Path -LiteralPath $ancestor) -and ((Get-Item -LiteralPath $ancestor -Force).Attributes -band [IO.FileAttributes]::ReparsePoint)) { throw 'Linked installation path' }
        $ancestor = Split-Path $ancestor
    }
    return $path
}

function Read-RepairEntry($entry) {
    if (-not $entry -or $entry.Length -gt 4MB) { throw 'Missing or oversized inventory' }
    $reader = New-Object IO.StreamReader($entry.Open(), [Text.Encoding]::UTF8)
    try { return $reader.ReadToEnd() | ConvertFrom-Json } finally { $reader.Dispose() }
}

function Convert-RepairFullPackage([string]$package, [string]$install, [string]$from, [string]$to, [string]$expected, [string]$output) {
    if ('sha256:' + (Get-RepairHash $package) -ine $expected) { throw 'Full package SHA256 mismatch' }
    $install = [IO.Path]::GetFullPath($install).TrimEnd('\')
    $archive = [IO.Compression.ZipFile]::OpenRead($package)
    $delta = $null
    try {
        $files = @{}; $roots = @{}; $total = 0L
        foreach ($entry in $archive.Entries) {
            if ($entry.FullName.EndsWith('/')) { continue }
            $pieces = $entry.FullName.Split([char[]]'/', 2)
            if ($pieces.Count -ne 2) { throw 'Invalid portable root' }
            Assert-RepairPath $pieces[0]
            $relative = $pieces[1]
            Assert-RepairPath $relative
            if ($files.ContainsKey($relative) -or (($entry.ExternalAttributes -shr 16) -band 0xF000) -eq 0xA000) { throw 'Duplicate or linked archive entry' }
            $files[$relative] = $entry; $roots[$pieces[0]] = $true; $total += $entry.Length
            if ($files.Count -gt 30000 -or $total -gt 4GB) { throw 'Portable package too large' }
        }
        if ($roots.Count -ne 1) { throw 'Invalid portable root count' }
        $inventory = Read-RepairEntry $files['_internal/package-files.json']
        if ($inventory.version -ne $to -or @($inventory.files).Count -ne $files.Count -or
            @(Compare-Object @($inventory.files | Sort-Object) @($files.Keys | Sort-Object)).Count -or
            -not $files.ContainsKey('超时空会夜机' + $to + '.exe')) { throw 'Invalid full package inventory/version' }
        $oldFiles = @()
        try {
            $old = Get-Content -LiteralPath (Get-RepairTarget $install '_internal/package-files.json') -Raw -Encoding UTF8 | ConvertFrom-Json
            if ($old.version -ne $from -or $old.files -isnot [array]) { throw 'Invalid old inventory' }
            $seen = @{}
            foreach ($name in $old.files) {
                Assert-RepairPath $name
                if ($seen.ContainsKey($name)) { throw 'Duplicate old inventory entry' }
                $seen[$name] = $true
            }
            $oldFiles = @($old.files)
        } catch {
            Write-Warning 'Old inventory unavailable; repairing known files and preserving unknown files'
            if ($from -ne $to) { $oldFiles = @('超时空会夜机' + $from + '.exe') }
        }
        $manifest = @{schema=1; from_version=$from; to_version=$to; files=@(); removed=@()}
        $delta = [IO.Compression.ZipFile]::Open($output, 'Create')
        foreach ($name in $files.Keys) {
            $path = Get-RepairTarget $install $name
            $previous = if (Test-Path -LiteralPath $path -PathType Leaf) { Get-RepairHash $path } else { $null }
            $source = $files[$name].Open(); $hash = [Security.Cryptography.SHA256]::Create()
            try { $checksum = [BitConverter]::ToString($hash.ComputeHash($source)).Replace('-', '').ToLowerInvariant() }
            finally { $source.Dispose(); $hash.Dispose() }
            if ($previous -eq $checksum) { continue }
            $entry = $delta.CreateEntry('files/' + $name, [IO.Compression.CompressionLevel]::NoCompression)
            $destination = $entry.Open(); $source = $files[$name].Open()
            try { $source.CopyTo($destination) } finally { $source.Dispose(); $destination.Dispose() }
            $manifest.files += @{path=$name; old_sha256=$previous; sha256=$checksum}
        }
        foreach ($name in $oldFiles) {
            if ($files.ContainsKey($name)) { continue }
            $path = Get-RepairTarget $install $name
            if (Test-Path -LiteralPath $path -PathType Leaf) { $manifest.removed += @{path=$name; old_sha256=(Get-RepairHash $path)} }
        }
        $entry = $delta.CreateEntry('manifest.json')
        $writer = New-Object IO.StreamWriter($entry.Open(), (New-Object Text.UTF8Encoding($false)))
        try { $writer.Write(($manifest | ConvertTo-Json -Depth 20)) } finally { $writer.Dispose() }
    } finally { if ($delta) { $delta.Dispose() }; $archive.Dispose() }
}

function Get-RepairInstalledVersion([string]$install) {
    foreach ($relative in @('.wt-update/state.json', '_internal/package-files.json')) {
        $path = Join-Path $install $relative
        if (-not (Test-Path -LiteralPath $path -PathType Leaf)) { continue }
        try {
            $record = Get-Content -LiteralPath $path -Raw -Encoding UTF8 | ConvertFrom-Json
            $version = if ($relative -eq '.wt-update/state.json') { $record.from_version } else { $record.version }
            if ($version -match '^(beta|test|v)\d+\.\d+\.\d+$') { return $version }
        } catch {}
    }
    throw '无法从安装清单或恢复记录识别版本，请选择原安装目录。'
}
