# 展開したフォルダの Chordeley.exe を直接起動しても、画面が開くか確かめる（GitHub での自動テスト用）
# ダウンロードした zip をエクスプローラーで展開すると、中のファイルに「インターネットから来た」印（Zone.Identifier）が付く。
# 印の付いた DLL は .NET が読み込みを断るので、同じ印を DLL に付けてから起動する
# 使い方：make_package.ps1 の後に実行する
$ErrorActionPreference = "Stop"
$root = (Resolve-Path (Join-Path $PSScriptRoot "..\..")).Path
$source = Join-Path $root "dist\Chordeley-Package\App\Chordeley"
$temp = if ($env:RUNNER_TEMP) { $env:RUNNER_TEMP } else { $env:TEMP }
$dir = Join-Path $temp "unpacked\Chordeley"

if (Test-Path $dir) { Remove-Item -Recurse -Force $dir }
New-Item -ItemType Directory -Force -Path (Split-Path $dir) | Out-Null
Copy-Item -Recurse $source $dir

# exe には付けない（付けると起動のたびに確認の窓が出る。人なら「実行」を押して進める所）
$dlls = Get-ChildItem -Recurse -File -Filter *.dll $dir
foreach ($dll in $dlls) {
    Set-Content -Path $dll.FullName -Stream Zone.Identifier -Value "[ZoneTransfer]`r`nZoneId=3"
}
Write-Host "インターネットから来た印を付けた DLL：$($dlls.Count) 個"

& (Join-Path $PSScriptRoot "check_installed.ps1") -Exe (Join-Path $dir "Chordeley.exe")
