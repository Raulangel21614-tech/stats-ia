"""Pregame intelligence (NBA). Additive, audit-friendly; no market prices as inputs.

Availability comes from the ESPN injury report the app already uses: NBA.com terms rule out
using its content in a betting-related app, so official.nba.com is not queried. Headlines
are secondary evidence and cannot establish an unrestricted workload or a
confirmed starting five. Structured coach/lineup notices are optional.
"""
from __future__ import annotations

import json
import math
import os
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import urlparse
from zoneinfo import ZoneInfo

from . import espn
from .http import get_json, SourceError

ET = ZoneInfo("America/New_York")
DATA = Path(__file__).resolve().parents[2] / "data"
CACHE = DATA / ".pregame_cache.json"
NEWS = f"{espn.BASE}/basketball/nba/news"
MISS = {"pts": 2, "pra": 2, "reb": 1, "ast": 1, "3pm": 1}
MAX_NEWS_HOURS = 24
TTL = 300


def stamp(x):
    try:
        d = datetime.fromisoformat(str(x).replace("Z", "+00:00"))
        return d.astimezone(timezone.utc) if d.tzinfo else None
    except (ValueError, TypeError):
        return None


def _read_cache():
    try:
        return json.loads(CACHE.read_text(encoding="utf8"))
    except (ValueError, OSError):
        return {}


def _save_cache(cache):
    try:
        CACHE.parent.mkdir(parents=True, exist_ok=True)
        tmp = CACHE.with_suffix(".tmp")
        tmp.write_text(json.dumps(cache, ensure_ascii=False), encoding="utf8")
        tmp.replace(CACHE)
    except OSError:
        pass


def _within(at, now, seconds):
    at = stamp(at)
    return at is not None and 0 <= (now-at).total_seconds() <= seconds


def article_evidence(article, player, start, now):
    """Conservative headline/summary extraction. Evidence is *reported*, not confirmed."""
    published = stamp(article.get("published"))
    start_dt = stamp(start)
    if not published or not start_dt or not _within(article.get("published"), now, MAX_NEWS_HOURS*3600):
        return None
    if published.astimezone(ET).date() != start_dt.astimezone(ET).date() or published >= start_dt:
        return None
    href = (article.get("links") or {}).get("web", {}).get("href", "")
    if urlparse(href).scheme != "https" or urlparse(href).hostname not in {"www.espn.com", "espn.com"}:
        return None
    # Match full player name in same short sentence as restriction. Never apply
    # a number to another player in a multi-name paragraph without explicit syntax.
    full = re.escape(player["name"])
    cap_re = re.compile(full + r"\s+(?:will|is expected to)\s+(?:be\s+)?(?:limited to|capped at|play no more than)\s+(\d{1,2})\s+minutes\b", re.I)
    no_re = re.compile(full + r"\s+(?:will|is expected to)\s+(?:play|have)\s+(?:with\s+)?(?:no|without a)\s+minutes? restriction\b", re.I)
    for sentence in re.split(r"[.!?\n]", (article.get("headline") or "") + "\n" + (article.get("description") or "")):
        if not re.search(r"\b"+full+r"\b", sentence, re.I):
            continue
        if not re.search(r"\b(today|tonight|this evening|this afternoon)\b", sentence, re.I):
            continue
        if re.search(r"\b(if|could|might|may|not expected|previously|last game|yesterday)\b", sentence, re.I):
            continue
        m = cap_re.search(sentence)
        if m and 1 <= int(m[1]) <= 48:
            status, cap = "reported_cap", int(m[1])
        elif no_re.search(sentence):
            status, cap = "reported_unrestricted", None
        elif re.search(r"\b(minutes? restriction|minutes? limit|limited minutes|minutes? cap)\b", sentence, re.I):
            status, cap = "reported_unclear", None
        else:
            continue
        return {"status": status, "cap": cap, "at": published.isoformat(), "url": href,
                "source": "ESPN noticias", "evidence": sentence.strip()[:280]}
    return None


def fetch_news(team_id, now, cache):
    key = "news:" + str(team_id)
    old = cache.get(key, {})
    if _within(old.get("checked_at"), now, TTL):
        return old
    result = {"checked_at": now.isoformat(), "ok": False, "articles": []}
    try:
        data = get_json(NEWS, {"limit": 20, "team": str(team_id)}, timeout=8)
        if not isinstance(data.get("articles"), list):
            raise ValueError("estructura de noticias desconocida")
        result.update(ok=True, articles=data["articles"])
    except (SourceError, ValueError, TypeError) as exc:
        result["error"] = type(exc).__name__
    cache[key] = result
    return result



def lineup_from_summary(data, team_id):
    """ESPN pregame boxscore starters, when explicitly present; not official coach confirmation."""
    state=(((data.get("header") or {}).get("competitions") or [{}])[0].get("status") or {}).get("type",{}).get("state")
    if state != "pre":
        return []
    ids=set()
    for block in (data.get("boxscore") or {}).get("players",[]):
        if str((block.get("team") or {}).get("id")) != str(team_id):
            continue
        for cat in block.get("statistics",[]):
            for a in cat.get("athletes",[]):
                if a.get("starter") is True and not a.get("didNotPlay") and (a.get("athlete") or {}).get("id"):
                    ids.add(str(a["athlete"]["id"]))
    return sorted(ids) if len(ids)==5 else []


def fetch_lineup(game, now, cache):
    gid=game["espn_id"]
    key="lineup:"+str(gid)
    old=cache.get(key,{})
    if _within(old.get("checked_at"),now,TTL):
        return old
    result={"checked_at":now.isoformat(),"ok":False,"teams":{}}
    try:
        data=get_json(f"{espn.BASE}/basketball/nba/summary",{"event":gid},timeout=8)
        result.update(ok=True, teams={str(t["id"]):lineup_from_summary(data,t["id"]) for t in (game["home"],game["away"])})
    except (SourceError,ValueError,TypeError) as exc:
        result["error"]=type(exc).__name__
    cache[key]=result
    return result

def load_verified():
    """Optional operator-maintained, structured notices with exact game/player ID.

    No credentials required; provider integrations must write these records only
    from authenticated/authorized sources. A URL is provenance, not proof by itself.
    """
    local = []
    try:
        x = json.loads((DATA / "pregame_verified.json").read_text(encoding="utf8"))
        local = x if isinstance(x, list) else []
    except (ValueError, OSError):
        pass
    url = os.environ.get("STATSIA_VERIFIED_FEED_URL")
    if not url:
        return local
    # Only operator-configured HTTPS provider; no redirects or credentials in URL.
    import requests
    u = urlparse(url)
    allowed = os.environ.get("STATSIA_VERIFIED_FEED_HOST", "")
    if u.scheme != "https" or u.hostname != allowed or u.username or u.password:
        return local
    token = os.environ.get("STATSIA_VERIFIED_FEED_TOKEN")
    try:
        r = requests.get(url, headers={"Authorization": "Bearer "+token} if token else {},
                         timeout=8, allow_redirects=False)
        if r.status_code != 200 or len(r.content)>1_000_000:
            return local
        rows = r.json()
        return local + rows if isinstance(rows,list) else local
    except (requests.RequestException, ValueError):
        return local


def verified_record(records, pid, gid, team, start, now):
    candidates = []
    dt = stamp(start)
    for x in records:
        if not isinstance(x, dict) or x.get("player_id") != pid or x.get("game_id") != gid or x.get("team") != team:
            continue
        at = stamp(x.get("at"))
        cap = x.get("cap")
        status = x.get("status")
        url = urlparse(str(x.get("url", "")))
        if not dt or not at or at >= dt or not _within(x.get("at"), now, 12*3600):
            continue
        if url.scheme != "https" or not url.hostname or not x.get("evidence") or not x.get("source"):
            continue
        if status not in {"confirmed_cap", "confirmed_unrestricted", "confirmed_lineup", "confirmed_bench", "confirmed_out", "unknown"}:
            continue
        if status == "confirmed_cap" and (type(cap) not in (int, float) or not math.isfinite(cap) or not 0 < cap <= 48):
            continue
        if status != "confirmed_cap" and cap is not None:
            continue
        candidates.append({k:x.get(k) for k in ("player_id","game_id","team","at","status","cap","url","source","evidence")})
    # Newest evidence per type, and conservative conflict handling.
    return sorted(candidates, key=lambda v: stamp(v["at"]), reverse=True)


def collect(games, sources, now=None):
    now = now or datetime.now(timezone.utc)
    cache = _read_cache()
    pre = [g for g in games if g.get("state") in (None, "pre") and stamp(g["start_time"]) and stamp(g["start_time"]) > now]
    if not pre:
        return {}, [], now
    news = {}
    for g in pre:
        # Dedicated 4.5 hour pre-game window; no speculation that coaches have already spoken.
        if stamp(g["start_time"]) - now > timedelta(hours=4.5):
            continue
        lineup=fetch_lineup(g,now,cache)
        sources.append({"pregame":True, "name":f"ESPN quintetos {g['away']['abbr']}@{g['home']['abbr']}","ok":lineup["ok"],
                        "at":lineup["checked_at"],"error":lineup.get("error")})
        for t in (g["home"], g["away"]):
            if t["id"] in news:
                continue
            news[t["id"]] = dict(fetch_news(t["id"], now, cache))
            news[t["id"]]["lineup"] = {"ids":lineup["teams"].get(str(t["id"]),[]),"at":lineup["checked_at"],
                "url":f"https://www.espn.com/nba/game/_/gameId/{g['espn_id']}"}
            item = news[t["id"]]
            sources.append({"pregame":True, "name":f"ESPN noticias {t['abbr']}", "ok":item["ok"], "at":item["checked_at"], "error":item.get("error")})
    _save_cache(cache)
    return news, load_verified(), now


def context(player, team, game, news, verified, now, injury):
    evid = []
    if _within(news.get("checked_at"), now, TTL*2) and news.get("ok"):
        evid = [e for a in news.get("articles", []) if (e:=article_evidence(a, player, game["start_time"], now))]
    evid.sort(key=lambda e: stamp(e["at"]), reverse=True)
    v = verified_record(verified, "nba:"+str(player["espn_id"]), "nba:"+str(game["espn_id"]), team["abbr"], game["start_time"], now)
    roles = [x for x in v if x["status"] in {"confirmed_lineup", "confirmed_bench"}]
    limits = [x for x in v if x["status"] in {"confirmed_cap", "confirmed_unrestricted", "unknown"}]
    restriction = limits[0] if limits else (evid[0] if evid else {"status":"unknown", "cap":None})
    # Newer report of a cap cannot be dismissed by an older no-limit statement.
    if limits and evid and stamp(evid[0]["at"]) > stamp(limits[0]["at"]) and evid[0]["status"] != "reported_unrestricted":
        restriction = evid[0]
    if len(evid)>1 and len({(x["status"],x["cap"]) for x in evid}) > 1 and not limits:
        restriction = {"status":"conflict", "cap":None, "evidence":"Noticias contradictorias"}
    out = any(x["status"]=="confirmed_out" for x in v)
    updated = {"status":"Out", "detail":"Aviso verificado"} if out else injury
    lineup = roles[0] if roles else {"status":"unknown"}
    lu = news.get("lineup",{})
    if not roles and _within(lu.get("at"),now,TTL*2) and str(player["espn_id"]) in lu.get("ids",[]):
        lineup = {"status":"reported_lineup","at":lu["at"],"url":lu["url"],"source":"ESPN pregame boxscore"}
    ctx = {"report_status":injury.get("status") or "not_listed", "report_detail":injury.get("detail"),
           "lineup":lineup, "restriction":restriction,
           "news_ok":bool(news.get("ok") and _within(news.get("checked_at"),now,TTL*2)),
           "checked_at":now.isoformat(), "news_checked_at":news.get("checked_at"), "news":evid[:3], "verified":v[:5]}
    return ctx, updated


def consistency(values, line, stat):
    recent = list(values)[-10:]
    valid = len(recent)==10 and all(v is not None and math.isfinite(float(v)) for v in recent)
    if not valid:
        return {"eligible":False,"n":len(recent),"hits":None,"worst_miss":None,"reason":"Se necesitan diez partidos completos"}
    hits = sum(float(v)>=line for v in recent)
    worst = max([0.0]+[line-float(v) for v in recent if float(v)<line])
    return {"eligible":hits>=9 and worst<=MISS[stat],"n":10,"hits":hits,"worst_miss":worst,
            "reason":f"{hits}/10; peor fallo {worst:g} (máximo {MISS[stat]})"}


def strict_stat(stat, values, lines, restriction, prob_fn=None):
    checks = {}
    cap = restriction.get("cap")
    for L, p in lines.items():
        c = consistency(values, int(L), stat)
        c["base_p"] = p
        if cap is not None and prob_fn:
            c["cap_p"] = round(min(p,max(0.0,float(prob_fn(int(L),float(cap))))),4)
        checks[str(L)] = c
    return checks


def health_checks(ctx, available, recent_return, projected, recent_minutes, defense, p):
    blockers = []
    if available != "available": blockers.append("Disponibilidad no confirmada")
    if not ctx.get("news_ok"): blockers.append("Noticias no verificadas / fuera de ventana")
    status = ctx.get("restriction",{}).get("status","unknown")
    if status in {"confirmed_cap","reported_cap","reported_unclear","conflict"}: blockers.append("Restricción o incertidumbre de minutos")
    if recent_return and status != "confirmed_unrestricted": blockers.append("Regreso reciente sin confirmación de minutos")
    if ctx.get("lineup",{}).get("status")=="confirmed_bench": blockers.append("Suplencia confirmada: revisar rol")
    if not recent_minutes or not all(math.isfinite(float(m)) for m in recent_minutes) or len(recent_minutes)<10:
        blockers.append("Minutos recientes insuficientes")
    elif abs(projected - sum(recent_minutes)/len(recent_minutes)) > .20*max(sum(recent_minutes)/len(recent_minutes),1):
        blockers.append("Cambio de minutos superior al 20%")
    if defense is None or not math.isfinite(defense) or defense < .97: blockers.append("Rival desfavorable o sin datos")
    if p < .65: blockers.append("Probabilidad del modelo inferior a 65%")
    return blockers


def mode():
    v = os.environ.get("STATSIA_PREGAME_MODE", "shadow").lower()
    return v if v in {"shadow","enforce"} else "shadow"


def fresh(ctx, now=None):
    now = now or datetime.now(timezone.utc)
    return bool(ctx.get("news_ok") and _within(ctx.get("news_checked_at"), now, TTL*2)
                and _within(ctx.get("checked_at"), now, TTL*2))


def alerts(cards):
    """Only meaningful pregame signals, with evidence; cycle deduplicates alerts."""
    out=[]
    for c in cards:
        ctx=c.get("pregame",{})
        r=ctx.get("restriction",{})
        if not ctx or c.get("game_state") not in (None,"pre"):
            continue
        if r.get("status") in {"confirmed_cap","reported_cap","reported_unclear","conflict","confirmed_unrestricted"}:
            out.append({"player_id":c["player_id"],"name":c["name"],"status":r["status"],
                        "cap":r.get("cap"),"at":r.get("at"),"url":r.get("url"),"game_id":c["game_id"]})
    return out


def evaluate_shadow(con, cards, day, now=None):
    """Freeze a first pre-tip observation per player/stat/line; evaluate after final.
    No testing on the future. Store only one observation per exact line.
    Existing data cache persists SQLite; this module never alters existing model files.
    """
    now=now or datetime.now(timezone.utc)
    con.execute("""CREATE TABLE IF NOT EXISTS pregame_shadow(
       game_id TEXT, player_id TEXT, stat TEXT, line INTEGER, at TEXT,
       probability REAL, strict INTEGER, cap_probability REAL, actual REAL, outcome INTEGER,
       PRIMARY KEY(game_id,player_id,stat,line))""")
    rows=[]
    for c in cards:
        ctx=c.get("pregame",{})
        start=stamp(c.get("start_time"))
        if not start or not timedelta(0)<start-now<=timedelta(hours=4.5) or not fresh(ctx,now):
            continue
        for stat, pk in c.get("stats",{}).items():
            # Record the incumbent selected line + strict candidate for same stat.
            selected = {str(pk["line"])}
            if stat in ctx.get("strict",{}):
                selected.add(str(ctx["strict"][stat]["line"]))
            for L in selected:
                q=ctx.get("scenarios",{}).get(stat,{}).get(L)
                if not q: continue
                rows.append((c["game_id"],c["player_id"],stat,int(L),now.isoformat(),
                             q["base_p"],int(not q.get("blockers")),q.get("cap_p")))
    con.executemany("INSERT OR IGNORE INTO pregame_shadow(game_id,player_id,stat,line,at,probability,strict,cap_probability) VALUES (?,?,?,?,?,?,?,?)", rows)
    done=con.execute("""SELECT s.game_id,s.player_id,s.stat,s.line,p.stats,p.dnp
        FROM pregame_shadow s JOIN games g ON g.id=s.game_id
        JOIN player_games p ON p.game_id=s.game_id AND p.player_id=s.player_id
        WHERE s.outcome IS NULL AND g.status='final' AND g.box_loaded=1 AND p.dnp=0""").fetchall()
    for gid,pid,stat,L,raw,dnp in done:
        try: actual=json.loads(raw).get(stat)
        except (ValueError,TypeError,AttributeError): continue
        if actual is None or not math.isfinite(float(actual)): continue
        con.execute("UPDATE pregame_shadow SET actual=?,outcome=? WHERE game_id=? AND player_id=? AND stat=? AND line=?",
                    (float(actual),int(float(actual)>=L),gid,pid,stat,L))
    con.commit()
    def metrics(where):
        n,hit,p,b=con.execute("SELECT COUNT(*),AVG(outcome),AVG(probability),AVG((probability-outcome)*(probability-outcome)) FROM pregame_shadow WHERE outcome IS NOT NULL "+where).fetchone()
        return {"n":n,"hit":hit,"mean_p":p,"brier":b}
    n,base,cap=con.execute("""SELECT COUNT(*),AVG((probability-outcome)*(probability-outcome)),AVG((cap_probability-outcome)*(cap_probability-outcome))
      FROM pregame_shadow WHERE outcome IS NOT NULL AND cap_probability IS NOT NULL""").fetchone()
    return {"evaluated":metrics(""),"strict":metrics("AND strict=1"),"not_strict":metrics("AND strict=0"),
            "paired_cap":{"n":n,"base_brier":base,"cap_brier":cap},"note":"Cohortes observacionales; no equivalen a prueba causal. Escenario de cap no recalibrado."}
