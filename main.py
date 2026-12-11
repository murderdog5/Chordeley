import os
import sys
import tempfile
import threading
from pathlib import Path

from app_paths import FROZEN, data_dir, resource_dir

# Chordeley.exe（画面だけのアプリ）では、文字を書き出す先（コンソール）がない。
# そのままだと uvicorn（API を動かす部品）が起動時に止まるので、%APPDATA%\Chordeley\chordeley.log に書く
if sys.stdout is None or sys.stderr is None:
    _log_file = open(data_dir() / "chordeley.log", "a", encoding="utf-8", buffering=1)
    sys.stdout = sys.stdout or _log_file
    sys.stderr = sys.stderr or _log_file


def unblock_dotnet_dlls():
    """
    ダウンロードした zip を展開すると、中のファイルに「インターネットから来た」印（Zone.Identifier）が付く。
    印の付いた DLL は .NET が読み込みを断るので、画面（pywebview）が開かない
    （エラー：Failed to resolve Python.Runtime.Loader.Initialize）。
    そこで起動のたびに、.NET が読む DLL から印を外す。
    install.bat で入れた物は外し済みなので何も起きない（C:\\Program Files は書き込めないので、消せなくても続ける）
    """
    if not (FROZEN and sys.platform == "win32"):
        return
    removed = 0
    for folder in ("pythonnet", "clr_loader", "webview"):
        base = resource_dir() / folder
        if not base.is_dir():
            continue
        for dll in base.rglob("*.dll"):
            try:
                os.remove(f"{dll}:Zone.Identifier")
                removed += 1
            except OSError:
                pass  # 印がない、または消す権限がない
    if removed:
        print(f"インターネットから来た印を外した DLL：{removed} 個")


unblock_dotnet_dlls()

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


# ===== 画面を開けなかったとき =====
DOTNET_472 = 461808  # .NET Framework 4.7.2 の版の番号。画面の部品（pythonnet）はこれ以上が要る


def dotnet_release():
    """入っている .NET Framework 4 の版の番号（例：528040 以上なら 4.8）。読めなければ 0"""
    try:
        import winreg

        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Microsoft\NET Framework Setup\NDP\v4\Full") as key:
            return int(winreg.QueryValueEx(key, "Release")[0])
    except (OSError, ValueError):
        return 0


def show_start_error(error):
    """理由と直し方を窓で出す（詳しい内容は chordeley.log に残す）"""
    import ctypes
    import traceback

    traceback.print_exc()
    if dotnet_release() < DOTNET_472:
        advice = (".NET Framework が古いか、入っていません（4.7.2 以上が必要）。\n"
                  "Microsoft のサイトで「.NET Framework 4.8」を入れてから、もう一度起動してください。")
    else:
        advice = ("次の順に試してください。\n"
                  "1. zip を展開したフォルダの install.bat で入れ直し、デスクトップの「Chordeley」から起動する\n"
                  "2. それでも開かないときは「Microsoft Edge WebView2 ランタイム」を入れる")
    message = (f"画面を開けませんでした。\n\n{advice}\n\n"
               f"詳しい記録：{data_dir() / 'chordeley.log'}\n\n{type(error).__name__}: {error}")
    # 0x10＝赤い × の印。窓の名前は「Chordeley」と分ける（自動テストで、画面が開いたかをウィンドウ名で見分けるため）
    ctypes.windll.user32.MessageBoxW(None, message, "Chordeley（起動できませんでした）", 0x10)


try:
    webview.start(debug=debug_mode)
except Exception as error:
    if not (FROZEN and sys.platform == "win32"):
        raise
    show_start_error(error)
    sys.exit(1)
