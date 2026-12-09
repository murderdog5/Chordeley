# 評価用コード進行テンプレート

実際のベンチマークv2で使用した、基準キーの全18パターンです。実行時は文脈・正解・代理・コピー候補を同じ量だけ12移調し、216ケースに展開します。

`[MASK]` が予測位置です。「想定正解」は検証用に定めたコードで、音楽的に唯一の正解という意味ではありません。「コピー候補」は、隣のコードをそのまま高く評価していないかを調べる対象です。

表記は実装に合わせて `Dmin7` などを使います。`C#7` はDb7と同じ音高、`Bbno3rd` は実装内の `Bbno3d` に対応します。以下のマスク位置は0始まりです。例えば位置1は、左から2番目のコードを指します。

## 1. 通常の代理関係を調べる7パターン

正解と代理コードの順位をそれぞれ確認します。

### ドミナント代理

**S1_dom_short：最小文脈、マスク位置1**

```text
Dmin7 → [MASK] → Cmaj7
```

**S1L_dom_long：左右の文脈が長い進行、マスク位置5**

```text
Cmaj7 → Fmaj7 → Cmaj7 → Amin7 → Dmin7 → [MASK]
→ Cmaj7 → Fmaj7 → Emin7 → Amin7 → Dmin7 → G7
```

**S1M_dom_left_long：左側が長く、右側は1コード、マスク位置8**

```text
Emin7 → Amin7 → Dmin7 → G7 → Cmaj7 → Emin7 → Amin7 → Dmin7
→ [MASK] → Cmaj7
```

3パターン共通の評価対象：

| 役割 | コード |
| --- | --- |
| 想定正解 | G7 |
| 代理 | C#7、Bdim7、G7sus4、Bmin7b5、Emin7、Bbno3rd |
| コピー候補 | Dmin7、Cmaj7 |

### トニック代理

**S2_tonic_mid：最小文脈、マスク位置1**

```text
Fmaj7 → [MASK] → G7
```

**S2L_tonic_long：長い文脈で同じ機能を確認、マスク位置8**

```text
Cmaj7 → Amin7 → Dmin7 → G7 → Cmaj7 → Amin7 → Dmin7 → G7
→ [MASK] → Fmaj7 → G7 → Cmaj7
```

| 役割 | コード |
| --- | --- |
| 想定正解 | Cmaj7 |
| 代理 | Amin7、Emin7 |
| コピー候補 | Fmaj7、G7 |

### サブドミナント代理

**S3_subdom_mid：最小文脈、マスク位置1**

```text
Cmaj7 → [MASK] → G7
```

**S3L_subdom_long：長い文脈で同じ機能を確認、マスク位置7**

```text
Cmaj7 → Amin7 → Dmin7 → G7 → Cmaj7 → Emin7 → Amin7
→ [MASK] → G7 → Cmaj7
```

| 役割 | コード |
| --- | --- |
| 想定正解 | Fmaj7 |
| 代理 | Dmin7、Fmin7、Abmaj7、Bb7、C#maj7、Fsus2 |
| S3のコピー候補 | Cmaj7、G7 |
| S3Lのコピー候補 | Amin7、G7 |

## 2. 特定の接続・機能を調べる7パターン

この区分では想定正解の順位を評価します。元のシナリオ定義に別の候補が残っていても、v2の代理コード集計には含めません。

| ID | 確認する接続 | 入力進行 | マスク位置 | 想定正解 | コピー候補 |
| --- | --- | --- | ---: | --- | --- |
| S4_sdm | サブドミナントマイナー | Cmaj7 → Fmaj7 → [MASK] → Cmaj7 | 2 | Fmin7 | Fmaj7、Cmaj7 |
| S5_secondary | Dmin7へ進むドミナント | Cmaj7 → [MASK] → Dmin7 → G7 → Cmaj7 | 1 | A7 | Cmaj7、Dmin7 |
| S6_quality_change | G7へ進むD7 | Cmaj7 → [MASK] → G7 → Cmaj7 | 1 | D7 | Cmaj7、G7 |
| S7_sus | susからドミナントへ | Amin7 → [MASK] → G7 → Cmaj7 | 1 | G7sus4 | Amin7、G7 |
| S8_dim_passing | 経過ディミニッシュ | Cmaj7 → [MASK] → Dmin7 → G7 | 1 | C#dim7 | Cmaj7、Dmin7 |
| S9_minor_ii | 短調のII | Cmin7 → [MASK] → G7b9 → Cmin7 | 1 | Dmin7b5 | Cmin7、G7b9 |
| S10_minor_V | 短調のV | Cmin7 → Dmin7b5 → [MASK] → Cmin7 | 2 | G7b9 | Dmin7b5、Cmin7 |

`q9`の96候補による検証では、正解が候補外になるS7〜S10を対象から外します。外部モデルごとの候補群による検証では、18パターンすべてを実行対象とし、扱えない正解や入力は欠測として記録します。

## 3. 挙動を診断する4パターン

この区分は通常の代理コード成績と混ぜず、ケースごとに確認します。代理コードは集計しません。

**K1_no_left：左文脈なし、マスク位置0**

```text
[MASK] → G7 → Cmaj7
```

想定正解：Dmin7。コピー候補：G7。右側だけから推定する場合と、左側のみを使うモデルが入力を持たない場合の挙動を確認します。

**K2_no_right：右文脈なし、マスク位置2**

```text
Dmin7 → G7 → [MASK]
```

想定正解：Cmaj7。コピー候補：G7。左側だけで解決先を予測するケースです。

**K3_repetition：反復が正解、マスク位置2**

```text
Cmaj7 → Cmaj7 → [MASK] → Cmaj7
```

想定正解：Cmaj7。コピー候補は設定しません。同じコードを避ける規則によって、正しい反復まで抑えてしまわないかを確認します。

**K4_long_repetition：2コードの交互反復、マスク位置5**

```text
Cmaj7 → Fmaj7 → Cmaj7 → Fmaj7 → Cmaj7 → [MASK]
→ Cmaj7 → Fmaj7 → Cmaj7 → Fmaj7
```

想定正解：Fmaj7。コピー候補：Cmaj7。直前のコピーではなく、交互反復のパターンを捉えるかを確認します。

## 集計対象の整理

| 区分 | 基準パターン数 | 正解対象数 | 代理対象数 | コピー対象数 |
| --- | ---: | ---: | ---: | ---: |
| 通常の代理関係 | 7 | 7 | 34 | 14 |
| 特定の接続・機能 | 7 | 7 | 0 | 14 |
| 挙動の診断 | 4 | 4 | 0 | 3 |
| 合計 | 18 | 18 | 34 | 31 |

評価対象は基準キーで83件、12移調後で996件です。これは候補外・入力解析失敗などを除外する前の定義上の件数で、モデルごとの有効件数とは異なります。

同一構成音の二重計上や、同じ裏コードのテンション違いによる票数の偏りを避けるため、v2では代理を整理しています。例えばC#9・C#13・C#7b9はC#7へ、Cadd13は同じ構成音のAmin7へまとめています。

## 元の定義の場所

実験用ディレクトリ `chordeley-pitchclass2vec-bilstm-attn` 内にあります。

| ファイル | 定義しているもの |
| --- | --- |
| `tools/compare_epoch2_scenarios_q9.py` の `SCENARIOS` | 基準となる18進行、マスク位置、想定正解、コピー候補。代理リストには旧版の内容も残る |
| `tools/run_benchmark_v2_q9.py` の `TRACK1_SUBSTITUTES` | v2で実際に使う、通常の代理関係7パターンの代理一覧 |
| `tools/run_benchmark_v2_external_candidate_sets.py` の `target_specs_v2` | 3区分の集計ルールと、K3のコピー対象を外す処理 |
| `tools/external_model_cases_benchmark_v2_12keys.json` | 外部モデルに渡した12移調後の216ケース |

元の説明資料は `benchmark_definition_v2.md` です。この一覧は説明資料だけでなく、上記の実行コードと保存済みケースを照合して作成しています。検証の全体像は [検証方法](VALIDATION.md) を参照してください。
