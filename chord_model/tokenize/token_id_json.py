from datasets import load_dataset
import re
import collections
import json
import os

"""
最初の基本的なjsonを作るファイル

songs.json　　　　　→楽曲ごとのコード進行
vocab.json　　　　　→コードとトークン番号のキー
vocab_decoder.json →キーとコードの対応
"""

# --- データの読み込み・リスト化 ---

# result:(list[list])コード列のリスト内包リスト
ds = load_dataset("ailsntua/Chordonomicon")
df = ds["train"].to_pandas()

result = []
for row in df["chords"]:
    chord_list_for_row = []
    for chord in row.split():
        if not re.fullmatch("<.*?>",chord):
            chord_list_for_row.append(chord)
    if len(chord_list_for_row) < 4:
        continue
    else:
        result.append(chord_list_for_row)

print("曲数:", len(result))

# --- ユニークコードのリストアップとカウント ---

# counter:(辞書？)コードの出現回数カウント
# collections.Counter()で実質的にユニークをリストアップしている
counter = collections.Counter()
for song in result:
    counter.update(song)

print("ユニークコード数:", len(counter))
print("最頻トップ5:", counter.most_common(5))

# --- トークンのID化 ---

# token_to_id:({token:id})各トークンの対応ID番号

special_tokens = ["<pad>", "<start>", "<unk>", "<end>"]

token_to_id = {}
for tok in special_tokens:
    token_to_id[tok] = len(token_to_id)

for chord, count in counter.most_common():
    token_to_id[chord] = len(token_to_id)

# id_to_token:({id:token})逆
id_to_token = {i: tok for tok, i in token_to_id.items()}

print("語彙サイズ:", len(token_to_id))

output_dir = r"./output"
os.makedirs(f"{output_dir}",exist_ok=True)
with open(f"{output_dir}/songs.json", "w", encoding="utf-8") as f:
    json.dump(result, f)

with open(f"{output_dir}/vocab.json", "w", encoding="utf-8") as f:
    json.dump(token_to_id, f, ensure_ascii=False)

with open(f"{output_dir}/vocab_decoder.json", "w", encoding="utf-8") as f:
    json.dump(id_to_token, f, ensure_ascii=False)

with open(f"{output_dir}/token_counts.json", "w", encoding="utf-8") as f:
    json.dump(dict(counter), f, ensure_ascii=False)

print("保存完了: songs.json / vocab.json / vocab_decoder.json / token_counts.json")
