"""
model
→ 学習済みGPT-2モデル

chords
→ ユーザーが入力したコード進行
   例：["C", "G", "Am"]

top_k
→ 何件の推薦を返すか
   初期値は5件

allow_end
→ <end>を推薦候補に含めるか
   初期値はFalse
"""

def recommend_next_chords(model,chords,top_k=5,allow_end=False):
    # 評価モッデス
    model.eval()

    # 先頭にスタートのIDを入れる...いる？
    # 最初という情報を入れてしまうのは本意ではないかも、学習の要件を考える
    ids = [START_ID]
    # 置き換える、なければ<unk>に。
    for chord in chords:
        chord_id = token_to_id.get(chord,token_to_id["<unk>"])
        ids.append(chord_id)

    # 最大系列長を超えた場合、古いやつからstartを残して消してく。
    if len(ids) > SEQ_LEN:
        ids = [START_ID] + ids[-(SEQ_LEN - 1):]
    # 入力系列をtensorに
    input_ids = torch.tensor([ids],dtype=torch.long,device=device)
    # 入力のattention_maskを作る
    # padをしていないため、全部1
    # やっぱりstartとかendとかの関係学んじゃってるよね～これ
    attention_mask = torch.ones_like(input_ids)
    
    # いつもの
    with torch.no_grad():
        out = model(input_ids=input_ids,attention_mask=attention_mask)

    # 最後に入力したコードの次を予測した値
    """
    out.logits[0, -1]の意味は、
    
    0 → バッチ内の最初の系列
    -1→ 最後の入力位置
    """
    next_logits = out.logits[0, -1].clone()

    # コードではない特殊トークンを候補から外す
    blocked_ids = [PAD_ID,START_ID,token_to_id["<unk>"]]
    
    # endを予測するか→基本しない方向で
    if not allow_end:
        blocked_ids.append(END_ID)
    # 予測しないトークンの値を-∞に
    next_logits[blocked_ids] = -float("inf")
    # 確率変換
    probabilities = torch.softmax(next_logits,dim=-1)
    # torch.topk()は2つ、値とインデックスを返す
    top_probs, top_ids = torch.topk(probabilities,k=top_k)

    recommendations = []
    # 格納
    for token_id, probability in zip(top_ids.tolist(),top_probs.tolist()):
        recommendations.append((id_to_token[str(token_id)], probability))

    return recommendations