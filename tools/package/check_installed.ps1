# Chordeley.exe を起動し、画面が開くか・推薦・保存・MIDI ができるか確かめる（GitHub での自動テスト用）
# 使い方：install.ps1 -NoPause で入れた後に実行する
#         -Exe を付けると、その exe を起動する（展開したフォルダから直接起動する確認。check_unpacked.ps1 から使う）
param(
    [string]$VstMarker = "",   # 確認用の偽物の VST が、呼ばれたときに書く印のファイル
    [string]$Exe = ""          # 起動する exe。省略時は C:\Program Files\Chordeley\Chordeley.exe（ショートカットも確かめる）
)
$ErrorActionPreference = "Stop"

if ($VstMarker) {
    if (-not (Test-Path $VstMarker)) { throw "install.bat から VST の install.ps1 が呼ばれていません" }
    Write-Host "VST の install.ps1 が呼ばれた（渡された設定フォルダ：$(Get-Content $VstMarker)）"
}

if (-not $Exe) {
    $Exe = Join-Path $env:ProgramFiles "Chordeley\Chordeley.exe"
    if (-not (Test-Path $Exe)) { throw "Chordeley.exe が入っていません" }
    if (-not (Test-Path (Join-Path ([Environment]::GetFolderPath("Desktop")) "Chordeley.lnk"))) { throw "デスクトップのショートカットがありません" }
}
Write-Host "起動する exe：$Exe"

# 今いちばん前に出ているウィンドウの名前（画面が開けば「Chordeley」、開けなければエラーの窓の名前になる）
function WindowTitle($proc) {
    $now = Get-Process -Id $proc.Id -ErrorAction SilentlyContinue
    if ($now) { return $now.MainWindowTitle }
    return ""
}

$p = Start-Process $Exe -PassThru
try {
    # 起動を待つ（PyTorch とモデルの読み込みに時間がかかる）
    $models = $null
    for ($i = 0; $i -lt 90 -and -not $p.HasExited; $i++) {
        Start-Sleep -Seconds 2
        try { $models = Invoke-RestMethod -Uri http://127.0.0.1:8000/recommend/models -TimeoutSec 5; break } catch {}
    }
    $log = Join-Path $env:APPDATA "Chordeley\chordeley.log"
    if (Test-Path $log) { Write-Host "---- chordeley.log ----"; Get-Content $log -Tail 60 }
    if (-not $models) { throw "API が返事をしません（exe が終了した：$($p.HasExited)、ウィンドウ名：「$(WindowTitle $p)」）" }
    Write-Host "起動まで：約 $(($i + 1) * 2) 秒"

    # 画面が開いたか（最大 30 秒待つ）
    $title = ""
    for ($j = 0; $j -lt 30 -and -not $p.HasExited; $j++) {
        $title = WindowTitle $p
        if ($title -eq "Chordeley") { break }
        Start-Sleep -Seconds 1
    }
    if ($title -ne "Chordeley") { throw "画面が開きません（ウィンドウ名：「$title」、exe が終了した：$($p.HasExited)）" }
    Write-Host "画面が開いた（ウィンドウ名：$title）"

    $models.models | Format-Table id, uses_existing_checkpoint -AutoSize | Out-String | Write-Host
    Write-Host "読み込めなかった部品：$($models.runtime.import_errors | ConvertTo-Json -Compress)"
    Write-Host "GPT-2 の読み込み：$($models.runtime.model_load_error)"
    $gpt2 = $models.models | Where-Object { $_.id -eq "next_chord_gpt2_label" }
    if (-not $gpt2.uses_existing_checkpoint) { throw "GPT-2 のモデル（best_model）を読めていません" }

    $chord = { param($root, $third) @{ root = $root; third = $third; fifth = "perfect"; seventh = "none"; tensions = @() } }

    # 推薦：C → G → Am の2番目（G）の置き換え候補
    $body = @{ chords = @((& $chord "C" "maj"), (& $chord "G" "maj"), (& $chord "A" "min")); selected_index = 1; top_k = 3;
               model_id = "next_chord_gpt2_label" } | ConvertTo-Json -Depth 5
    $rec = Invoke-RestMethod -Method Post -Uri http://127.0.0.1:8000/recommend -ContentType "application/json" -Body $body
    Write-Host ("推薦：" + (($rec.recommendations | Select-Object -First 3 | ForEach-Object { $_.chord }) -join " / "))
    if (@($rec.recommendations).Count -lt 1) { throw "推薦が返りません" }

    # 保存：%APPDATA%\Chordeley\chordeley.db に入る
    $save = @{ title = "確認"; chords = @((& $chord "C" "maj")); key_root = "C"; memo = ""; tags = "" } | ConvertTo-Json -Depth 5
    Invoke-RestMethod -Method Post -Uri http://127.0.0.1:8000/save -ContentType "application/json; charset=utf-8" `
        -Body ([Text.Encoding]::UTF8.GetBytes($save)) | Out-Null
    $list = Invoke-RestMethod -Uri http://127.0.0.1:8000/progressions
    $db = Join-Path $env:APPDATA "Chordeley\chordeley.db"
    if (-not (Test-Path $db)) { throw "保存先 $db がありません" }
    Write-Host "保存先：$db（保存した進行 $(@($list).Count) 件）"

    # MIDI：なめらか・C3〜B3・ベース音あり
    $midi = @{ title = "確認"; chords = @((& $chord "C" "maj"), (& $chord "A" "min")); voicing = "smooth"; register = 60; bass = $true } |
        ConvertTo-Json -Depth 5 -Compress
    $data = [Convert]::ToBase64String([Text.Encoding]::UTF8.GetBytes($midi)).TrimEnd("=").Replace("+", "-").Replace("/", "_")
    $file = Join-Path $env:TEMP "chordeley-check.mid"
    Invoke-WebRequest -Uri "http://127.0.0.1:8000/midi?data=$data" -OutFile $file -UseBasicParsing
    if ((Get-Item $file).Length -lt 50) { throw "MIDI が作れません" }
    Write-Host "MIDI：$((Get-Item $file).Length) バイト"
    if ($p.HasExited) { throw "途中で Chordeley.exe が終了しました" }
    Write-Host "すべて確認できました" -ForegroundColor Green
}
finally {
    if (-not $p.HasExited) { Stop-Process -Id $p.Id -Force }
    # 次の確認で同じ番号（8000）を使えるよう、少し待つ
    Start-Sleep -Seconds 3
}
