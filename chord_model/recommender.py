"""
つくったモデルを使っておすすめコードを返す関数reccomend_next_chords
"""
import json
from pathlib import Path

import torch
from transformers import GPT2LMHeadModel

# reccomender.pyが入っているファイル
# __file__は実行ファイル→Path(でオブジェクトに変更).resolveで絶対パス、.parentで入っているディレクトリ
CHORD_MODEL_DIR = Path(__file__).resolve().parent

# モデルと語彙の保存場所
ARTIFACTS_DIR = f"{CHORD_MODEL_DIR}/artifacts"
MODEL_DIR = f"{ARTIFACTS_DIR}/best_model"



# コード名 → id
with open(f"{ARTIFACTS_DIR}/vocab.json", encoding="utf-8") as file:
    token_to_id = json.load(file)

# id → コード名
with open(f"{ARTIFACTS_DIR}/vocab_decoder.json", encoding="utf-8") as file:
    id_to_token = json.load(file)

PAD_ID = token_to_id["<pad>"]
START_ID = token_to_id["<start>"]
UNK_ID = token_to_id["<unk>"]
END_ID = token_to_id["<end>"]

SEQ_LEN = 128

# GPUが使える場合はGPU、なければCPUを使う
device = torch.device("cuda" if torch.cuda.is_available() else "cpu")

# 学習済みモデルを読み込む
model = GPT2LMHeadModel.from_pretrained(str(MODEL_DIR),local_files_only=True)

# いつもの
model.to(device)
model.eval()

def recommend_next_chords(chords, top_k=5):
    """
    入力から推薦コードをk個返す。
    """

    ids = [START_ID]

    # コード名をIDに変換
    for chord in chords:
        chord_id = token_to_id.get(chord,UNK_ID)
        ids.append(chord_id)


    # 最大系列長への加工（後ろから127?）
    if len(ids) > SEQ_LEN:
        ids = [START_ID] + ids[-(SEQ_LEN - 1):]


    # モデルへ渡せる形への変更
    input_ids = torch.tensor([ids],dtype=torch.long,device=device)

    # アテンションマスク（今回はすべて""）
    attention_mask = torch.ones_like(input_ids)
    # 次のコードを予測する
    with torch.inference_mode():
        output = model(input_ids=input_ids,attention_mask=attention_mask)

    # logitsを取り出す
    next_logits = output.logits[0, -1].clone()

    # 特殊トークンを候補から除外（値を-∞）する
    blocked_ids = [PAD_ID,START_ID,UNK_ID,END_ID]
    next_logits[blocked_ids] = -float("inf")

    # 予測値を確率へ変換する
    probabilities = torch.softmax(next_logits,dim=-1)

    # 確率が高い候補を取得する
    top_probabilities, top_ids = torch.topk(probabilities,k=top_k)

    # タプル？の？リストを作って返す
    recommendations = []

    for token_id, probability in zip(top_ids.tolist(),top_probabilities.tolist()):
        recommendations.append({"chord": id_to_token[str(token_id)],"probability": probability})
    return recommendations


# このファイルを直接実行した場合だけ行うテスト
if __name__ == "__main__":
    test_progression = ["C", "G", "Amin", "F"]

    result = recommend_next_chords(test_progression,top_k=5)

    print(result)