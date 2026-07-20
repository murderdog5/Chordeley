import numpy as np
import torch
from torch.utils.data import TensorDataset, DataLoader
from transformers import GPT2Config, GPT2LMHeadModel

"""
モデルの学習を、するぞ！
"""

data_dir   = "./output"
PAD_ID     = 0
SEQ_LEN    = 128

VOCAB_SIZE = len(token_to_id)

PAD_ID   = token_to_id["<pad>"]
START_ID = token_to_id["<start>"]
END_ID   = token_to_id["<end>"]

device = "cuda" if torch.cuda.is_available() else "cpu"
print("device:",device)

# --- データの読み込み関数 ---
"""
共有個所があるのでnameでtrain,val,testを指定可能にする
X、およびYは
X→各行（？）が1楽曲の、コード列を固定長＋コードIDに変換したデータ系列
Y→それを一個ずらしたもの

2026/07/20 追記：Yは不要になった。
"""
def load_split(name):
  # ファイル読み込み
  X = np.load(f"{data_dir}/X_{name}.npy")

  # Xはnumpy配列なのでtensorに変換
  # dtype=torch.longは整数らしい、GPT2は整数を欲するので
  X = torch.tensor(X, dtype=torch.long)

  # <PAD>の位置インデックス。.longはお察しの通り、整数になるので[<PAD>,F,G,C]は[0,1,1,1]になる。
  # <PAD>をトークンとして扱わないようにする？ここら辺は数式的に理解したい。
  # どうやらattentionさせないためらしい。
  attn = (X != PAD_ID).long()

  # クローン生成し、padの位置を-100にする Q.なんで？ A.padは予測しなくてもいい。transformerではIDが-100の位置の値は損失計算がされない。
  labels = X.clone()
  labels[X == PAD_ID] = -100
  return TensorDataset(X, attn ,labels)

# --- DataLoader ---
"""
DataLoaderとはTensorDatasetからデータを取り出す際に、
- 一度に何曲取り出すか
- 取り出す順番をシャッフルするか
などを管理する仕組み。

shuffle はよくわからないけどepochごとにforループで読まれるたびにバッチの中身を混ぜるらしい。
"""
BATCH_SIZE = 64

train_dataset = load_split("train")
val_dataset   = load_split("val")
test_dataset  = load_split("test")

train_loader = DataLoader(
    train_dataset,
    batch_size = BATCH_SIZE,
    shuffle = True
)

val_loader = DataLoader(
    val_dataset,
    batch_size=BATCH_SIZE,
    shuffle=False
)

test_loader = DataLoader(
    test_dataset,
    batch_size=BATCH_SIZE,
    shuffle=False
)

print("train batch数:", len(train_loader))
print("val batch数:  ", len(val_loader))
print("test batch数: ", len(test_loader))

# --- モデル定義（設定編） ---
config = GPT2Config(
    vocab_size = VOCAB_SIZE, # 総トークン数
    n_positions = SEQ_LEN,   # モデルの最大位置数、系列長？
    n_ctx = SEQ_LEN,         # これもモデルの最大位置数、系列長？文脈長？
    n_embd = 256,            # 各トークンを何次元の埋め込みにするか
    n_layer = 6,             # Transfomer層を何層重ねるか
    n_head = 8,              # マルチヘッドの、ヘッドの数
    bos_token_id=START_ID,
    eos_token_id=END_ID,
    pad_token_id=PAD_ID,
)

# --- モデル定義（本体編） ---
# モデルインスタンス作成
# 未学習モデルに設定と働く場所を指定する
model = GPT2LMHeadModel(config).to(device)
print("パラメータ数:", sum(p.numel() for p in model.parameters()) / 1e6, "M") # パラメータ数

# 最適化の仕方。AdamWってのがあるらしい。あ、こ深で見たかも
# 更新対象、学習率、重み減算？をする。
optimizer = torch.optim.AdamW(model.parameters(), lr=3e-4, weight_decay=0.01)

EPOCHS = 3               # エポック数
best_val = float("inf")  # 損失？の初期値

# --- 学習 ---
for epoch in range(EPOCHS):
    model.train() # modelをtrainモードに
    total = 0.0   # 損失記録用の変数

    # 各バッチを取り出す。x、およびほかの引数は[BATCH_SIZE,系列長]の二次元テンソル
    for step, (x, attn, labels) in enumerate(train_loader):
        x, attn, labels = x.to(device), attn.to(device), labels.to(device) #GPUへ
        optimizer.zero_grad() # 勾配は加算されていくのでいったんリセット
        # モデルへの入力。楽曲id、アテンションマスク（padのインデックス）、ラベル（予測対象？）
        # outにはout.logitsにsoftmaxされる前の各トークンの予測値、out.lossにその入力の交差エントロピーがもらえる。
        out = model(input_ids=x, attention_mask=attn, labels=labels)
        loss = out.loss
        loss.backward() # 今回の損失の勾配計算
        torch.nn.utils.clip_grad_norm_(model.parameters(), 1.0) # 勾配クリッピング
        optimizer.step() # 更新式でパラメータ更新
        total += loss.item() # .itemでlossの0次元テンソルをpython形式のなにがしに変換

        # 500ステップごとにログ出力
        if step % 500 == 0:
            print(f"epoch {epoch} step {step}/{len(train_loader)} loss {loss.item():.4f}")
    # 各エポックのバッチ平均ロス出力
    print(f"epoch {epoch} train loss: {total/len(train_loader):.4f}")

# --- 検証 ---
    model.eval()  # モデルを評価モードに切り替え、なんか、基本的にはドロップアウトの話らしいが...
    vtotal = 0.0  # validationの各バッチのロスの合計
    with torch.no_grad(): # 微分の勾配計算を停止？withをそもそもよくわかっていない
        # 評価データをvalデータの各バッチで試して足すよ
        for x, attn, labels in val_loader:
            x, attn, labels = x.to(device), attn.to(device), labels.to(device)
            vtotal += model(input_ids=x, attention_mask=attn, labels=labels).loss.item()
    
    # 評価データにおける損失平均
    val_loss = vtotal / len(val_loader)

    # 現在のエポックにおける最終的なvalデータの損失平均
    # preplexityは、なんだ？
    #「モデルが平均的に何個程度の候補の間で迷っているか」に近い指標らしいが
    print(f"epoch {epoch} val loss: {val_loss:.4f}  perplexity: {np.exp(val_loss):.2f}")

    # もし今回の評価データの損失平均がbestな場合、値を更新して
    if val_loss < best_val:
        best_val = val_loss
        model.save_pretrained(f"{data_dir}/best_model")
        print("ベスト更新・保存")