r"""
DAWが「トラック名」「イベント名」をどこから付けるかを調べるための試験用ファイルを作る。

使い方（Chordeleyフォルダで実行）:
    .\.venv\Scripts\python.exe tools\midi_name_test.py

ダウンロードフォルダに次の3つができる。中身はどれも C → G → Am → F の4小節。
  テストA_UTF-8.mid      … ファイル内のトラック名「進行名テスト」をUTF-8で記録
  テストB_Shift-JIS.mid  … 同じ名前をShift-JIS（cp932）で記録
  テストC_名前なし.mid    … ファイル内にトラック名を書かない

それぞれをDAWの空いている所へドラッグし、付いた名前を比べる。
  「進行名テスト」になった → その文字コードのトラック名が使われている
  「テストC_名前なし」になった → 名前がないときはファイル名が使われている
  文字化けした → その文字コードは読めない
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from midi_export import progression_to_midi  # noqa: E402

TITLE = "進行名テスト"
CHORDS = [
    {"root": "C", "third": "maj", "fifth": "perfect", "seventh": "none", "tensions": []},
    {"root": "G", "third": "maj", "fifth": "perfect", "seventh": "none", "tensions": []},
    {"root": "A", "third": "min", "fifth": "perfect", "seventh": "none", "tensions": []},
    {"root": "F", "third": "maj", "fifth": "perfect", "seventh": "none", "tensions": []},
]

folder = Path.home() / "Downloads"
folder.mkdir(parents=True, exist_ok=True)

for filename, encoding in [
    ("テストA_UTF-8.mid", "utf-8"),
    ("テストB_Shift-JIS.mid", "cp932"),
    ("テストC_名前なし.mid", None),
]:
    path = folder / filename
    path.write_bytes(progression_to_midi(CHORDS, TITLE, name_encoding=encoding))
    print("作成:", path)
