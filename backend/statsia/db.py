"""Base histórica local (SQLite). Fuente de verdad para el motor y los backtests.

Identificadores:
  NBA  partido "nba:<espn_event_id>", equipo "nba:<espn_team_id>", jugador "nba:<espn_athlete_id>"
  NFL  partido "nfl:<nflverse game_id>", equipo "nfl:<abreviatura nflverse>", jugador "nfl:<gsis_id>"
"""
from __future__ import annotations

import json
import os
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

DEFAULT_PATH = Path(__file__).resolve().parents[2] / "data" / "history.db"

SCHEMA = """
CREATE TABLE IF NOT EXISTS games(
  id TEXT PRIMARY KEY, league TEXT NOT NULL, season INT NOT NULL, season_type TEXT, week INT,
  start_time TEXT, status TEXT, home_team TEXT, away_team TEXT, home_score INT, away_score INT,
  venue TEXT, neutral INT, spread_line REAL, total_line REAL, roof TEXT, surface TEXT, temp REAL, wind REAL,
  home_rest INT, away_rest INT, espn_id TEXT, box_loaded INT DEFAULT 0, source TEXT, updated_at TEXT);
CREATE INDEX IF NOT EXISTS games_ls ON games(league, season, start_time);
CREATE TABLE IF NOT EXISTS teams(id TEXT PRIMARY KEY, league TEXT, abbr TEXT, name TEXT, logo TEXT);
CREATE TABLE IF NOT EXISTS players(
  id TEXT PRIMARY KEY, league TEXT, name TEXT, position TEXT, headshot TEXT, espn_id TEXT, updated_at TEXT);
CREATE TABLE IF NOT EXISTS player_games(
  game_id TEXT, player_id TEXT, team TEXT, opp TEXT, is_home INT, starter INT, dnp INT, reason TEXT,
  minutes REAL, stats TEXT, PRIMARY KEY(game_id, player_id));
CREATE INDEX IF NOT EXISTS pg_player ON player_games(player_id);
CREATE TABLE IF NOT EXISTS team_games(
  game_id TEXT, team TEXT, opp TEXT, is_home INT, pts_for INT, pts_against INT, stats TEXT,
  PRIMARY KEY(game_id, team));
CREATE TABLE IF NOT EXISTS injury_reports(
  league TEXT, season INT, week INT, team TEXT, player_id TEXT, name TEXT, report_status TEXT,
  practice_status TEXT, injury TEXT, source TEXT, PRIMARY KEY(league, season, week, team, name));
CREATE TABLE IF NOT EXISTS wind_forecast(game_id TEXT PRIMARY KEY, wind REAL, tried_at TEXT);
CREATE TABLE IF NOT EXISTS wind_source(game_id TEXT PRIMARY KEY, src TEXT);
CREATE TABLE IF NOT EXISTS sync_log(ts TEXT, source TEXT, detail TEXT, ok INT);
"""


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def connect(path: str | Path | None = None) -> sqlite3.Connection:
    path = Path(path or os.environ.get("STATSIA_DB") or DEFAULT_PATH)
    path.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(path)
    con.row_factory = sqlite3.Row
    con.executescript(SCHEMA)
    return con


def upsert(con: sqlite3.Connection, table: str, rows: list[dict]) -> int:
    """INSERT OR REPLACE; los dict/list se guardan como JSON."""
    if not rows:
        return 0
    cols = list(dict.fromkeys(c for r in rows for c in r))  # todas las columnas, no solo las de la primera fila
    sql = f"INSERT OR REPLACE INTO {table}({','.join(cols)}) VALUES({','.join('?' * len(cols))})"
    con.executemany(sql, [[json.dumps(v) if isinstance(v := r.get(c), (dict, list)) else v for c in cols] for r in rows])
    return len(rows)


def log(con: sqlite3.Connection, source: str, detail: str, ok: bool = True) -> None:
    con.execute("INSERT INTO sync_log VALUES(?,?,?,?)", (now_iso(), source, detail, int(ok)))
    con.commit()
