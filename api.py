"""
API　よくわからんが、サーバーがどうだの
"""

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
import database as db
from chord_model.recommender import (
    DEFAULT_GAMMA,
    available_models,
    recommend_chords,
    runtime_status,
)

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

    return {
        "recommendations": result["recommendations"],
        "model": result["model"],
        "settings": result["settings"],
        "runtime": result["runtime"],
        "warnings": result["warnings"],
    }
