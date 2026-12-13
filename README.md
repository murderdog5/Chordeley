# Chordeley

コード進行の作成・保存と、前後の流れに合わせたコードの置き換えを支援するデスクトップアプリです。既存の進行を編集しながら、普段は選ばない代理コードも試せることを目指しています。

## 主な機能

- **コード進行の編集**：セル単位で追加・削除。Root / Third / Fifth / Seventh / Tension をボタンで指定し、テンションは複数選択できます。
- **テンプレート挿入**：カノン・小室・王道・丸サ進行を選択位置に追加できます。入れるキーはメジャー（C〜B）とマイナー（Cm〜Bm）から選べます。マイナーは同じ主音の短調に置き換えます（例：Cm のカノン → Cm Gm Ab Eb Fm Cm Fm Gm）。選んだキーは次に開いたときも残ります。
- **置き換え候補の推薦**：選択したセルの上に3候補を表示し、クリックで反映。ルートの固定、モデルの切り替え、候補の再抽選に対応しています。
- **進行の管理**：タイトル・キー・タグ・概要とともにSQLiteへ保存し、一覧から再編集・削除できます。空白コードがある場合は保存を止め、画面内に警告を表示します。

## 推薦エンジン

コード名を直接分類する代わりに、選択位置に入る音を予測し、その音に合うコードを採点します。目的は元コードの復元に加え、前後につながる別のコードも候補に含めることです。

### 構成音の予測

例：`Dm7 | [MASK] | Cmaj7`

```text
コード列
  → rootと各構成音のペアを埋め込み、その和を1コードのベクトルにする
  → 双方向LSTM + 自己注意
  → 全結合層 + sigmoid
  → マスク位置の12音それぞれの確率
```

| 項目 | 実装 |
| --- | --- |
| 入力表現 | Root × Absolute Pitch。G7なら `(G,G), (G,B), (G,D), (G,F)` の学習可能な埋め込みを加算 |
| 系列モデル | 2層の双方向LSTM、出力256次元。各時刻の隠れ状態同士の内積で注意の重みを計算 |
| 出力 | 12次元の絶対ピッチクラス。各音を独立した確率として予測 |
| マスク | 対象コードを丸ごと隠し、元コードのルート・構成音をモデルに渡さない |
| 学習 | マスク位置のみの重み付きBCE。12移調と、epochごとのマスク位置変更を使用 |

1コードを系列の1時点として扱い、左右両方の文脈を参照します。

### 候補の採点と表示

1. **候補を生成**：ルート・3度・5度・7度・テンションの組み合わせから候補を作り、指定ルートでの絞り込みと、対象セル・両隣と同じコードの除外を行います。構成音が同じ候補は統合し、コード形状の出現頻度などで代表表記を選びます。
2. **候補を採点**：構成音の予測値の二乗和、音数のペナルティ、隣接コードへの半音接続、ルートを除いたコード形状の出現頻度を組み合わせます。
3. **同系統の偏りを調整**：ルートとThirdが同じグループについて、すでに選んだ数に応じて `0.5 × 選択済み数` を減点し、次の候補を選びます。元の採点値は保持します。
4. **3候補を表示**：選択順の上位3件を表示します。再抽選では、冒険度に応じて上位10〜100件へ対象範囲を広げます。

構成音の予測は学習モデル、半音接続や候補の選び方は明示的なルールとして実装しています。Pitch12の冒険度は再抽選の範囲に反映されます。

## 学習・評価

Chordonomicon由来のコード列を使用し、楽曲単位で学習・検証・テストに分割しています。full学習の元曲数は562,961曲で、12移調により6,755,532系列を扱います。系列長は最大256コードとし、バッチ内だけ長さを揃え、余白をLSTMの処理と損失計算から除外しています。

構成音の復元に加え、`Dm7 | [MASK] | Cmaj7` に対するG7・Db7・Bdim7など、明示した正解・代理コードの順位を確認しています。ChordSeqAI・ChordSense・Chords VSTとの比較実験では、外部モデルごとの候補一覧を基準に、双方が評価できたケースの順位を比較しています。学習・比較実験は、本体とは別の実験用ディレクトリで実施しています。

データの分割、評価指標、比較条件と注意点は [検証方法](VALIDATION.md) にまとめています。

使用した進行と、正解・代理コード・コピー候補は [評価テンプレート一覧](BENCHMARK_TEMPLATES.md) で確認できます。

## 技術構成

| 担当 | 使用技術 |
| --- | --- |
| 画面 | HTML / CSS / JavaScript |
| デスクトップ表示 | pywebview |
| API | Python / FastAPI / Uvicorn |
| 推薦モデル | PyTorch |
| 保存 | SQLite |

```text
main.py                         デスクトップ画面とAPIの起動
api.py                          保存・取得・更新・削除・推薦のAPI
database.py                     SQLiteへの保存処理
static/                         編集画面・一覧画面
chord_model/chord_grammar.py     コードの解析・候補生成
chord_model/pitch12_pair_bilstm.py  Pitch12の推論モデル
chord_model/recommender.py       候補の採点・選択、モデル切り替え
chord_model/artifacts/           モデル重み・設定・語彙・頻度情報
```

## 起動方法

Windows / PowerShellで、プロジェクトのルートディレクトリから実行します。

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -c "import database; database.init_db()"
.\.venv\Scripts\python.exe main.py
```

起動には `chord_model/artifacts/vocab.json` と `vocab_decoder.json`、Pitch12の推薦には次のファイルが必要です。

```text
chord_model/artifacts/pitch12_full_v1_epoch2/
  config.json
  best_model.pt
  token_counts_train.json
```

アプリはここに配置した重みを読み込みます。実験側の学習結果は自動反映されません。モデルの読み込み状態は `GET http://127.0.0.1:8000/recommend/models` で確認できます。Pitch12の重みを読み込めない場合は、構成音に基づくルール式の推薦へ切り替わります。

## 他の PC で使う（パッケージ）

アプリと VST を1つの zip にまとめ、Python を入れていない PC でも使えるようにします。

### 作る（自分の PC で）

1. [chordeley-vst の Actions](https://github.com/murderdog5/chordeley-vst/actions) の一番上の実行結果を開き、下の Artifacts から `Chordeley-Windows` をダウンロードする
2. プロジェクトのルートディレクトリで次を実行する（初回は部品のダウンロードで 10 分ほどかかる）

```powershell
.\make_package.bat
```

3. `dist\Chordeley-Package.zip` ができる
   - 中身：アプリ（`App\Chordeley\Chordeley.exe`。推薦モデルも入る）、VST、`install.bat`、`README.txt`
   - VST はダウンロードフォルダの一番新しい `Chordeley-Windows*.zip` を使う。別の場所なら `.\make_package.bat -VstZip （zip の場所）`
   - 推薦モデルは `chord_model/artifacts` から必要なファイルだけ入れる。ないモデルは黄色で「入れない」と表示され、他の PC では選べない
   - PyTorch は GPU なしの版を使う（どの PC でも動き、サイズも小さい）。作業用の Python は `build\package-venv` に別に作るので、いつもの `.venv` は変わらない

### 入れる（他の PC で）

1. zip をコピーして「すべて展開」
2. `install.bat` をダブルクリック →「はい」（管理者の許可）
3. デスクトップの「Chordeley」で起動する
   - アプリは `C:\Program Files\Chordeley` に入る
   - 保存した進行は `%APPDATA%\Chordeley\chordeley.db`（開発中の `python main.py` はこれまで通りルートの `chordeley.db`）
   - Studio One 連携は、その PC でも loopMIDI と外部デバイス「Chordeley Link」の設定が1回必要（zip の README.txt に手順）

## 現在の制約

- UIでは複数テンションを入力できますが、自動生成する推薦候補のテンションは最大1つです。
- スラッシュコードは推薦候補に含めません。
- 出力は音高クラス単位です。同一の構成音を持つコードの区別や、音域・実際のボイシングは評価しません。
