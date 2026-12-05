"""Settle frozen pre-match forecasts using verified 90-minute results."""
from collections import defaultdict
from datetime import datetime, timezone, timedelta
from zoneinfo import ZoneInfo
from api_football import match_fixture

TZ=ZoneInfo("Europe/Istanbul")
MARKETS=("result","over_2_5","first_half_btts","second_half_btts","btts","total_goals","score")
def pair(score):
    if not isinstance(score,dict):return None
    h,a=score.get("home"),score.get("away")
    return (h,a) if type(h) is int and type(a) is int and min(h,a)>=0 else None

def settle(m,f):
    status=f.get("fixture",{}).get("status",{}).get("short")
    if status in {"CANC","ABD","AWD","WO"}:return {"status":"void"}
    if status not in {"FT","AET","PEN"}:return {"status":"pending"}
    scores=f.get("score") or {}
    ft=pair(scores.get("fulltime"))
    if ft is None and status=="FT":ft=pair(f.get("goals"))
    if ft is None:return {"status":"pending"}
    ht=pair(scores.get("halftime"))
    if ht and (ht[0]>ft[0] or ht[1]>ft[1]):ht=None
    h,a=ft
    actual={"result":"1" if h>a else "2" if a>h else "X","over_2_5":h+a>=3,
            "first_half_btts":bool(ht[0] and ht[1]) if ht else None,
            "second_half_btts":h>ht[0] and a>ht[1] if ht else None,"btts":h>0 and a>0,"total_goals":"0-1" if h+a<=1 else "2-3" if h+a<=3 else "4-5" if h+a<=5 else "6+","score":f"{h}-{a}"}
    predicted={}
    if m.get("model_status")=="ready":
        probs=[m.get(k) for k in ("home_win","draw","away_win")]
        if all(type(p) in (float,int) and 0<=p<=1 for p in probs):
            predicted["result"]=("1","X","2")[max(range(3),key=lambda i:probs[i])]
        for k in MARKETS[1:5]:
            p=m.get(k)
            if type(p) in (float,int) and 0<=p<=1:
                threshold=(m.get("half_ml",{}).get("halves",{}).get(k,{}) or {}).get("threshold",.5)
                predicted[k]=p>=threshold
        bands=m.get("total_goals")
        if isinstance(bands,dict) and bands and all(type(v) in (int,float) and 0<=v<=1 for v in bands.values()):
            predicted["total_goals"]=max(bands,key=bands.get)
        if m.get("predicted_score"):predicted["score"]=m["predicted_score"]
    checks={k:{"prediction":v,"actual":actual[k],"correct":v==actual[k]} for k,v in predicted.items() if actual[k] is not None}
    return {"status":"finished","source":"API-Football","score":actual["score"],"half_score":f"{ht[0]}-{ht[1]}" if ht else None,"checks":checks}

def update_performance(archive,af,now):
    # Batch by UTC date, newest first. Limit extra requests independently.
    pending=defaultdict(list)
    for m in archive:
        if m.get("settlement",{}).get("status") in {"finished","void"}:continue
        try:
            start=datetime.fromisoformat(m["kickoff"].replace("Z","+00:00"))
            if start+timedelta(minutes=100)>now:continue
            pending[start.date().isoformat()].append(m)
        except (KeyError,ValueError,TypeError):continue
    for day in sorted(pending,reverse=True)[:7]:
        fixtures=af.by_day.get(day) or af.request("fixtures",{"date":day,"timezone":"UTC"})
        for m in pending[day]:
            f=match_fixture(m,fixtures)
            if f:
                result=settle(m,f)
                if result["status"]!="pending":m["settlement"]=result
    print("Performance settled:",sum(m.get("settlement",{}).get("status")=="finished" for m in archive),"/",len(archive))

def selftest():
    m={"model_status":"ready","home_win":.6,"draw":.2,"away_win":.2,"over_2_5":.7,"first_half_btts":.2,"second_half_btts":.8,"predicted_score":"2-1"}
    f={"fixture":{"status":{"short":"PEN"}},"score":{"fulltime":{"home":2,"away":1},"halftime":{"home":1,"away":0}}}
    s=settle(m,f)
    assert s["score"]=="2-1" and all(v["correct"] for v in s["checks"].values())
    f["fixture"]["status"]["short"]="NS"
    assert settle(m,f)["status"]=="pending"
    f["fixture"]["status"]["short"]="FT";f["score"]["halftime"]=None
    assert "first_half_btts" not in settle(m,f)["checks"]
    assert not settle({"model_status":"insufficient"},f)["checks"]
    print("Performance settlement tests passed")
if __name__=="__main__":selftest()
