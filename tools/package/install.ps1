# Chordeley のインストール（アプリと VST）。install.bat から呼ばれる
#  1. アプリ → C:\Program Files\Chordeley\Chordeley.exe（デスクトップとスタートメニューに「Chordeley」を作る）
#  2. VST と Studio One 連携 → VST\install.ps1 に任せる（VST3・編集コマンド・外部デバイス・受け渡し用フォルダ）
param(
    [string]$UserAppData = $env:APPDATA,
    [string]$Desktop = [Environment]::GetFolderPath("Desktop"),
    [string]$Programs = [Environment]::GetFolderPath("Programs"),
    [switch]$NoPause   # 確認用（GitHub での自動テスト）：最後に Enter を待たない
)

$ErrorActionPreference = "Stop"
$here = Split-Path -Parent $MyInvocation.MyCommand.Path

# 管理者でなければ、管理者として開き直す（Program Files に書くため）。
# デスクトップなどの場所は、開き直す前（今のユーザー）のものを渡す
$principal = New-Object Security.Principal.WindowsPrincipal([Security.Principal.WindowsIdentity]::GetCurrent())
if (-not $principal.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) {
    $argList = @("-NoProfile", "-ExecutionPolicy", "Bypass",
        "-File", "`"$($MyInvocation.MyCommand.Path)`"",
        "-UserAppData", "`"$UserAppData`"", "-Desktop", "`"$Desktop`"", "-Programs", "`"$Programs`"")
    try {
        Start-Process powershell -Verb RunAs -ArgumentList $argList
    } catch {
        Write-Host "管理者の許可が得られなかったので、入れられませんでした（もう一度 install.bat を実行して「はい」を押してください）。"
        if (-not $NoPause) { Read-Host "Enter キーで閉じます" | Out-Null }
    }
    exit
}

function Finish([string]$message) {
    Write-Host ""
    Write-Host $message
    if (-not $NoPause) { Read-Host "Enter キーで閉じます" | Out-Null }
    exit
}

try {
    if (Get-Process -Name "Chordeley" -ErrorAction SilentlyContinue) {
        Finish "Chordeley アプリが起動しています。終了してから、もう一度 install.bat を実行してください。"
    }

    # 1. アプリ（前に入れた物は消してから入れ直す。保存した進行は %APPDATA%\Chordeley にあるので消えない）
    $appSource = Join-Path $here "App\Chordeley"
    if (-not (Test-Path (Join-Path $appSource "Chordeley.exe"))) {
        Finish "App\Chordeley\Chordeley.exe が見つかりません。zip をすべて展開してから、展開したフォルダの install.bat を実行してください。"
    }
    $appDir = Join-Path $env:ProgramFiles "Chordeley"
    if (Test-Path $appDir) { Remove-Item -Recurse -Force $appDir }
    Copy-Item -Recurse -Force $appSource $appDir
    # インターネットから来た印を外す（起動のたびに警告が出ないように）
    Get-ChildItem -Recurse -File $appDir | Unblock-File
    $exe = Join-Path $appDir "Chordeley.exe"
    $shell = New-Object -ComObject WScript.Shell
    foreach ($folder in @($Desktop, $Programs)) {
        if (-not $folder) { continue }
        New-Item -ItemType Directory -Force -Path $folder | Out-Null
        $link = $shell.CreateShortcut((Join-Path $folder "Chordeley.lnk"))
        $link.TargetPath = $exe
        $link.WorkingDirectory = $appDir
        $link.Description = "Chordeley（コード進行づくり）"
        $link.Save()
    }
    Write-Host "[アプリ] $appDir（デスクトップとスタートメニューに「Chordeley」を作りました）"

    # アプリの画面の部品（pythonnet）は .NET Framework 4.7.2 以上が要る（461808 は 4.7.2 の版の番号）
    $release = 0
    try { $release = (Get-ItemProperty "HKLM:\SOFTWARE\Microsoft\NET Framework Setup\NDP\v4\Full" -ErrorAction Stop).Release } catch {}
    if ($release -lt 461808) {
        Write-Host "注意：この PC の .NET Framework が古いか、入っていません（4.7.2 以上が必要）。" -ForegroundColor Yellow
        Write-Host "      このままではアプリの画面が開かないので、Microsoft のサイトで「.NET Framework 4.8」を入れてください。" -ForegroundColor Yellow
    }

    # 2. VST と Studio One 連携
    $vstInstaller = Join-Path $here "VST\install.ps1"
    if (-not (Test-Path $vstInstaller)) {
        Finish "完了しました（この zip には VST が入っていないので、アプリだけ入れました）。"
    }
    Write-Host ""
    Write-Host "続けて VST と Studio One 連携を入れます…"
    & powershell -NoProfile -ExecutionPolicy Bypass -File $vstInstaller -UserAppData $UserAppData
    exit
}
catch {
    Finish ("失敗しました：" + $_.Exception.Message)
}
