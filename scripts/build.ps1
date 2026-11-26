param([switch]$SkipAssets)
$ErrorActionPreference = 'Stop'
$root = Split-Path $PSScriptRoot -Parent
$editor = 'C:/Users/ianmy/Unity/Hub/Editor/6000.6.8f1/Editor/Unity.exe'
$proc = Start-Process -FilePath $editor -ArgumentList @("-batchmode", "-quit", "-projectPath", "`"$root/UnityProject`"", "-executeMethod", "StudioBuilder.Build", "-logFile", "`"$root/build-unity.log`"") -Wait -PassThru -WindowStyle Hidden
if ($proc.ExitCode -ne 0) { throw "Unity build failed: $($proc.ExitCode)" }
if (!(Test-Path "$root/build/BestiaryStudio.exe")) { throw 'Build did not produce an executable' }
New-Item -ItemType Directory -Force "$root/build/worker" | Out-Null
Copy-Item "$root/worker/*" "$root/build/worker" -Recurse -Force
foreach ($dir in @("packages", "schemas")) { if (Test-Path "$root/$dir") { New-Item -ItemType Directory -Force "$root/build/$dir" | Out-Null; Copy-Item "$root/$dir/*" "$root/build/$dir" -Recurse -Force } }
$assetSrc = "$root/assets/bestiary"
$assetDst = "$root/build/assets/bestiary"
if ((Test-Path $assetSrc) -and !$SkipAssets) {
    New-Item -ItemType Directory -Force $assetDst | Out-Null
    Copy-Item "$assetSrc/*" $assetDst -Recurse -Force
    Write-Host "Copied packaged assets to $assetDst"
} elseif (!$SkipAssets) {
    Write-Warning "Packaged asset directory not found at $assetSrc; BESTIARY_ASSET_DIR must be configured at runtime"
}
Write-Host "Built $root/build/BestiaryStudio.exe"



