"""Season/competition goal timing summaries from API-Football (all venues)."""
from datetime import datetime, timezone, timedelta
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
    print("Goal minute normalization tests passed")
if __name__=="__main__":selftest()
