"""
API　よくわからんが、サーバーがどうだの
"""

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
import database as db
from chord_model.recommender import recommend_next_chords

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


"""
/recommendへコード進行が送られたら、
chordsと候補数を取り出す。

recommender.pyの関数へ渡し、
推薦結果をJSONとして返す。
"""
@app.post("/recommend")
def get_recommendations(data: dict):
    chords = data.get("chords", [])
    top_k = data.get("top_k", 5)

    recommendations = recommend_next_chords(
        chords,
        top_k
    )

    return {
        "recommendations": recommendations
    }
