"""Daily public-domain OpenFootball archive; preserve last good partitions."""
import json
import re
from pathlib import Path
from datetime import datetime, timezone
from concurrent.futures import ThreadPoolExecutor
import requests

ROOT=Path("data/history")
BASE="https://raw.githubusercontent.com/openfootball/football.json/master/"
# Match keys shared with history_model; additional league coverage.
CODES={"en.1":"E0","en.2":"E1","en.3":"E2","en.4":"E3",
"de.1":"D1","de.2":"D2","de.3":"D3","es.1":"SP1","es.2":"SP2",
"it.1":"I1","it.2":"I2","fr.1":"F1","fr.2":"F2","nl.1":"N1","pt.1":"P1",
"be.1":"B1","gr.1":"G1","sco.1":"SC0","tr.1":"T1","at.1":"AT1","at.2":"AT2",
"au.1":"AU1","eg.1":"EG1","ma.1":"MA1","dz.1":"DZ1","mx.1":"MX1",
"br.1":"BR1","br.2":"BR2","ar.1":"AR1","cn.1":"CN1","co.1":"CO1",
"jp.1":"JP1","mls":"MLS","uefa.cl":"CL"}
def read(path,default):
    try:return json.loads(path.read_text(encoding="utf-8"))
    except (OSError,ValueError):return default
def write(path,obj):
    path.parent.mkdir(parents=True,exist_ok=True)
    tmp=path.with_suffix(".tmp")
    tmp.write_text(json.dumps(obj,ensure_ascii=False,separators=(",",":"))+"\n",encoding="utf-8")
    tmp.replace(path)
def score(v):
    return isinstance(v,list) and len(v)==2 and all(type(x) is int and x>=0 for x in v)
def parse(payload,season,code,today):
    rows=[]
    if not isinstance(payload,dict):return rows
    for m in payload.get("matches",[]):
        if not isinstance(m,dict):continue
        date=m.get("date",""); h=m.get("team1");a=m.get("team2");s=m.get("score") or {}
        if not isinstance(s,dict):continue
        ft=s.get("ft");ht=s.get("ht")
        if not (isinstance(h,str) and isinstance(a,str) and h and a and score(ft)):continue
        if not re.fullmatch(r"\d{4}-\d{2}-\d{2}",str(date)) or date>=today:continue
        if s.get("et") is not None or s.get("p") is not None or s.get("pen") is not None:continue
        if not score(ht) or any(x>y for x,y in zip(ht,ft)):ht=None
        rows.append({"date":date,"home":h,"away":a,"ft":ft,"ht":ht,"season":season,"league":code,"source":"OpenFootball"})
    return rows
def main():
    now=datetime.now(timezone.utc);today=now.date().isoformat();y=now.year-(now.month<7)
    seasons=[f"{i}-{(i+1)%100:02d}" for i in range(y-2,y+1)]+[str(i) for i in range(now.year-2,now.year+1)]
    old=read(ROOT/"manifest.json",{})
    entries=dict(old.get("files",{}));errors=[]
    tasks=[]
    for season in seasons:
        try:
            r=requests.get("https://api.github.com/repos/openfootball/football.json/contents/"+season,timeout=20)
            if r.status_code==404:continue
            r.raise_for_status()
            names={x["name"] for x in r.json() if x.get("type")=="file"}
        except (requests.RequestException,ValueError,TypeError,KeyError):
            errors.append("directory:"+season);continue
        for name,code in CODES.items():
            basic=name+".json";full=name+"-full.json"
            if basic in names or full in names:
                # Prefer enriched file when available for halftime scores.
                filename=full if full in names else basic
                tasks.append((season,code,filename))
    def fetch(task):
        season,code,filename=task;rel=f"{season}/{filename}";p=ROOT/(code+"_"+season+".json")
        try:
            r=requests.get(BASE+rel,timeout=25);r.raise_for_status()
            rows=parse(r.json(),season,code,today)
            if not rows: return None
            prev=read(p,[])
            # Same team/date/league record is replaced by corrected source result.
            merged={(x["date"],x["home"],x["away"]):x for x in prev}
            for row in rows:
                k=(row["date"],row["home"],row["away"])
                if row["ht"] is None and k in merged and merged[k]["ft"]==row["ft"]:
                    row["ht"]=merged[k]["ht"]
                merged[k]=row
            result=sorted(merged.values(),key=lambda x:(x["date"],x["home"],x["away"]))
            write(p,result)
            return (p.name,{"source_url":BASE+rel,"rows":len(result),"half_rows":sum(x["ht"] is not None for x in result),"checked_at":today})
        except (requests.RequestException,ValueError,TypeError,KeyError,OSError):
            return ("error",rel)
    with ThreadPoolExecutor(max_workers=4) as pool:
        for result in pool.map(fetch,tasks):
            if result is None:continue
            k,v=result
            if k=="error":errors.append(v)
            else:entries[k]=v
    entries={k:v for k,v in entries.items() if (ROOT/k).is_file()}
    if not entries:raise SystemExit("No verified OpenFootball records; prior archive unchanged.")
    total=sum(v["rows"] for v in entries.values());half=sum(v["half_rows"] for v in entries.values())
    write(ROOT/"manifest.json",{"source":"OpenFootball (public domain)","checked_at":now.isoformat(),"files":entries,"rows":total,"half_rows":half,"errors":errors})
    print(f"OpenFootball archive: {total} results, {half} with half-time, {len(entries)} partitions, {len(errors)} errors")
if __name__=="__main__":main()
