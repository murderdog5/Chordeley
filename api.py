"""
API　よくわからんが、サーバーがどうだの
"""

import base64
import binascii
import json
from pathlib import Path
from urllib.parse import quote

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import Response
import database as db
from midi_export import progression_to_midi, safe_filename
from chord_model.chord_grammar import parse_chord_label
from chord_model.recommender import (
    DEFAULT_GAMMA,
    available_models,
    recommend_chords,
    runtime_status,
)

# 保存用の表がなければ作る（初めて起動した PC でも進行を保存できるように。すでにあれば何もしない）
db.init_db()

app = FastAPI()

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

"""
@app.get("/progressions")は、実質的にはつぎと同じ
def get_progressions():
    return db.get_all_progressions()

get_progressions = app.get("/progressions")(get_progressions)
"""
# .getは取得
@app.get("/progressions")
def get_progressions():
    return db.get_all_progressions()

# .postは送信などの干渉系処理
@app.post("/save")
def save_progression(data: dict):
    progression_id = db.add_progression(
        data["title"],
        data["chords"],
        data.get("key_root", ""),
        data.get("memo", ""),
        data.get("tags", ""),
    )
    return {"status": "ok", "id": progression_id}

@app.put("/progressions/{progression_id}")
def update_progression(progression_id: int, data: dict):
    updated = db.update_progression(
        progression_id,
        data["title"],
        data["chords"],
        data.get("key_root", ""),
        data.get("memo", ""),
        data.get("tags", ""),
    )

    if not updated:
        raise HTTPException(
            status_code=404,
            detail="コード進行が見つかりません",
        )

    return {"status": "ok", "id": progression_id}

@app.delete("/progressions/{progression_id}")
def delete_progression(progression_id: int):
    db.delete_progression(progression_id)
    return{"status":"ok"}


def chord_parts(label):
    """
    推薦のコード名を部品にする。読めない名前（分数コードなど）は None。
    例："Am7" → {"root_pc": 9, "root": "A", "third": "min", "fifth": "perfect", "seventh": "min7", "tensions": []}
    """
    try:
        slots = parse_chord_label(str(label or ""))
    except (ValueError, KeyError):
        return None
    if slots.bass is not None:
        return None
    return {
        "root_pc": slots.root_pc,
        "root": slots.root,
        "third": slots.third,
        "fifth": slots.fifth,
        "seventh": slots.seventh,
        "tensions": list(slots.tensions),
    }


@app.get("/recommend/models")
def get_recommendation_models():
    return {
        "models": available_models(),
        "runtime": runtime_status(),
    }


@app.post("/recommend")
def get_recommendations(data: dict):
    chords = data.get("chords", [])
    top_k = data.get("top_k", 5)

    result = recommend_chords(
        chords=chords,
        top_k=top_k,
        selected_index=data.get("selected_index"),
        model_id=data.get("model_id", data.get("model", "replacement_rerank_v0")),
        gamma=data.get("gamma", DEFAULT_GAMMA),
        min_frequency=data.get("min_frequency", 0),
        candidate_pool_size=data.get("candidate_pool_size", 240),
        root_filter=data.get("root_filter"),
    )

    # VST 版がコード名を読み解かなくて済むよう、部品（ルート・3度・5度・7度・テンション）も付ける
    for item in result["recommendations"]:
        item["parts"] = chord_parts(item.get("chord"))

    return {
        "recommendations": result["recommendations"],
        "model": result["model"],
        "settings": result["settings"],
        "runtime": result["runtime"],
        "warnings": result["warnings"],
    }


# ===== MIDI書き出し =====
"""
GET /midi?data=...
  data は {"title": ..., "chords": [...]} のJSONを、URLで使えるBase64にしたもの。
  画面からDAWへドラッグしたとき、ブラウザ部分がこのURLから .mid を受け取る。
"""
@app.get("/midi")
def get_midi(data: str):
    try:
        padded = data + "=" * (-len(data) % 4)
        payload = json.loads(base64.urlsafe_b64decode(padded).decode("utf-8"))
    except (binascii.Error, ValueError, UnicodeDecodeError):
        raise HTTPException(status_code=400, detail="MIDIの元データが読めません")

    title = payload.get("title", "")
    midi_bytes = progression_to_midi(payload.get("chords", []), title,
                                     voicing=payload.get("voicing", "stack"), bass=bool(payload.get("bass")),
                                     register=payload.get("register"))
    filename = safe_filename(title) + ".mid"

    return Response(
        content=midi_bytes,
        media_type="audio/midi",
        headers={
            "Content-Disposition": (
                f"attachment; filename=\"chordeley.mid\"; "
                f"filename*=UTF-8''{quote(filename)}"
            )
        },
    )


"""
POST /midi/save
  ドラッグが効かない環境向け。ダウンロードフォルダへ .mid を保存し、保存先を返す。
  同じ名前があれば「名前 (2).mid」のように番号を付ける。
"""
@app.post("/midi/save")
def save_midi(data: dict):
    title = data.get("title", "")
    midi_bytes = progression_to_midi(data.get("chords", []), title,
                                     voicing=data.get("voicing", "stack"), bass=bool(data.get("bass")),
                                     register=data.get("register"))

    folder = Path.home() / "Downloads"
    folder.mkdir(parents=True, exist_ok=True)

    base = safe_filename(title)
    path = folder / f"{base}.mid"
    number = 2
    while path.exists():
        path = folder / f"{base} ({number}).mid"
        number += 1

    path.write_bytes(midi_bytes)
    return {"status": "ok", "path": str(path)}
