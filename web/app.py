from __future__ import annotations

import json
import os
from datetime import datetime, timedelta
from pathlib import Path
from statistics import mean

import psycopg
from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import FileResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles

from scripts.team_identity import teamkey

load_dotenv()

STATIC_DIR = Path(__file__).resolve().parents[1] / "docs"

app = FastAPI(title="Premier League Predictor", version="0.1.0")
app.mount("/assets", StaticFiles(directory=STATIC_DIR / "assets"), name="assets")
app.mount("/data", StaticFiles(directory=STATIC_DIR / "data"), name="data")


def get_connection() -> psycopg.Connection:
    return psycopg.connect(
        host=os.getenv("POSTGRES_HOST", "localhost"),
        port=int(os.getenv("POSTGRES_PORT", "5432")),
        dbname=os.getenv("POSTGRES_DB", "premier_predictor"),
        user=os.getenv("POSTGRES_USER", "premier"),
        password=os.getenv("POSTGRES_PASSWORD", "premier"),
        row_factory=psycopg.rows.dict_row,
    )


def recent_team_matches(conn: psycopg.Connection, team_id: int, limit: int = 10) -> list[dict]:
    with conn.cursor() as cur:
        cur.execute(
            """
            SELECT
                match_id, starting_at,
                home_team_id, away_team_id,
                home_score, away_score,
                home_ht_score, away_ht_score
            FROM fact_match
            WHERE (home_team_id = %s OR away_team_id = %s)
              AND home_score IS NOT NULL
              AND away_score IS NOT NULL
              AND starting_at < NOW()
            ORDER BY starting_at DESC
            LIMIT %s
            """,
            (team_id, team_id, limit),
        )
        return list(cur.fetchall())


def summarize_team(matches: list[dict], team_id: int) -> dict:
    if not matches:
        return {
            "matches": 0,
            "wins": 0,
            "draws": 0,
            "losses": 0,
            "goals_for_avg": 0.0,
            "goals_against_avg": 0.0,
            "first_half_btts_rate": 0.0,
            "second_half_btts_rate": 0.0,
            "full_match_btts_rate": 0.0,
            "points_per_match": 0.0,
        }

    wins = draws = losses = 0
    goals_for: list[int] = []
    goals_against: list[int] = []
    fh_btts: list[int] = []
    sh_btts: list[int] = []
    full_btts: list[int] = []
    points: list[int] = []

    for match in matches:
        is_home = match["home_team_id"] == team_id
        gf = match["home_score"] if is_home else match["away_score"]
        ga = match["away_score"] if is_home else match["home_score"]
        h_ht = match["home_ht_score"]
        a_ht = match["away_ht_score"]

        goals_for.append(gf)
        goals_against.append(ga)
        if (h_ht is not None and a_ht is not None and
                0 <= h_ht <= match["home_score"] and 0 <= a_ht <= match["away_score"]):
            fh_btts.append(int(h_ht > 0 and a_ht > 0))
            sh_btts.append(int(match["home_score"] > h_ht and match["away_score"] > a_ht))
        full_btts.append(int((match["home_score"] or 0) > 0 and (match["away_score"] or 0) > 0))

        if gf > ga:
            wins += 1
            points.append(3)
        elif gf == ga:
            draws += 1
            points.append(1)
        else:
            losses += 1
            points.append(0)

    return {
        "matches": len(matches),
        "wins": wins,
        "draws": draws,
        "losses": losses,
        "goals_for_avg": round(mean(goals_for), 2),
        "goals_against_avg": round(mean(goals_against), 2),
        "first_half_btts_rate": round(mean(fh_btts), 3) if fh_btts else None,
        "second_half_btts_rate": round(mean(sh_btts), 3) if sh_btts else None,
        "full_match_btts_rate": round(mean(full_btts), 3),
        "points_per_match": round(mean(points), 2),
    }


def snapshot() -> dict:
    try:
        return json.loads((STATIC_DIR / "data" / "site.json").read_text())
    except (OSError, ValueError) as exc:
        raise HTTPException(status_code=503, detail="Published forecast unavailable") from exc


def published_prediction(fixture: dict, feed: dict) -> dict | None:
    # This service's Sportmonks fixtures are Premier League fixtures. Require the
    # same competition, oriented canonical names and a unique nearby kickoff.
    home, away = teamkey(fixture["home_team"]), teamkey(fixture["away_team"])
    matches = [
        match for match in feed["matches"]
        if match.get("scope_active") is True and match.get("league") == "England · Premier League"
        and teamkey(match["home_team"]) == home and teamkey(match["away_team"]) == away
        and abs(datetime.fromisoformat(match["kickoff"]) - fixture["starting_at"]) <= timedelta(minutes=90)
    ]
    if len(matches) != 1 or matches[0].get("model_status") != "ready":
        return None
    match = matches[0]
    return {
        "home_win": match["home_win"], "draw": match["draw"], "away_win": match["away_win"],
        "first_half_btts_yes": match.get("first_half_btts"),
        "second_half_btts_yes": match.get("second_half_btts"),
        "full_match_btts_yes": match.get("btts"), "confidence": match.get("confidence"),
        "model": match.get("model_version", feed["model"]),
    }


@app.get("/")
def home_page() -> FileResponse:
    return FileResponse(STATIC_DIR / "index.html")


@app.get("/statistics")
def statistics_page() -> RedirectResponse:
    return RedirectResponse("/statistics/")


@app.get("/{page}/", include_in_schema=False)
def football_page(page: str) -> FileResponse:
    if page not in {"statistics", "archive", "performance", "coupons"}:
        raise HTTPException(status_code=404)
    return FileResponse(STATIC_DIR / page / "index.html")


@app.get("/health")
def health() -> dict:
    return {"status": "ok"}


@app.get("/api/upcoming")
def upcoming(limit: int = Query(10, ge=1, le=30)) -> list[dict]:
    feed = snapshot()
    with get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT
                    m.match_id,
                    m.starting_at,
                    m.home_team_id,
                    h.team_name AS home_team,
                    h.image_path AS home_logo,
                    m.away_team_id,
                    a.team_name AS away_team,
                    a.image_path AS away_logo
                FROM fact_match m
                JOIN dim_team h ON h.team_id = m.home_team_id
                JOIN dim_team a ON a.team_id = m.away_team_id
                WHERE m.starting_at >= NOW()
                  AND m.home_score IS NULL
                  AND m.away_score IS NULL
                  AND m.league_id = 8
                ORDER BY m.starting_at
                LIMIT %s
                """,
                (limit,),
            )
            fixtures = list(cur.fetchall())

        result = []
        for fixture in fixtures:
            home_form = summarize_team(recent_team_matches(conn, fixture["home_team_id"]), fixture["home_team_id"])
            away_form = summarize_team(recent_team_matches(conn, fixture["away_team_id"]), fixture["away_team_id"])
            fixture["home_form"] = home_form
            fixture["away_form"] = away_form
            fixture["prediction"] = published_prediction(fixture, feed)
            result.append(fixture)

        return result


@app.get("/api/statistics/teams")
def team_statistics(limit_matches: int = Query(10, ge=3, le=20)) -> list[dict]:
    with get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT DISTINCT t.team_id, t.team_name, t.image_path
                FROM dim_team t
                JOIN fact_match m
                  ON m.home_team_id = t.team_id OR m.away_team_id = t.team_id
                WHERE m.league_id = %s
                ORDER BY t.team_name
                """,
                (int(os.getenv("SPORTMONKS_LEAGUE_ID", "8")),),
            )
            teams = list(cur.fetchall())

        output = []
        for team in teams:
            summary = summarize_team(recent_team_matches(conn, team["team_id"], limit_matches), team["team_id"])
            output.append({**team, **summary})

        return output
