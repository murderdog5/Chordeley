import json
import numpy as np

"""
正解データづくり
コードを固定長、IDに変換し、入力Xと出力Yに変換する
XとYは一つずつずらしたコード
X.npy→
Y.npy→

2026/07/20 追記：なんかGPT2LMHeadModelは、labelsを受け取るとモデル内部で次トークン予測用に1位置ずらすらしい。
"""

#json読み込み
data_dir = "./output"
with open(f"{data_dir}/songs.json",encoding="utf-8") as f:
    songs = json.load(f)
with open(f"{data_dir}/vocab.json",encoding="utf-8") as f:
    token_to_id = json.load(f)

PAD_ID   = token_to_id["<pad>"]
START_ID = token_to_id["<start>"]
UNK_ID   = token_to_id["<unk>"]
END_ID   = token_to_id["<end>"]
SEQ_LEN  = 128

# --- encode:曲のコード列をIDに変換 ---
# 辞書アイテムは[]で引いてもいいが、ここではリストにないコードが来る可能性を考慮して、.get(キー、なければ返す値)でとる
def encode(song):
    ids = [START_ID]
    for chord in song:
        ids.append(token_to_id.get(chord, UNK_ID))
    ids.append(END_ID) # 最後にendトークンIDをを追加
    return ids

# --- pack:固定長に変換・パディング ---
def pack(ids):
  # 超えている場合。必要なのはendを加えて系列長+1なので、系列長以上あるやつを分割。
  # 129の長さがあるものならすでに最後にendidがあるのでよし。
  if len(ids) > SEQ_LEN + 1:
      ids = ids[:SEQ_LEN]
      ids.append(END_ID)
  # 未満の場合padを入れて隙間を埋めて系列長にそろえる。
  if len(ids) < SEQ_LEN + 1:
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