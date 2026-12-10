import sqlite3
import json
from datetime import datetime

from app_paths import FROZEN, data_dir

# 開発中は今いるフォルダの chordeley.db（これまでと同じ）。Chordeley.exe では %APPDATA%\Chordeley\chordeley.db
DB_PATH = str(data_dir() / "chordeley.db") if FROZEN else "chordeley.db"

def init_db():
    conn = sqlite3.connect(DB_PATH)
    conn.execute("""
                CREATE TABLE IF NOT EXISTS progressions(
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                title      TEXT NOT NULL,
                chords     TEXT NOT NULL,
                key_root   TEXT,
                memo       TEXT,
                tags       TEXT,
                created_at TEXT NOT NULL
                )   
    """)
    conn.commit()
    conn.close()

def add_progression(Title,chords,key_root,memo,tags):
    # 配列・オブジェクトの構造を保ったまま、SQLite用の文字列へ変換
    chords_json = json.dumps(chords, ensure_ascii=False)

    conn = sqlite3.connect(DB_PATH)
    cursor = conn.execute(
        """INSERT INTO progressions
        (title, chords, key_root, memo, tags, created_at)
        VALUES(?,?,?,?,?,?)""",
         (Title, chords_json, key_root, memo, tags,
         datetime.now().strftime("%Y-%m-%d %H:%M"))
    )
    conn.commit()
    progression_id = cursor.lastrowid
    conn.close()
    return progression_id

def update_progression(progression_id, Title, chords, key_root, memo, tags):
    # 更新後のコード進行もJSON文字列として保存
    chords_json = json.dumps(chords, ensure_ascii=False)

    conn = sqlite3.connect(DB_PATH)
    cursor = conn.execute(
        """UPDATE progressions
        SET title = ?, chords = ?, key_root = ?, memo = ?, tags = ?, created_at = ?
        WHERE id = ?""",
        (
            Title,
            chords_json,
            key_root,
            memo,
            tags,
            datetime.now().strftime("%Y-%m-%d %H:%M"),
            progression_id,
        )
    )
    conn.commit()
    updated = cursor.rowcount > 0
    conn.close()
    return updated

def get_all_progressions():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    rows = conn.execute(
        """SELECT id, title, chords, key_root, memo, tags, created_at
        FROM progressions
        ORDER BY id DESC"""
    ).fetchall()
    conn.close()

    progressions = []

    for row in rows:
        progression = dict(row)

        # 新形式のJSONは配列へ戻す。
        # 既存の表示文字列は、そのまま残す。
        try:
            progression["chords"] = json.loads(progression["chords"])
        except (json.JSONDecodeError, TypeError):
            pass

        progressions.append(progression)

    return progressions

def delete_progression(progression_id):
    # 指定したIDのデータを削除する
    conn = sqlite3.connect(DB_PATH)
    conn.execute(
        "DELETE FROM progressions WHERE id = ?", (progression_id,)
    )
    conn.commit()
    conn.close()
