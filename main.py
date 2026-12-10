import os
import sys
import tempfile
import threading
from pathlib import Path

from app_paths import data_dir, resource_dir

# Chordeley.exe（画面だけのアプリ）では、文字を書き出す先（コンソール）がない。
# そのままだと uvicorn（API を動かす部品）が起動時に止まるので、%APPDATA%\Chordeley\chordeley.log に書く
if sys.stdout is None or sys.stderr is None:
    _log_file = open(data_dir() / "chordeley.log", "a", encoding="utf-8", buffering=1)
    sys.stdout = sys.stdout or _log_file
    sys.stderr = sys.stderr or _log_file

import webview
import uvicorn
from api import app
from midi_export import progression_to_midi, safe_filename


def run_api():
    uvicorn.run(app, host="127.0.0.1", port=8000)


# ===== MIDIのドラッグ（Windows専用） =====
"""
画面の「MIDI」欄をドラッグし始めると、JavaScriptから start_midi_drag が呼ばれる。
1. .mid を一時フォルダに書き出す
2. Windowsのドラッグ機能（WinFormsのDoDragDrop）で、そのファイルを持ち上げる
   → エクスプローラーからファイルをドラッグしたときと同じ形でDAWへ渡る
"""
MIDI_TEMP_DIR = Path(tempfile.gettempdir()) / "Chordeley-midi"


def write_temp_midi(payload):
    MIDI_TEMP_DIR.mkdir(parents=True, exist_ok=True)
    title = payload.get("title", "")
    midi_bytes = progression_to_midi(payload.get("chords", []), title,
                                     voicing=payload.get("voicing", "stack"), bass=bool(payload.get("bass")),
                                     register=payload.get("register"))
    path = MIDI_TEMP_DIR / f"{safe_filename(title)}.mid"

    try:
        path.write_bytes(midi_bytes)
    except PermissionError:
        # DAWが前回のファイルを開いたままのときは、別フォルダに書く
        path = Path(tempfile.mkdtemp(dir=MIDI_TEMP_DIR)) / path.name
        path.write_bytes(midi_bytes)

    return path


def native_file_drag(window, path):
    """ファイルを1つ持ち上げて、ドロップされるまで待つ。ドロップされたらTrue。"""
    import clr

    clr.AddReference("System")
    clr.AddReference("System.Windows.Forms")
    from System import Action
    from System.Collections.Specialized import StringCollection
    from System.Windows.Forms import DataObject, DragDropEffects

    form = getattr(window, "native", None)
    if form is None:
        from webview.platforms.winforms import BrowserView
        form = BrowserView.instances[window.uid]

    result = {"dropped": False}

    def run():
        files = StringCollection()
        files.Add(str(path))
        data = DataObject()
        data.SetFileDropList(files)
        effect = form.DoDragDrop(data, DragDropEffects.Copy)
        # Python では None が予約語のため、getattr で取り出す
        result["dropped"] = effect != getattr(DragDropEffects, "None")

    # ドラッグは画面を動かしているスレッドで行う必要があるため、そこへ依頼する
    form.Invoke(Action(run))
    return result["dropped"]


class Api:
    """JavaScriptから window.pywebview.api.〇〇() で呼べる関数"""

    def __init__(self):
        # 先頭が _ の名前はJavaScript側に公開されない
        self._window = None

    def start_midi_drag(self, payload):
        if sys.platform != "win32":
            return {"ok": False, "reason": "Windows以外では未対応です"}

        try:
            path = write_temp_midi(payload or {})
            dropped = native_file_drag(self._window, path)
            return {"ok": True, "dropped": dropped, "path": str(path)}
        except Exception as error:  # 失敗理由を画面に出す
            return {"ok": False, "reason": f"{type(error).__name__}: {error}"}


t = threading.Thread(target=run_api, daemon=True)
t.start()

# 画面のファイル。Chordeley.exe では exe と一緒のフォルダにある
# as_uri() は「file:///C:/…」の形にし、日本語やスペースを含むフォルダ名でも開けるようにする
html_path = resource_dir() / "static" / "index.html"

api = Api()
window = webview.create_window(
    title="Chordeley",
    url=html_path.as_uri(),
    width=1200,
    height=800,
    js_api=api,
)
api._window = window

# 開発者ツール（画面の中身を調べるウィンドウ）は普段は開かない
# 必要なときだけ、環境変数 CHORDELEY_DEBUG=1 を付けて起動する
debug_mode = os.environ.get("CHORDELEY_DEBUG") == "1"
webview.start(debug=debug_mode)
