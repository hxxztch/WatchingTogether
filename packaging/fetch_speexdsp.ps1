$ErrorActionPreference = 'Stop'
$root = Join-Path (Split-Path $PSScriptRoot) 'tools\speexdsp'
$package = 'speexdsp-1.2.1-h5112557_1'
$sha = '21b24675b22c7863cf9cadbb6eb0f1f8092df8e23f78bd58a0ab8439f2ac5839'
New-Item -ItemType Directory -Force -Path $root | Out-Null
$archive = Join-Path $root "$package.conda"
Invoke-WebRequest -UseBasicParsing "https://conda.anaconda.org/conda-forge/win-64/$package.conda" -OutFile $archive
$inputStream = [IO.File]::OpenRead($archive)
$hasher = [Security.Cryptography.SHA256]::Create()
try { $actual = [BitConverter]::ToString($hasher.ComputeHash($inputStream)).Replace('-', '') }
finally { $hasher.Dispose(); $inputStream.Dispose() }
if ($actual -ne $sha) { throw 'SpeexDSP checksum mismatch' }
tar.exe -xf $archive -C $root "pkg-$package.tar.zst" "info-$package.tar.zst"
if ($LASTEXITCODE) { throw 'Could not extract SpeexDSP package' }
tar.exe -xf (Join-Path $root "pkg-$package.tar.zst") -C $root
if ($LASTEXITCODE) { throw 'Could not extract SpeexDSP DLL' }
tar.exe -xf (Join-Path $root "info-$package.tar.zst") -C $root info/licenses
if ($LASTEXITCODE) { throw 'Could not extract SpeexDSP license' }
