Chordeley（アプリと VST）

■ 入れ方
1. この zip を右クリック →「すべて展開」
2. Studio One と Chordeley アプリを終了する
3. 展開したフォルダの install.bat をダブルクリック →「はい」（管理者の許可）
   ・「Windows によって PC が保護されました」と出たら「詳細情報」→「実行」
4. デスクトップの「Chordeley」でアプリが起動する（初回は 10〜30 秒ほどかかる）

■ Studio One で使う（その PC で最初に1回だけ）
1. loopMIDI（https://www.tobias-erichsen.de/software/loopmidi.html）を入れ、
   ポート名を Chordeley にして「+」を押す
   ・loopMIDI は Windows 起動時に自動で起動する設定にしておく
2. Studio One → オプション → 外部デバイス → 追加 → Chordeley → Chordeley Link
   受信元＝Chordeley、送信先＝なし で OK
3. 「このデバイスはご使用のシステムにインストールされていません」と出たら：
   オプション → 場所 → VST プラグイン →「ブロックリストをリセット」→ Studio One を再起動

■ 知っておくこと
・おすすめ（推薦）は、Chordeley アプリを起動している間だけ出る（VST もアプリに問い合わせる）
・保存した進行は %APPDATA%\Chordeley\chordeley.db に入る（PC ごとに別）
  前の PC の進行を使うときは、前の PC の chordeley.db をこのフォルダにコピーする
・起動時に「画面を開けませんでした」と出たら、その窓に書かれた直し方を試す
  ・.NET Framework が古いと出たら、.NET Framework 4.8 を入れる
    （https://dotnet.microsoft.com/download/dotnet-framework/net48）
・画面が真っ白なときは「Microsoft Edge WebView2 ランタイム」を入れる
・起動しないときは %APPDATA%\Chordeley\chordeley.log に理由が書かれている
・新しい版を入れるときは、新しい zip で同じ手順をもう一度（保存した進行は残る）
・消すときは C:\Program Files\Chordeley と、デスクトップ・スタートメニューの「Chordeley」を削除する
