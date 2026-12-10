# -*- mode: python ; coding: utf-8 -*-
# PyInstaller の設計図：Chordeley アプリを、Python を入れていない PC でも動く Chordeley.exe（フォルダ一式）にまとめる
# make_package.ps1 から呼ばれる。推薦モデルは、環境変数 CHORDELEY_MODELS_DIR のフォルダ（必要な物だけ集めたもの）を入れる
import os

from PyInstaller.utils.hooks import collect_submodules, copy_metadata

root = os.path.abspath(os.path.join(SPECPATH, "..", ".."))
models_dir = os.environ.get("CHORDELEY_MODELS_DIR", "")

# 画面のファイルと推薦モデル（exe の中では chord_model\artifacts に置く。recommender.py がそこを読む）
datas = [(os.path.join(root, "static"), "static")]
if models_dir:
    datas.append((models_dir, os.path.join("chord_model", "artifacts")))

# transformers は使うときに部品を読み込む作りなので、GPT-2 の部品を明示して入れる
hiddenimports = collect_submodules("transformers.models.gpt2")

# transformers は起動時に、他の部品の版（バージョン）を調べる。その情報も入れる
for name in ("transformers", "tokenizers", "huggingface_hub", "safetensors", "torch", "numpy",
             "tqdm", "regex", "requests", "packaging", "filelock", "PyYAML"):
    try:
        datas += copy_metadata(name)
    except Exception:
        pass

a = Analysis(
    [os.path.join(root, "main.py")],
    pathex=[root],
    datas=datas,
    hiddenimports=hiddenimports,
    excludes=["tkinter"],
)
pyz = PYZ(a.pure)
exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="Chordeley",
    console=False,   # 黒い画面（コンソール）を出さない
    upx=False,
)
coll = COLLECT(exe, a.binaries, a.datas, name="Chordeley", upx=False)
