import json
import numpy as np

data_dir = "./chord_model/tokenize/output"
with open(f"{data_dir}/songs.json",encoding="utf-8") as f:
    songs = json.load(f)
with open(f"{data_dir}/vocab.json",encoding="utf-8") as f:
    token_to_id = json.load(f)

PAD_ID = token_to_id["<pad>"]
START_ID = token_to_id["<start>"]
UNK_ID = token_to_id["<unk>"]
SEQ_LEN = 128

# --- encode:曲のコード列をIDに変換 ---
# 辞書アイテムは[]で引いてもいいが、ここではリストにないコードが来る可能性を考慮して、.get(キー、なければ返す値)でとる
def encode(song):
    ids = [START_ID]
    for chord in song:
        ids.append(token_to_id.get(chord, UNK_ID))
    return ids

# --- pack:固定長に変換・パディング ---
def pack(ids):
    # 超える分を切り捨て
    ids = ids[:SEQ_LEN+1]
    # 短い曲はpadで埋める
    if len(ids) < SEQ_LEN+1:
        ids = ids + [PAD_ID] * (SEQ_LEN + 1 - len(ids))
    return ids

# --- 全曲をX,Yに変換 ---
# --- 入力と、同じ位置に正解（次コード）があるセットを構築する---
N = len(songs)
X = np.zeros((N,SEQ_LEN),dtype=np.int32)
Y = np.zeros((N,SEQ_LEN),dtype=np.int32)

for i, song in enumerate(songs):
    ids = pack(encode(song))
    X[i] = ids[:-1]
    Y[i] = ids[1:]

np.save(f"{data_dir}/X.npy", X)
np.save(f"{data_dir}/Y.npy", Y)
print("保存完了: X.npy / Y.npy")