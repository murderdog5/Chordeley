# Chordeley のパッケージ（他の PC に入れる zip）を作る。make_package.bat から呼ばれる
#
#  できる物：dist\Chordeley-Package.zip
#    App\Chordeley\Chordeley.exe … アプリ（Python なしで動く。推薦モデルも中に入る）
#    VST\                          … Actions からダウンロードした Chordeley-Windows の中身
#    install.bat / install.ps1     … 他の PC でダブルクリックして入れる
#    README.txt                    … 入れ方
#
#  使い方：make_package.bat                                      … ダウンロードフォルダの一番新しい Chordeley-Windows*.zip を使う
#          make_package.bat -VstZip C:\Users\netan\Downloads\Chordeley-Windows.zip
param(
    [string]$VstZip = "",    # Actions からダウンロードした Chordeley-Windows の zip（展開したフォルダでもよい）
    [switch]$SkipVst,        # VST を入れない（GitHub での確認用）
    [string]$Python = ""     # 作業用の Python を作る元。省略時は .venv の Python、なければ py -3.11
)

$ErrorActionPreference = "Stop"
$here = $PSScriptRoot
$root = (Resolve-Path (Join-Path $here "..\..")).Path
$work = Join-Path $root "build\package"
$venv = Join-Path $root "build\package-venv"
$dist = Join-Path $root "dist"
$packageDir = Join-Path $dist "Chordeley-Package"
$zip = Join-Path $dist "Chordeley-Package.zip"

function Step([string]$text) { Write-Host ""; Write-Host "== $text" -ForegroundColor Cyan }
function Fail([string]$text) { Write-Host ""; Write-Host "失敗しました：$text" -ForegroundColor Red; exit 1 }

# 外部のコマンドを動かし、失敗したら止める（警告の文字が出ても止めず、成否は終了コードで見る）
function Run([string]$exe, [string[]]$arguments) {
    $ErrorActionPreference = "Continue"
    & $exe @arguments
    if ($LASTEXITCODE -ne 0) { Fail "$exe $($arguments -join ' ')（終了コード $LASTEXITCODE）" }
}

New-Item -ItemType Directory -Force -Path $work, $dist | Out-Null

# ---- 1. VST（Actions の Chordeley-Windows）----
$vstDir = $null
if ($SkipVst) {
    Step "1/5 VST は入れない（-SkipVst）"
} else {
    Step "1/5 VST を探す"
    if (-not $VstZip) {
        $downloads = $null
        try { $downloads = (New-Object -ComObject Shell.Application).NameSpace("shell:Downloads").Self.Path } catch {}
        if (-not $downloads) { $downloads = Join-Path $env:USERPROFILE "Downloads" }
        $found = Get-ChildItem -Path $downloads -Filter "Chordeley-Windows*.zip" -File -ErrorAction SilentlyContinue |
            Sort-Object LastWriteTime -Descending | Select-Object -First 1
        if ($found) { $VstZip = $found.FullName }
    }
    if (-not $VstZip -or -not (Test-Path $VstZip)) {
        Fail ("Chordeley-Windows の zip が見つかりません。`n" +
              "  https://github.com/murderdog5/chordeley-vst/actions の一番上の実行結果を開き、" +
              "下の Artifacts から Chordeley-Windows をダウンロードしてから、もう一度実行してください。`n" +
              "  別の場所にあるときは：make_package.bat -VstZip （zip の場所）")
    }
    $vstWork = Join-Path $work "vst"
    if (Test-Path $vstWork) { Remove-Item -Recurse -Force $vstWork }
    if ((Get-Item $VstZip).PSIsContainer) {
        Copy-Item -Recurse $VstZip $vstWork
    } else {
        Expand-Archive -Path $VstZip -DestinationPath $vstWork
    }
    $installer = Get-ChildItem -Path $vstWork -Recurse -Filter "install.ps1" |
        Where-Object { Test-Path (Join-Path $_.DirectoryName "Chordeley.vst3") } | Select-Object -First 1
    if (-not $installer) { Fail "$VstZip の中に Chordeley.vst3 と install.ps1 が見つかりません" }
    $vstDir = $installer.DirectoryName
    Write-Host "使う VST：$VstZip（$((Get-Item $VstZip).LastWriteTime.ToString('yyyy-MM-dd HH:mm')) のファイル）"
}

# ---- 2. 作業用の Python（いつもの .venv とは別。GPU なしの PyTorch で、どの PC でも動き、サイズも小さい）----
Step "2/5 作業用の Python を用意する（初回は数分かかる）"
$vpy = Join-Path $venv "Scripts\python.exe"
if (-not (Test-Path $vpy)) {
    if (-not $Python) {
        $devPython = Join-Path $root ".venv\Scripts\python.exe"
        if (Test-Path $devPython) { $Python = $devPython }
    }
    if ($Python) { Run $Python @("-m", "venv", $venv) }
    else { Run "py" @("-3.11", "-m", "venv", $venv) }
}
Run $vpy @("-m", "pip", "install", "--disable-pip-version-check", "--upgrade", "pip")
Run $vpy @("-m", "pip", "install", "--disable-pip-version-check", "torch", "--index-url", "https://download.pytorch.org/whl/cpu")
Run $vpy @("-m", "pip", "install", "--disable-pip-version-check",
           "fastapi", "uvicorn", "pywebview", "numpy", "safetensors", "transformers", "pyinstaller")

# ---- 3. 推薦モデル（必要なファイルだけ。学習途中の保存などは入れない）----
Step "3/5 推薦モデルを集める"
$artifacts = Join-Path $root "chord_model\artifacts"
$models = Join-Path $work "models"
if (Test-Path $models) { Remove-Item -Recurse -Force $models }
New-Item -ItemType Directory -Force -Path $models | Out-Null

# Dir：artifacts の中のフォルダ / Env：別の場所を環境変数で指定しているとき / Files：必須 / Optional：あれば入れる
$pc2vFiles = @("config.json", "vocab.json", "best_model.pt", "pair_ids.npy", "pair_mask.npy")
$table = @(
    @{ Name = "共通の語彙"; Dir = ""; Files = @("vocab.json", "vocab_decoder.json"); Optional = @("token_counts.json", "context_baseline.npz") },
    @{ Name = "next_chord_gpt2_label"; Dir = "best_model"; Files = @("config.json", "model.safetensors"); Optional = @("generation_config.json") },
    @{ Name = "masked_label_pitch_v1"; Dir = "masked_label_pitch_v1"; Env = "CHORDELEY_MASKED_MODEL_DIR"; Files = @("config.json", "vocab.json", "best_model.pt") },
    @{ Name = "masked_pitch_only_v1"; Dir = "masked_pitch_only_v1"; Env = "CHORDELEY_PITCH_ONLY_MODEL_DIR"; Files = @("config.json", "best_model.pt") },
    @{ Name = "pitch12_full_v1_epoch2（既定）"; Dir = "pitch12_full_v1_epoch2"; Env = "CHORDELEY_PITCH12_FULL_MODEL_DIR"; Files = @("config.json", "best_model.pt"); Optional = @("token_counts_train.json") },
    @{ Name = "pitchclass2vec_transformer_v1"; Dir = "pitchclass2vec_transformer_converged_v1"; Env = "CHORDELEY_PITCHCLASS2VEC_TRANSFORMER_DIR"; Files = $pc2vFiles },
    @{ Name = "pitchclass2vec_bilstm_attention_v1"; Dir = "pitchclass2vec_bilstm_attention_converged_v1"; Env = "CHORDELEY_PITCHCLASS2VEC_BILSTM_ATTENTION_DIR"; Files = $pc2vFiles }
)
$missingModels = 0
foreach ($m in $table) {
    $source = $artifacts
    if ($m.Dir) { $source = Join-Path $artifacts $m.Dir }
    if ($m.Env -and [Environment]::GetEnvironmentVariable($m.Env)) { $source = [Environment]::GetEnvironmentVariable($m.Env) }
    $lacking = @($m.Files | Where-Object { -not (Test-Path (Join-Path $source $_)) })
    if ($lacking.Count -gt 0) {
        if (-not $m.Dir) { Fail "$source に $($lacking -join '・') がありません" }
        Write-Host "  入れない：$($m.Name)（$source に $($lacking -join '・') がない）" -ForegroundColor Yellow
        $missingModels++
        continue
    }
    $target = $models
    if ($m.Dir) { $target = Join-Path $models $m.Dir }
    New-Item -ItemType Directory -Force -Path $target | Out-Null
    foreach ($f in (@($m.Files) + @($m.Optional))) {
        if ($f -and (Test-Path (Join-Path $source $f))) { Copy-Item (Join-Path $source $f) $target }
    }
    Write-Host "  入れる：$($m.Name)"
}
$modelMB = [math]::Round(((Get-ChildItem -Recurse -File $models | Measure-Object Length -Sum).Sum) / 1MB)
Write-Host "  モデルの合計：$modelMB MB"

# ---- 4. アプリを Chordeley.exe にまとめる ----
Step "4/5 アプリを Chordeley.exe にまとめる（数分かかる）"
$env:CHORDELEY_MODELS_DIR = $models
Run $vpy @("-m", "PyInstaller", "--noconfirm", "--clean",
           "--distpath", (Join-Path $work "app"), "--workpath", (Join-Path $work "pyinstaller"),
           (Join-Path $here "Chordeley.spec"))
$exe = Join-Path $work "app\Chordeley\Chordeley.exe"
if (-not (Test-Path $exe)) { Fail "Chordeley.exe ができませんでした" }

# ---- 5. 1つのフォルダに並べて zip にする ----
Step "5/5 zip にまとめる"
if (Test-Path $packageDir) { Remove-Item -Recurse -Force $packageDir }
if (Test-Path $zip) { Remove-Item -Force $zip }
New-Item -ItemType Directory -Force -Path (Join-Path $packageDir "App") | Out-Null
Copy-Item -Recurse (Join-Path $work "app\Chordeley") (Join-Path $packageDir "App\Chordeley")
if ($vstDir) { Copy-Item -Recurse $vstDir (Join-Path $packageDir "VST") }
Copy-Item (Join-Path $here "install.bat"), (Join-Path $here "install.ps1"), (Join-Path $here "README.txt") $packageDir

# Windows 10 以降に入っている tar で zip にする（大きなファイルでも速い）。なければ Compress-Archive
$tar = Join-Path $env:SystemRoot "System32\tar.exe"
if (Test-Path $tar) {
    Push-Location $dist
    try { Run $tar @("-a", "-c", "-f", "Chordeley-Package.zip", "Chordeley-Package") } finally { Pop-Location }
} else {
    Compress-Archive -Path $packageDir -DestinationPath $zip
}

$zipMB = [math]::Round((Get-Item $zip).Length / 1MB)
Write-Host ""
Write-Host "できました：$zip（$zipMB MB）" -ForegroundColor Green
if ($missingModels -gt 0) { Write-Host "※ 黄色の「入れない」モデルは、他の PC では選べません" -ForegroundColor Yellow }
if (-not $vstDir) { Write-Host "※ VST は入っていません（アプリだけ）" -ForegroundColor Yellow }
Write-Host "この zip を他の PC にコピーし、展開して install.bat をダブルクリックしてください。"
