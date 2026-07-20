"""
精度の検証
"""

# model  → 学習済みモデル
# loader → test_loader系の評価データ
# ks     → 上位何件までを評価するか
def evaluate_topk(model, loader, ks=(1, 5, 10)):
    model.eval() # 評価モードへの切り替え
  
    max_k = max(ks)              # 最大？
    correct = {k: 0 for k in ks} # top kで当たった回数を格納
    total = 0                    # 評価対象の総数

    # 通常の次コード推薦では特殊トークンを候補から外す
    blocked_ids = [
        PAD_ID,
        START_ID,
        token_to_id["<unk>"],
        END_ID
    ]
    # いつもの
    with torch.no_grad():
        for x, attn, labels in loader:
            x, attn, labels = x.to(device), attn.to(device), labels.to(device)
            # 今回は labels を渡していないので、lossは計算しません
            out = model(input_ids=x,attention_mask=attm)

            logits = out.logits[:, :-1, :].clone() # out.logitsには[バッチ数, 系列長, 語彙数]という形で各トークンの次に来るトークンの予想確率が格納されている
            targets = labels[:, 1:]                # ひとつずらした正解ラベルを記録する         

            valid = (targets != -100) & (targets != END_ID) # valid[64,127]PADとENDは今回の「次コード精度」では評価しない

            logits[:, :, blocked_ids] = -float("inf") # 特殊トークンを推薦候補から除外
          
            top_ids = logits.topk(max_k, dim=-1).indices # 語彙軸でtopk個を取得　.indicesで、インデックスを取得する。

            matches = top_ids == targets.unsqueeze(-1) # 要はtopidsの中から一致する場合にTrueを返すようにするって感じ。
            # ↑なんか基本的には比較は全権同時にやってくれるんだけど、そのためには軸が右揃えで一致しなきゃだめらしい。
            
            # matchesは、64×127×10の、各トークンの予測と一致のbool配列
            for k in ks:
                hit = matches[:, :, :k].any(dim=-1)       # hitは[64,127]のTrueかFalse dim = -1は最後の軸、という意味。ここでは最後のkこの候補について、って感じ。
                correct[k] += (hit & valid).sum().item()  # 予測成功かつ、予測対象が有効なものの分足し合わせる

            total += valid.sum().item() # 有効なものだけの合計

    return {k: correct[k] / total for k in ks} # 各kの正解率


topk_result = evaluate_topk(best_model,test_loader,ks=(1, 5, 10))

for k, accuracy in topk_result.items():
    print(f"Top-{k} accuracy: {accuracy:.4%}")