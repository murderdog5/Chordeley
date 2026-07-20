import numpy as np

data_dir = "./output"

X = np.load(f"{data_dir}/X.npy")
Y = np.load(f"{data_dir}/Y.npy")

N = len(X)

# --- シャッフル元の元インデックス作り ---
rng = np.random.default_rng(seed=42)
perm = rng.permutation(N)

# --- 90/5/5で区切りを計算 ---
n_train = int(N * 0.9)
n_val   = int(N * 0.05)

# --- インデックス抜き出し ---
"""
要素ndarray[インデックスのリスト]で、その順番に並んだリストが再生産できる
"""
train_idx  = perm[:n_train]
val_idx    = perm[n_train:n_train+n_val]
test_idx   = perm[n_train+n_val:]

# --- 抜き出したインデックスで行を並び替える ---
X_train, Y_train = X[train_idx], Y[train_idx]
X_val, Y_val     = X[val_idx], Y[val_idx]
X_test, Y_test   = X[test_idx], Y[test_idx]

print("train:", X_train.shape)
print("val:  ", X_val.shape)
print("test: ", X_test.shape)


# --- 保存 ---
np.save(f"{data_dir}/X_train.npy", X_train)
np.save(f"{data_dir}/Y_train.npy", Y_train)
np.save(f"{data_dir}/X_val.npy",   X_val)
np.save(f"{data_dir}/Y_val.npy",   Y_val)
np.save(f"{data_dir}/X_test.npy",  X_test)
np.save(f"{data_dir}/Y_test.npy",  Y_test)
print("保存完了: train/val/test")