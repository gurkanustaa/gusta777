"""Season/competition goal timing summaries from API-Football (all venues)."""
from datetime import datetime, timezone, timedelta
from collections import defaultdict
from api_football import match_fixture
BANDS=("0-15","16-30","31-45","46-60","61-75","76-90","91-105","106-120")

def normalize(data,league,season,team,now):
    if not isinstance(data,dict):return None
    if (data.get("league") or {}).get("id")!=league or (data.get("league") or {}).get("season")!=season or (data.get("team") or {}).get("id")!=team:return None
    played=((data.get("fixtures") or {}).get("played") or {}).get("total")
    if type(played) is not int or played<1:return None
    goals=data.get("goals") or {}
    out={}
    for side in ("for","against"):
        info=goals.get(side) or {}
        minute=info.get("minute") or {}
        total=(info.get("total") or {}).get("total")
        if type(total) is not int or total<0:total=None
        values={}
        for band in BANDS:
            value=(minute.get(band) or {}).get("total")
            values[band]=value if type(value) is int and value>=0 else None
        # API may encode empty bands as null. Only fill zero when the complete
        # distribution reconciles to the independently reported season total.
        known=[x for x in values.values() if x is not None]
        if known and total is not None and sum(known)==total:
            values={k:0 if v is None else v for k,v in values.items()}
        if total==0 and isinstance(minute,dict) and minute and all(v in (0,None) for v in values.values()):
            values={k:0 for k in BANDS}
        out[side]=values
        out[side+"_total"]=total
    if not any(v is not None for side in ("for","against") for v in out[side].values()):return None
    return dict(league_id=league,season=season,team_id=team,matches=played,as_of=now.isoformat(),**out)

def cache_key(s):
    try:return (s["league_id"],s["season"],s["team_id"])
    except (KeyError,TypeError):return None

def cached_at(s):
    try:return datetime.fromisoformat(s["as_of"]).astimezone(timezone.utc)
    except (ValueError,TypeError,KeyError):return datetime.min.replace(tzinfo=timezone.utc)

def enrich(matches,af,previous,now):
    cache={}
    # Reuse normalized summaries only, never raw API payloads.
    for m in previous.get("matches",[]):
        for s in (m.get("goal_minutes") or {}).values():
            if not isinstance(s,dict):continue
            k=cache_key(s)
            if k and cached_at(s)>cached_at(cache.get(k,{})):cache[k]=s
    # All model/history requests finish first. Reserve remaining quota and
    # process upcoming fixtures chronologically, reusing per-team/league data.
    fetched=0;attempted=set()
    by_id={str(f.get("fixture",{}).get("id")):f for batch in af.by_day.values() for f in batch}
    for m in matches:
        f=by_id.get(str(m.get("api_fixture_id")))
        if not f:continue
        try:league,season=f["league"]["id"],f["league"]["season"]
        except (KeyError,TypeError):continue
        result={}
        for side in ("home","away"):
            try:team=f["teams"][side]["id"]
            except (KeyError,TypeError):continue
            k=(league,season,team);old=cache.get(k);age=now-cached_at(old or {})
            if k not in attempted and (not old or age>=timedelta(hours=12)):
                attempted.add(k)
                if af.enabled and af.calls<af.limit and (af.remaining is None or af.remaining>30):
                    data=af.request("teams/statistics",{"league":league,"season":season,"team":team})
                    fresh=normalize(data,league,season,team,now)
                    if fresh:cache[k]=fresh;fetched+=1
            s=cache.get(k)
            if s and timedelta(0)<=now-cached_at(s)<=timedelta(hours=48):result[side]=s
        if result:m["goal_minutes"]=result
    print("Goal minute summaries:",sum(bool(m.get("goal_minutes")) for m in matches),"/",len(matches),"| both teams:",sum(len(m.get("goal_minutes",{}))==2 for m in matches),"| fetched:",fetched)

def enrich_archive(archive,af,now):
    """Freeze existing snapshots; reconstruct missing ones through prior UTC day."""
    from history_model import dt
    from league_scope import approved
    pending=defaultdict(list)
    cache={}
    for m in archive:
        if not m.get("scope_active"):continue
        for s in (m.get("goal_minutes") or {}).values():
            if isinstance(s,dict) and s.get("through_date"):
                k=cache_key(s)
                if k:cache[(*k,s["through_date"])]=s
        if len(m.get("goal_minutes") or {})==2:continue
        try:pending[dt(m["kickoff"]).date().isoformat()].append(m)
        except (KeyError,ValueError,TypeError):continue
    attempted=set();fetched=0
    def available():
        return af.enabled and af.calls<af.limit and (af.remaining is None or af.remaining>30)
    for day,rows in sorted(pending.items(),reverse=True):
        if not available():break
        batch=af.by_day.get(day)
        if not batch:batch=af.request("fixtures",{"date":day,"timezone":"UTC"})
        for m in rows:
            f=match_fixture(m,batch or [])
            if not f or not approved(f.get("league") or {}):continue
            try:
                kickoff=dt(f["fixture"]["date"])
                # Confirm that a rescheduled or mismatched fixture is not used.
                if abs((kickoff-dt(m["kickoff"])).total_seconds())>5400:continue
                league,season=f["league"]["id"],f["league"]["season"]
                through=(kickoff.date()-timedelta(days=1)).isoformat()
            except (KeyError,TypeError,ValueError):continue
            result=dict(m.get("goal_minutes") or {})
            for side in ("home","away"):
                if side in result:continue
                try:team=f["teams"][side]["id"]
                except (KeyError,TypeError):continue
                k=(league,season,team,through)
                if k not in cache and k not in attempted and available():
                    attempted.add(k)
                    data=af.request("teams/statistics",{"league":league,"season":season,"team":team,"date":through})
                    fresh=normalize(data,league,season,team,now)
                    if fresh:
                        fresh["through_date"]=through
                        fresh["reconstructed"]=True
                        cache[k]=fresh;fetched+=1
                if k in cache:result[side]=cache[k]
            if result:m["goal_minutes"]=result
    active=[m for m in archive if m.get("scope_active")]
    print("Archive goal minute summaries:",sum(bool(m.get("goal_minutes")) for m in active),"/",len(active),"| both teams:",sum(len(m.get("goal_minutes",{}))==2 for m in active),"| fetched:",fetched)

def selftest():
    now=datetime(2026,12,5,tzinfo=timezone.utc)
    data={"league":{"id":39,"season":2026},"team":{"id":1},"fixtures":{"played":{"total":10}},"goals":{"for":{"total":{"total":4},"minute":{"0-15":{"total":2},"76-90":{"total":2}}},"against":{"total":{"total":5},"minute":{"0-15":{"total":1},"16-30":{"total":None}}}}}
    s=normalize(data,39,2026,1,now)
    assert s["for"]["16-30"]==0 and s["for"]["76-90"]==2
    assert s["against"]["16-30"] is None and s["against"]["0-15"]==1
    assert normalize(data,39,2026,2,now) is None
    assert normalize([],39,2026,1,now) is None
    data["fixtures"]["played"]["total"]=0
    assert normalize(data,39,2026,1,now) is None
    data["fixtures"]["played"]["total"]=10
    from types import SimpleNamespace
    import copy
    f={"fixture":{"id":100,"date":"2026-12-03T20:00:00Z"},"league":{"id":39,"season":2026,"country":"England","name":"Premier League"},"teams":{"home":{"id":1,"name":"A"},"away":{"id":2,"name":"B"}}}
    calls=[]
    def request(path,params):
        calls.append((path,params))
        d=copy.deepcopy(data);d["team"]["id"]=params["team"];return d
    af=SimpleNamespace(enabled=True,calls=0,limit=300,remaining=500,by_day={"2026-12-03":[f]},request=request)
    m={"scope_active":True,"api_fixture_id":100,"api_league_id":39,"league":"England · Premier League","home_team":"A","away_team":"B","kickoff":"2026-12-03T20:00:00Z"}
    enrich_archive([m],af,now)
    assert len(m["goal_minutes"])==2 and all(s["through_date"]=="2026-12-02" for s in m["goal_minutes"].values())
    assert len(calls)==2 and all(p["date"]=="2026-12-02" for _,p in calls)
    frozen=copy.deepcopy(m)
    enrich_archive([m],af,now)
    assert m==frozen and len(calls)==2
    print("Goal minute normalization and archive tests passed")
if __name__=="__main__":selftest()
