from datetime import datetime, timedelta, timezone, date
import json
import sqlite3
import pytest
import numpy as np
from statsia import pregame as P, nba_model as M, today, db, cycle

NOW=datetime(2026,12,23,20,0,tzinfo=timezone.utc)
START=(NOW+timedelta(hours=2)).isoformat()
PLAYER={"name":"Example Athlete","espn_id":"123"}
TEAM={"name":"San Antonio Spurs","abbr":"SAS","id":"24"}
GAME={"espn_id":"99","start_time":START}

def ctx():
    return {"checked_at":NOW.isoformat(),"news_ok":True,"news_checked_at":NOW.isoformat(),
            "restriction":{"status":"unknown","cap":None},"lineup":{"status":"unknown"}}

@pytest.mark.parametrize("stat,line,vals,expected",[
    ("pts",20,[20]*10,True),("pts",20,[20]*9+[18],True),("pts",20,[20]*9+[17],False),
    ("pts",20,[20]*8+[19,19],False),("reb",12,[12]*9+[11],True),("reb",12,[12]*9+[10],False),
    ("pra",40,[40]*9+[38],True),("ast",5,[5]*9+[None],False),("3pm",2,[2]*9,False),
    ("pts",20,[20]*9+[float("nan")],False)])
def test_strict_consistency(stat,line,vals,expected):
    assert P.consistency(vals,line,stat)["eligible"] is expected

def test_status_only_worsens_with_verified_notice():
    c,st=P.context(PLAYER,TEAM,GAME,{},[],NOW,{"status":"Questionable","detail":"Test"})
    assert c["report_status"]=="Questionable" and st["status"]=="Questionable"
    r={"player_id":"nba:123","game_id":"nba:99","team":"SAS","at":NOW.isoformat(),"cap":None,
       "status":"confirmed_out","source":"Test only","url":"https://example.com/test","evidence":"Synthetic"}
    assert P.context(PLAYER,TEAM,GAME,{},[r],NOW,{})[1]["status"]=="Out"

def test_not_listed_is_not_confirmed_unrestricted():
    c,_=P.context(PLAYER,TEAM,GAME,{},[],NOW,{})
    assert c["report_status"]=="not_listed" and c["restriction"]["status"]=="unknown"
    assert P.health_checks(c,"available",True,32,[32]*10,1,.8)

def test_pregame_source_failure_never_reaches_the_critic(monkeypatch):
    seen=[]
    monkeypatch.setattr(P,"get_json",lambda *a,**k: (_ for _ in ()).throw(P.SourceError("caida")))
    monkeypatch.setattr(P,"_read_cache",lambda: {}); monkeypatch.setattr(P,"_save_cache",lambda c: None)
    g={"espn_id":"99","start_time":START,"state":"pre","home":TEAM,"away":{"id":"17","abbr":"BKN","name":"Brooklyn Nets"}}
    P.collect([g],seen,NOW)
    assert seen and all(not x["ok"] and x["pregame"] for x in seen)

def test_window_notice_is_one_message_for_top5_games(monkeypatch):
    got=[]
    monkeypatch.setattr(cycle,"_send",lambda topic,title,body,url=None: got.append((title,body)) or True)
    at=(datetime.now(timezone.utc)+timedelta(minutes=50)).isoformat()
    top=[{"league":"nba","game_id":f"nba:{i}","player_id":f"nba:p{i}","stat":"pts","start_time":at,
          "team":{"abbr":f"T{i}"},"opp":{"abbr":"X"}} for i in range(3)]
    r={"day":"2026-12-23","top":top,"events":[],"games":[]}; st={"sent":{"day":"2026-12-23","top5":True}}
    cycle.notify(r,st,False); cycle.notify(r,st,False)
    assert len(got)==1 and all(f"T{i}" in got[0][1] for i in range(3))

def article(text,at=NOW):
    return {"headline":text,"description":"","published":at.isoformat(),"links":{"web":{"href":"https://www.espn.com/nba/story/_/id/1/test"}}}

def test_news_cap_requires_player_today_and_certainty():
    a=P.article_evidence(article("Example Athlete will be limited to 25 minutes tonight"),PLAYER,START,NOW)
    assert a["status"]=="reported_cap" and a["cap"]==25
    for t in ("Other Athlete will be limited to 25 minutes tonight; Example Athlete is available",
              "Example Athlete might be limited to 25 minutes tonight","Example Athlete will be limited to 25 minutes yesterday"):
        assert P.article_evidence(article(t),PLAYER,START,NOW) is None
    assert P.article_evidence(article("Example Athlete will be limited to 25 minutes tonight",NOW-timedelta(days=1)),PLAYER,START,NOW) is None

def test_verified_exact_identity_and_time():
    r={"player_id":"nba:123","game_id":"nba:99","team":"SAS","at":NOW.isoformat(),"cap":25,
       "status":"confirmed_cap","source":"Test only","url":"https://example.com/test","evidence":"Synthetic"}
    assert len(P.verified_record([r],"nba:123","nba:99","SAS",START,NOW))==1
    for bad in (dict(r,game_id="nba:98"),dict(r,at=(NOW+timedelta(minutes=1)).isoformat()),dict(r,cap=60),dict(r,url="http://example.com/test")):
        assert P.verified_record([bad],"nba:123","nba:99","SAS",START,NOW)==[]

def test_lineup_does_not_use_postgame_or_partial():
    data={"header":{"competitions":[{"status":{"type":{"state":"pre"}}}]},
          "boxscore":{"players":[{"team":{"id":"24"},"statistics":[{"athletes":[{"athlete":{"id":str(i)},"starter":True} for i in range(5)]}]}]}}
    assert len(P.lineup_from_summary(data,"24"))==5
    assert P.lineup_from_summary(data,"25")==[]
    data["header"]["competitions"][0]["status"]["type"]["state"]="post"
    assert P.lineup_from_summary(data,"24")==[]

def test_cap_monotonically_reduces_probability():
    for L in (8,12,20,40):
        p=float(M.prob_at_least_exact(.8,32,6,8,L))
        cap25=M.prob_at_least_capped(.8,32,6,8,L,25)
        cap15=M.prob_at_least_capped(.8,32,6,8,L,15)
        assert 0 <= cap15 <= cap25 <= p+1e-12
        assert M.prob_at_least_capped(.8,32,6,8,L,48)==pytest.approx(p)

def test_freshness_and_health():
    c=ctx()
    assert P.fresh(c,NOW)
    assert not P.fresh(c,NOW+timedelta(minutes=11))
    assert P.health_checks(c,"available",False,32,[32]*10,1,.8)==[]
    assert P.health_checks(c,"available",True,32,[32]*10,1,.8)
    assert P.health_checks(c,"available",False,20,[32]*10,1,.8)
    assert P.health_checks(c,"available",False,32,[32]*10,.90,.8)
    c["restriction"]={"status":"reported_cap","cap":25}
    assert P.health_checks(c,"available",False,32,[32]*10,1,.8)

def test_shadow_freezes_and_settles(tmp_path):
    con=db.connect(tmp_path/"history.db")
    c={"game_id":"nba:99","player_id":"nba:123","start_time":START,"stats":{"reb":{"line":12}},
       "pregame":{**ctx(),"scenarios":{"reb":{"12":{"base_p":.8,"blockers":[],"cap_p":.55}}},"strict":{}}}
    P.evaluate_shadow(con,[c],date(2026,12,23),NOW)
    c["pregame"]["scenarios"]["reb"]["12"]["base_p"]=.95
    P.evaluate_shadow(con,[c],date(2026,12,23),NOW+timedelta(minutes=1))
    db.upsert(con,"games",[{"id":"nba:99","league":"nba","season":2027,"status":"final","box_loaded":1}])
    db.upsert(con,"player_games",[{"game_id":"nba:99","player_id":"nba:123","dnp":0,"stats":json.dumps({"reb":10})}])
    res=P.evaluate_shadow(con,[c],date(2026,12,23),NOW+timedelta(hours=4))
    assert res["evaluated"]["n"]==1 and res["evaluated"]["hit"]==0
    assert res["evaluated"]["mean_p"]==pytest.approx(.8)
    assert res["paired_cap"]["cap_brier"]==pytest.approx(.55**2)

def test_news_status_change_alert_deduplicates(monkeypatch):
    monkeypatch.setattr(cycle,"_send",lambda *a,**k: True)
    result={"day":"2026-12-23","top":[],"events":[],"games":[],"pregame":{"alerts":[
        {"game_id":"nba:99","player_id":"nba:123","name":"Test","status":"reported_cap","cap":25}]}}
    st={}
    assert len(cycle.notify(result,st,True))==1
    assert cycle.notify(result,st,False)==[]
    result["pregame"]["alerts"][0]["cap"]=20
    assert len(cycle.notify(result,st,False))==1

def test_integration_synthetic_nba_predict(monkeypatch):
    from test_nba_model import mini_league
    from statsia import espn
    h=mini_league(60)
    h["player_id"]="nba:"+h["player_id"]; h["team"]="nba:"+h["team"]; h["opp"]="nba:"+h["opp"]
    h["game_id"]="nba:"+h["game_id"]
    monkeypatch.setattr(M,"load",lambda con:h)
    now=NOW
    teams={"A":{"id":"A","abbr":"A","name":"Team A"},"B":{"id":"B","abbr":"B","name":"Team B"}}
    g={"espn_id":"testgame","start_time":START,"state":"pre","home":teams["A"],"away":teams["B"]}
    monkeypatch.setattr(espn,"scoreboard",lambda *a:[g])
    monkeypatch.setattr(espn,"injuries",lambda *a:{"else":{"status":"Out"}})
    monkeypatch.setattr(espn,"roster",lambda lg,t:[{"espn_id":f"{t}{i}","name":f"Player {t}{i}","position":"G" if i<3 else "F" if i<6 else "C"} for i in range(8)])
    monkeypatch.setattr(P,"collect",lambda *a:({t:{"ok":True,"checked_at":now.isoformat(),"articles":[]} for t in teams},[],now))
    cards,cov,gm=today.analyze_nba(None,date(2026,12,23),[],[])
    assert cov["analyzed"]>0 and cards
    assert all("pregame" in c and "scenarios" in c["pregame"] for c in cards)
    assert all("blockers" in c["pregame"]["scenarios"]["reb"][str(c["stats"]["reb"]["line"])] for c in cards)
