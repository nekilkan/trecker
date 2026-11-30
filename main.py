import os
from datetime import date
from typing import Optional, Literal
from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
import psycopg
from psycopg.rows import dict_row

DATABASE_URL = os.getenv(
    "DATABASE_URL",
    "postgresql://tracker_user:tracker_pass@db:5432/couple_tracker"
)

app = FastAPI(title="Couple Scrapbook Tracker API")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)


def get_conn():
    return psycopg.connect(DATABASE_URL, row_factory=dict_row)


def init_db():
    sql_path = os.path.join(os.path.dirname(__file__), "schema.sql")
    with open(sql_path, "r", encoding="utf-8") as f:
        ddl = f.read()
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(ddl)
        conn.commit()


@app.on_event("startup")
def on_startup():
    init_db()


class PairSettingsUpdate(BaseModel):
    app_title: Optional[str] = None
    app_subtitle: Optional[str] = None
    status_text: Optional[str] = None
    partner_a_name: Optional[str] = None
    partner_b_name: Optional[str] = None
    label_plus: Optional[str] = None
    label_minus: Optional[str] = None
    label_quarrel: Optional[str] = None
    label_quick: Optional[str] = None
    quick_text: Optional[str] = None
    quick_points: Optional[int] = Field(default=None, gt=0)
    quarrel_points: Optional[int] = Field(default=None, gt=0)


class ActionCreate(BaseModel):
    author_side: Literal["A", "B"]
    target_side: Literal["A", "B"]
    kind: Literal["plus", "minus", "quarrel"]
    text: str = Field(min_length=1, max_length=500)
    unit_points: int = Field(default=1, gt=0)
    repeat_count: int = Field(default=1, gt=0)
    occurred_date: Optional[date] = None


class ActionUpdate(BaseModel):
    text: Optional[str] = Field(default=None, min_length=1, max_length=500)
    unit_points: Optional[int] = Field(default=None, gt=0)
    repeat_count: Optional[int] = Field(default=None, gt=0)
    occurred_date: Optional[date] = None
    kind: Optional[Literal["plus", "minus", "quarrel"]] = None


def get_or_create_pair(conn, code: str):
    code = code.strip().lower()
    with conn.cursor() as cur:
        cur.execute("SELECT * FROM pairs WHERE invite_code = %s", (code,))
        pair = cur.fetchone()
        if not pair:
            cur.execute(
                "INSERT INTO pairs (invite_code) VALUES (%s) RETURNING *",
                (code,)
            )
            pair = cur.fetchone()
            conn.commit()
    return pair


@app.get("/")
def serve_index():
    index_path = os.path.join(os.path.dirname(__file__), "index.html")
    if os.path.exists(index_path):
        return FileResponse(index_path)
    return {"status": "ok", "message": "Couple Scrapbook Tracker API is running"}


@app.get("/api/pair/{code}")
def read_pair_state(code: str, month: Optional[str] = Query(default=None, pattern=r"^\d{4}-\d{2}$")):
    if not month:
        month = date.today().strftime("%Y-%m")
    with get_conn() as conn:
        pair = get_or_create_pair(conn, code)
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT id, author_side, target_side, kind, text,
                       unit_points, repeat_count, total_points,
                       occurred_date::text AS occurred_date,
                       created_at
                FROM actions
                WHERE pair_id = %s
                ORDER BY occurred_date DESC, id DESC
                """,
                (pair["id"],)
            )
            actions = cur.fetchall()

            cur.execute(
                """
                SELECT
                    occurred_date::text AS day,
                    SUM(CASE WHEN target_side='A' AND kind='plus' THEN total_points
                             WHEN target_side='A' AND kind IN ('minus','quarrel') THEN -total_points
                             ELSE 0 END) AS score_a,
                    SUM(CASE WHEN target_side='B' AND kind='plus' THEN total_points
                             WHEN target_side='B' AND kind IN ('minus','quarrel') THEN -total_points
                             ELSE 0 END) AS score_b,
                    SUM(CASE WHEN kind='plus' THEN repeat_count ELSE 0 END) AS plus_cnt,
                    SUM(CASE WHEN kind='minus' THEN repeat_count ELSE 0 END) AS minus_cnt,
                    SUM(CASE WHEN kind='quarrel' THEN repeat_count ELSE 0 END) AS quarrel_cnt
                FROM actions
                WHERE pair_id = %s AND TO_CHAR(occurred_date, 'YYYY-MM') = %s
                GROUP BY occurred_date
                ORDER BY occurred_date DESC
                """,
                (pair["id"], month)
            )
            daily_stats = cur.fetchall()

            cur.execute(
                """
                SELECT
                    SUM(CASE WHEN target_side='A' AND kind='plus' THEN total_points
                             WHEN target_side='A' AND kind IN ('minus','quarrel') THEN -total_points
                             ELSE 0 END) AS month_score_a,
                    SUM(CASE WHEN target_side='B' AND kind='plus' THEN total_points
                             WHEN target_side='B' AND kind IN ('minus','quarrel') THEN -total_points
                             ELSE 0 END) AS month_score_b,
                    SUM(CASE WHEN kind='plus' THEN total_points ELSE 0 END) AS total_plus_pts,
                    SUM(CASE WHEN kind='minus' THEN total_points ELSE 0 END) AS total_minus_pts,
                    SUM(CASE WHEN kind='quarrel' THEN total_points ELSE 0 END) AS total_quarrel_pts,
                    SUM(CASE WHEN kind='quarrel' THEN repeat_count ELSE 0 END) AS quarrel_events
                FROM actions
                WHERE pair_id = %s AND TO_CHAR(occurred_date, 'YYYY-MM') = %s
                """,
                (pair["id"], month)
            )
            month_summary = cur.fetchone()

    return {
        "pair": pair,
        "month": month,
        "actions": actions,
        "daily_stats": daily_stats,
        "month_summary": month_summary,
    }


@app.patch("/api/pair/{code}/settings")
def update_pair_settings(code: str, payload: PairSettingsUpdate):
    updates = {k: v for k, v in payload.model_dump().items() if v is not None}
    with get_conn() as conn:
        pair = get_or_create_pair(conn, code)
        if not updates:
            return {"pair": pair}
        set_clauses = [f"{col} = %s" for col in updates.keys()]
        set_clauses.append("updated_at = NOW()")
        values = list(updates.values()) + [pair["id"]]
        with conn.cursor() as cur:
            cur.execute(
                f"UPDATE pairs SET {', '.join(set_clauses)} WHERE id = %s RETURNING *",
                values
            )
            updated = cur.fetchone()
        conn.commit()
    return {"pair": updated}


@app.post("/api/pair/{code}/actions")
def create_action(code: str, payload: ActionCreate):
    occ_date = payload.occurred_date or date.today()
    clean_text = payload.text.strip()
    with get_conn() as conn:
        pair = get_or_create_pair(conn, code)
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT id FROM actions
                WHERE pair_id = %s AND author_side = %s AND target_side = %s
                  AND kind = %s AND text = %s AND occurred_date = %s
                """,
                (pair["id"], payload.author_side, payload.target_side, payload.kind, clean_text, occ_date)
            )
            existing = cur.fetchone()
            if existing:
                cur.execute(
                    """
                    UPDATE actions
                    SET repeat_count = repeat_count + %s, unit_points = %s
                    WHERE id = %s RETURNING *
                    """,
                    (payload.repeat_count, payload.unit_points, existing["id"])
                )
            else:
                cur.execute(
                    """
                    INSERT INTO actions (pair_id, author_side, target_side, kind, text, unit_points, repeat_count, occurred_date)
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
                    RETURNING *
                    """,
                    (pair["id"], payload.author_side, payload.target_side, payload.kind, clean_text,
                     payload.unit_points, payload.repeat_count, occ_date)
                )
            row = cur.fetchone()
        conn.commit()
    return {"action": row}


@app.patch("/api/pair/{code}/actions/{action_id}")
def edit_action(code: str, action_id: int, payload: ActionUpdate):
    updates = {k: v for k, v in payload.model_dump().items() if v is not None}
    with get_conn() as conn:
        pair = get_or_create_pair(conn, code)
        if not updates:
            raise HTTPException(status_code=400, detail="Нет данных для обновления")
        set_clauses = [f"{col} = %s" for col in updates.keys()]
        values = list(updates.values()) + [action_id, pair["id"]]
        with conn.cursor() as cur:
            cur.execute(
                f"UPDATE actions SET {', '.join(set_clauses)} WHERE id = %s AND pair_id = %s RETURNING *",
                values
            )
            row = cur.fetchone()
            if not row:
                raise HTTPException(status_code=404, detail="Запись не найдена")
        conn.commit()
    return {"action": row}


@app.post("/api/pair/{code}/actions/{action_id}/repeat")
def repeat_action(code: str, action_id: int, count: int = Query(default=1, gt=0)):
    with get_conn() as conn:
        pair = get_or_create_pair(conn, code)
        with conn.cursor() as cur:
            cur.execute(
                """
                UPDATE actions SET repeat_count = repeat_count + %s
                WHERE id = %s AND pair_id = %s RETURNING *
                """,
                (count, action_id, pair["id"])
            )
            row = cur.fetchone()
            if not row:
                raise HTTPException(status_code=404, detail="Запись не найдена")
        conn.commit()
    return {"action": row}


@app.delete("/api/pair/{code}/actions/{action_id}")
def delete_action(code: str, action_id: int):
    with get_conn() as conn:
        pair = get_or_create_pair(conn, code)
        with conn.cursor() as cur:
            cur.execute("DELETE FROM actions WHERE id = %s AND pair_id = %s", (action_id, pair["id"]))
        conn.commit()
    return {"deleted": True}
