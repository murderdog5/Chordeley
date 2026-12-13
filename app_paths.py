"""
ファイルの置き場所をまとめる。

- 開発中（python main.py）：画面のファイルはこのフォルダ（例：C:\\Users\\netan\\Chordeley\\static）、
  保存した進行は今いるフォルダの chordeley.db（これまでと同じ）
- まとめたアプリ（Chordeley.exe）：画面のファイルは exe と一緒のフォルダ、
  保存した進行と記録は %APPDATA%\\Chordeley（例：C:\\Users\\netan\\AppData\\Roaming\\Chordeley）
  ※ C:\\Program Files には書き込めないので、データはユーザーごとのフォルダに置く
"""
import os
import sys
from pathlib import Path

# Chordeley.exe として動いているか（PyInstaller でまとめると sys.frozen が付く）
FROZEN = getattr(sys, "frozen", False)


def resource_dir():
    """画面のファイル（static）や推薦モデルがあるフォルダ"""
    if FROZEN:
        return Path(getattr(sys, "_MEIPASS", Path(sys.executable).parent))
    return Path(__file__).resolve().parent


def data_dir():
    """保存した進行や記録を書くフォルダ（なければ作る）"""
    if FROZEN:
        folder = Path(os.environ.get("APPDATA") or Path.home()) / "Chordeley"
    else:
        folder = Path.cwd()
    folder.mkdir(parents=True, exist_ok=True)
    return folder
