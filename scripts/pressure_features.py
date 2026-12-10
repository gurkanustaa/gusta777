"""Private normalized match-pressure cache, with explicit missing-value handling."""
from datetime import datetime,timezone,timedelta
from collections import defaultdict
import hashlib
import math
import os
import requests
import numpy as np

METRICS=("corners","shots","shots_on","box_shots","possession","xg","attacks","dangerous_attacks","passes","pass_pct","red_cards")
PERIODS=("full","first","second")
ALIASES={
 "corner kicks":"corners","corners":"corners","total shots":"shots","shots on goal":"shots_on","shots on target":"shots_on",
 "shots insidebox":"box_shots","shots inside box":"box_shots","ball possession":"possession","expected_goals":"xg","expected goals":"xg","xg":"xg",
 "attacks":"attacks","dangerous attacks":"dangerous_attacks","total passes":"passes","passes %":"pass_pct","red cards":"red_cards",
}
ADDITIVE=set(METRICS)-{"possession","pass_pct"}
WIDTH=len(METRICS)*len(PERIODS)*2+6

def numeric(v,k):
    try:
        if isinstance(v,bool) or v is None:return None
        x=float(str(v).strip().rstrip("%"))
        if not math.isfinite(x) or x<0:return None
        if k in {"possession","pass_pct"} and x>100:return None
        if k=="xg" and x>30:return None
        if x>2000:return None
        return x
    except (ValueError,TypeError):return None

def read_stats(items):
    out={}
    if not isinstance(items,list):return out
    for x in items:
        if not isinstance(x,dict):continue
        k=ALIASES.get(str(x.get("type","")).lower().strip())
        if k:
            v=numeric(x.get("value"),k)
            if v is not None:out[k]=v
    return out

def parse(data,home,away,half=False):
    """Only explicitly labelled periods. Never treat full-match stats as first-half stats."""
    out={}
    names={"full":("statistics","full","fulltime","full_time","all"),
           "first":("statistics_1st","statistics_1","statistics_first_half","first_half","firstHalf","first","1st","1"),
           "second":("statistics_2nd","statistics_2","statistics_second_half","second_half","secondHalf","second","2nd","2")}
    if not isinstance(data,list):return out
    for side in ("home","away"):
        team=home if side=="home" else away
        rows=[x for x in data if isinstance(x,dict) and (x.get("team") or {}).get("id")==team]
        if not rows:continue
        periods={}
        for row in rows:
            # Some responses expose period arrays inside the statistics object.
            stats=row.get("statistics")
            for period,keys in names.items():
                for key in keys:
                    value=row.get(key)
                    if isinstance(stats,dict) and key in stats:value=stats[key]
                    if isinstance(value,list):
                        # A separate explicitly labelled period row overrides the default full array.
                        tag=str(row.get("period",row.get("half",""))).lower()
                        dest=period
                        if key=="statistics" and tag:
                            if tag in ("1","1st","first","first_half","first half"):dest="first"
                            elif tag in ("2","2nd","second","second_half","second half"):dest="second"
                            elif tag not in ("0","full","all","fulltime","ft","false"):continue
                        parsed=read_stats(value)
                        if parsed and (half or dest=="full"):periods.setdefault(dest,{}).update(parsed)
        if half:
            full=periods.get("full",{});first=periods.get("first",{});second=periods.get("second",{}).copy()
            for k in ADDITIVE:
                if k not in second and k in full and k in first and full[k]>=first[k]:
                    second[k]=round(full[k]-first[k],6)
            if second:periods["second"]=second
        if periods:out[side]=periods
    return out

def merge(a,b):
    result={}
    for side in ("home","away"):
        periods={}
        for p in PERIODS:
            v={**(a.get(side,{}).get(p,{}) or {}),**(b.get(side,{}).get(p,{}) or {})}
            if v:periods[p]=v
        if periods:result[side]=periods
    return result

def coverage(data,p):
    return all(any(k in data.get(side,{}).get(p,{}) for k in ("corners","shots","shots_on","possession")) for side in ("home","away"))

class Cache:
    def __init__(self):
        self.url=os.getenv("SUPABASE_URL","").rstrip("/")
        key=os.getenv("SUPABASE_SECRET_KEY","").strip()
        self.enabled=bool(self.url and key)
        self.session=requests.Session()
        self.session.headers.update({"apikey":key,"Content-Type":"application/json"})
        if key and not key.startswith("sb_secret_"):self.session.headers["Authorization"]="Bearer "+key
    def rpc(self,name,data):
        r=self.session.post(self.url+"/rest/v1/rpc/"+name,json=data,timeout=75)
        if not r.ok:raise RuntimeError("Pressure cache HTTP "+str(r.status_code))
        return r.json()
    def get(self,ids):
        out={}
        if not self.enabled:return out
        for i in range(0,len(ids),500):
            rows=self.rpc("football_ml_stats_get",{"p_ids":ids[i:i+500]})
            if isinstance(rows,list):
                for row in rows:out[int(row["fixture_id"])]=row
        return out
    def put(self,rows):
        if not self.enabled or os.getenv("FOOTBALL_SHADOW_VALIDATION") == "1":return
        for i in range(0,len(rows),200):
            self.rpc("football_ml_stats_put",{"p_rows":rows[i:i+200]})

def collect_pressure(af,history,now):
    """Incremental balanced backfill, batch 20 full-match fixtures per request."""
    cache=Cache();ids=[r[0] for r in history];data={}
    try:data=cache.get(ids)
    except Exception as e:print("Pressure cache read:",type(e).__name__)
    by_id={r[0]:r for r in history}
    data={i:v for i,v in data.items() if i in by_id and int(v.get("league_id",0))==by_id[i][2]}
    start=af.calls;dirty={};shape=set()
    def ok():return af.enabled and af.calls<af.limit-15 and af.calls-start<100 and (af.remaining is None or af.remaining>100)
    def due(i,field):
        v=data.get(i,{}).get(field)
        try:return not v or now-datetime.fromisoformat(v.replace("Z","+00:00"))>timedelta(days=21)
        except (ValueError,TypeError):return True
    def save(r,patch,field):
        i,t,l,s,h,a=r[:6];old=data.get(i,{})
        row={"fixture_id":i,"kickoff":t.isoformat(),"league_id":l,"payload":merge(old.get("payload",{}),patch),"full_checked_at":old.get("full_checked_at"),"half_checked_at":old.get("half_checked_at")}
        row[field]=now.isoformat();data[i]=row;dirty[i]=row
    def stable(r):
        # Stable interleaving across date and league; no use of target outcome.
        return hashlib.sha256(str(r[0]).encode()).digest()
    full=[r for r in history if not coverage(data.get(r[0],{}).get("payload",{}),"full") and due(r[0],"full_checked_at")]
    full.sort(key=stable)
    for j in range(0,min(len(full),1200),20):
        if not ok() or af.calls-start>=60:break
        block=full[j:j+20];lookup={r[0]:r for r in block}
        result=af.request("fixtures",{"ids":"-".join(str(r[0]) for r in block),"timezone":"UTC"},capture_history=False)
        if not af.last_ok:continue
        seen=set()
        for f in result:
            try:
                i=int(f["fixture"]["id"]);r=lookup[i]
                if f["fixture"]["status"]["short"]!="FT" or int(f["league"]["id"])!=r[2] or f["teams"]["home"]["id"]!=r[4] or f["teams"]["away"]["id"]!=r[5]:continue
                save(r,parse(f.get("statistics"),r[4],r[5]),"full_checked_at");seen.add(i)
            except (KeyError,TypeError,ValueError):continue
    # Half endpoint is available from season 2024 and costs one call per fixture.
    half=[r for r in history if r[3]>=2024 and coverage(data.get(r[0],{}).get("payload",{}),"full") and not all(coverage(data.get(r[0],{}).get("payload",{}),p) for p in ("first","second")) and due(r[0],"half_checked_at")]
    half.sort(key=stable)
    for r in half[:40]:
        if not ok():break
        result=af.request("fixtures/statistics",{"fixture":r[0],"half":"true"},capture_history=False)
        if not af.last_ok:continue
        for item in result:
            if isinstance(item,dict):shape.update(str(k) for k in item.keys() if k!="team")
        save(r,parse(result,r[4],r[5],half=True),"half_checked_at")
    try:cache.put(list(dirty.values()))
    except Exception as e:print("Pressure cache write:",type(e).__name__)
    stats={i:v.get("payload",{}) for i,v in data.items() if v.get("payload")}
    report={"full_matches":sum(coverage(x,"full") for x in stats.values()),"first_half_matches":sum(coverage(x,"first") for x in stats.values()),"second_half_matches":sum(coverage(x,"second") for x in stats.values()),"cached_matches":len(stats),"requests":af.calls-start,"persistent_cache":cache.enabled,"metric_coverage":{p:{k:sum(all(k in x.get(side,{}).get(p,{}) for side in ("home","away")) for x in stats.values()) for k in METRICS} for p in PERIODS}}
    print("Pressure coverage:",report,"| half response field names:",sorted(shape))
    return stats,report

def vector(data,home,goals):
    side="home" if home else "away";other="away" if home else "home"
    out=[]
    for p in PERIODS:
        for s in (side,other):
            v=data.get(s,{}).get(p,{})
            out.extend(v.get(k,np.nan) for k in METRICS)
    # Explicit scoreless pressure signals per half and full match.
    for p,g in zip(PERIODS,(goals[0]+goals[2],goals[0],goals[2])):
        d=data.get(side,{}).get(p,{})
        for k in ("corners","shots_on"):
            v=d.get(k)
            out.append(float(v) if v is not None and g==0 else 0. if v is not None else np.nan)
    return out

def summarize(rows,n):
    a=np.asarray(list(rows)[-n:],dtype=float)
    if not len(a):return [0.] + [np.nan]*WIDTH*2
    valid=np.isfinite(a);counts=valid.sum(axis=0)
    means=np.divide(np.nansum(a,axis=0),counts,out=np.full(WIDTH,np.nan),where=counts>0)
    return [len(a)]+means.tolist()+(counts/len(a)).tolist()

def selftest():
    def stat(t,v):return {"type":t,"value":v}
    rows=[{"team":{"id":1},"statistics":[stat("Corner Kicks",8),stat("Ball Possession","60%")],"statistics_1st":[stat("Corner Kicks",3),stat("Ball Possession","58%")]} ,{"team":{"id":2},"statistics":[stat("Corner Kicks",2)],"statistics_1st":[stat("Corner Kicks",1)]}]
    s=parse(rows,1,2,True)
    assert s["home"]["second"]["corners"]==5 and "possession" not in s["home"]["second"]
    assert s["home"]["first"]["possession"]==58
    assert parse(rows,1,2)["home"].keys()=={"full"}
    assert numeric(None,"corners") is None and numeric("120%","possession") is None
    assert len(vector(s,True,(0,1,1,0)))==WIDTH
    assert len(summarize([vector(s,True,(0,1,1,0))],5))==1+2*WIDTH
    print("Pressure normalization and missing-value tests passed")
if __name__=="__main__":selftest()
