"""Quota-aware API-Football provider. Raw responses stay in memory."""
import os
import time
import re
from difflib import SequenceMatcher
from collections import defaultdict
from functools import lru_cache
from datetime import datetime, timezone, timedelta
import requests
from league_scope import approved

BASE="https://v3.football.api-sports.io/"
# Conservative normalization for provider naming differences. Keep age, reserve
# and gender markers; never treat a youth team as its senior counterpart.
COUNTRIES={"myanmar":"myanmar","lubnan":"lebanon","iran":"iran","irak":"iraq","urdun":"jordan","umman":"oman","bahreyn":"bahrain","arnavutluk":"albania","romanya":"romania","ispanya":"spain","bolivya":"bolivia","guatemala":"guatemala","honduras":"honduras","avustralya":"australia","gurcistan":"georgia","bulgaristan":"bulgaria","hindistan":"india","suudi arabistan":"saudi arabia","hirvatistan":"croatia","endonezya":"indonesia","tayland":"thailand","montenegro":"montenegro","misir":"egypt","etiyopya":"ethiopia","katar":"qatar","guney afrika":"south africa","cezayir":"algeria","ruanda":"rwanda","rusya":"russia","azerbaycan":"azerbaijan","belarus":"belarus","nijerya":"nigeria","botswana":"botswana","malta":"malta","ingiltere":"england","galler":"wales","portekiz":"portugal","kolombiya":"colombia","japonya":"japan","turkiye":"turkey"}
ALIASES={"yeni zelanda":"new zealand","filipinler":"philippines","arnavutluk":"albania","tayland":"thailand","cin":"china","malavi":"malawi","tanzanya":"tanzania","kenya":"kenya","cezayir":"algeria","nijerya":"nigeria","ispanya":"spain","venezuela":"venezuela","almanya":"germany","peru":"peru","arjantin":"argentina","uruguay":"uruguay","slavya sofya":"slavia sofia","shabab al ordon":"shabab al ordon","tampines rov":"tampines rovers","matsumoto y":"matsumoto yamaga","ska khabaro":"ska khabarovsk","nassaji ma":"nassaji mazandaran"}
def name_parts(value):
    from history_model import teamkey
    k=teamkey(value)
    k=re.sub(r"\b(?:utd)\b","united",k)
    k=re.sub(r"\b(?:rov)\b","rovers",k)
    k=re.sub(r"\b(?:club deportivo|deportivo club|football club|sport club|scsc|club|cd|nk|hnk|kf|ac|af|sk|pfc)\b"," ",k)
    k=teamkey(" ".join(k.split()))
    return ALIASES.get(k,k)

def category(value):
    from history_model import key
    k=key(value)
    age=re.search(r"\bu\s?(1[5-9]|2[0-3])\b",k)
    women=bool(re.search(r"\b(women|woman|feminine|femenino|feminino|kadinlar|kadin|ladies|w|k)\b",k))
    return (age.group(1) if age else None,women)

def compatible(m,f):
    from history_model import key
    league=key(m.get("league"))
    source=f.get("league") or {}
    names=" ".join(str(x or "") for x in (source.get("name"),f["teams"]["home"]["name"],f["teams"]["away"]["name"]))
    age,women=category(league+" "+m["home_team"]+" "+m["away_team"])
    age2,women2=category(names)
    if age!=age2 or women!=women2:return False
    for prefix,country in sorted(COUNTRIES.items(),key=lambda p:-len(p[0])):
        if league==prefix or league.startswith(prefix+" "):
            actual=key(source.get("country"))
            if actual!=country and not (country=="turkey" and actual=="turkiye"):return False
            break
    return True

def similarity(a,b):
    a,b=name_parts(a),name_parts(b)
    # Gender marker is independently verified above.
    a=re.sub(r"\b(?:women|w|k)\b","",a).strip()
    b=re.sub(r"\b(?:women|w|k)\b","",b).strip()
    a,b=ALIASES.get(a,a),ALIASES.get(b,b)
    reserve=lambda x:bool(re.search(r"\b(?:b|ii|reserves|reserve)\b$",x))
    if reserve(a)!=reserve(b):return 0.0
    if not a or not b:return 0.0
    if a==b:return 1.0
    # A shortened club name must contain at least 5 characters and be a whole-word prefix.
    if min(len(a),len(b))>=5 and (a.startswith(b+" ") or b.startswith(a+" ")):
        return .93
    if min(len(a),len(b))<6:return 0.0
    return SequenceMatcher(None,a,b).ratio()

def match_fixture(m,fixtures):
    from history_model import dt
    # An ID previously verified during fixture discovery is authoritative.
    fid=m.get("api_fixture_id")
    if fid is not None:
        matches=[f for f in fixtures if str(f.get("fixture",{}).get("id"))==str(fid)]
        if len(matches)!=1:return None
        f=matches[0]
        try:
            if m.get("api_league_id") is not None and str(m["api_league_id"])!=str(f["league"]["id"]):
                return None
            home=similarity(m["home_team"],f["teams"]["home"]["name"])
            away=similarity(m["away_team"],f["teams"]["away"]["name"])
            return f if min(home,away)>=.86 and compatible(m,f) else None
        except (KeyError,TypeError,ValueError):return None
    scored=[]
    for f in fixtures:
        try:
            if abs((dt(f["fixture"]["date"])-dt(m["kickoff"])).total_seconds())>5400 or not compatible(m,f):continue
            h=similarity(m["home_team"],f["teams"]["home"]["name"])
            a=similarity(m["away_team"],f["teams"]["away"]["name"])
            # Require two strong names, and at least one exact normalized name
            # for non-exact matches. Ambiguity is deliberately left unresolved.
            if min(h,a)<.86 or (min(h,a)<1 and max(h,a)<.999):continue
            scored.append(((h+a)/2,f))
        except (KeyError,TypeError,ValueError):continue
    scored.sort(key=lambda x:x[0],reverse=True)
    if not scored or (len(scored)>1 and scored[0][0]-scored[1][0]<.06):return None
    return scored[0][1]

class ApiFootball:
    def __init__(self):
        self.token=os.getenv("API_FOOTBALL_TOKEN","").strip()
        self.enabled=bool(self.token)
        self.errors=set()
        self.session=requests.Session()
        self.remaining=None
        self.calls=0
        self.limit=7
        self.interval=6.5
        self.matched=0
        self.daily_limit=None
        self.last=0.0
        self.index=defaultdict(list)
        self.by_day=defaultdict(list)
        self.loaded_days=set()
        self.successful_days=set()
        self.last_ok=False
        self.history_results={}
        self.unmatched=0
        self.insufficient=0
        self.checked=False
        self.allowed_seasons=None
        self.plan_blocked=False
        self.plan_name=None

    def request(self,path,params=None,capture_history=True):
        self.last_ok=False
        if not self.enabled:return []
        if self.calls>=self.limit:
            self.errors.add("API-Football run budget exhausted")
            return []
        if self.remaining is not None and self.remaining<=0:return []
        time.sleep(max(0,self.interval-(time.monotonic()-self.last)))
        self.last=time.monotonic()
        self.calls+=1
        try:
            r=self.session.get(BASE+path,params=params or {},headers={"x-apisports-key":self.token},timeout=25)
            header=r.headers.get("x-ratelimit-requests-remaining")
            try:
                minute_limit=int(r.headers.get("x-ratelimit-limit","0"))
                if minute_limit>0:self.interval=max(0.8,65/minute_limit)
            except ValueError:pass
            if header is not None:
                try:self.remaining=int(header)
                except ValueError:pass
            if r.status_code!=200:
                self.errors.add("API-Football HTTP "+str(r.status_code))
                if r.status_code in (401,403,429):self.enabled=False
                return []
            j=r.json()
            errors=j.get("errors")
            if errors:
                keys=set(errors) if isinstance(errors,dict) else set()
                if "plan" in keys:
                    message=str(errors.get("plan",""))
                    # Log only season bounds, never arbitrary provider messages or credentials.
                    years=[int(y) for y in re.findall(r"\b20\d{2}\b",message)]
                    if len(set(years))>=2 and max(years)-min(years)<=20:
                        self.allowed_seasons=(min(years),max(years))
                        print("API-Football reported season years:",self.allowed_seasons)
                    else:
                        self.plan_blocked=True
                    self.errors.add("API-Football season/plan restriction")
                else:
                    self.errors.add("API-Football request rejected")
                if keys & {"token","requests","rateLimit"}:self.enabled=False
                return []
            data=j.get("response",[])
            if path=="status":
                if not isinstance(data,dict):return []
                req=data.get("requests") or {}
                sub=data.get("subscription") or {}
                self.plan_name=str(sub.get("plan","")).lower()
                plan=self.plan_name if self.plan_name in {"free","pro","ultra","mega"} else "other/unknown"
                print("API-Football subscription:",plan)
                if type(req.get("limit_day")) is int and type(req.get("current")) is int:
                    self.daily_limit=req["limit_day"]
                    self.remaining=max(0,self.daily_limit-req["current"])
                    # Paid plans: budget up to 300 requests per refresh; reserve daily headroom.
                    if self.daily_limit>100 and self.plan_name!="free":
                        self.limit=min(300,max(7,self.daily_limit//16))
                    print("API-Football daily limit:",self.daily_limit,"| run budget:",self.limit)
                if self.remaining is None:
                    self.enabled=False
                    self.errors.add("API-Football quota not verified")
                print("API-Football connection: HTTP 200; daily requests remaining:",self.remaining)
                return []
            if (j.get("paging") or {}).get("total",1)>1:
                self.errors.add("API-Football incomplete paginated result")
                return []
            if path=="teams/statistics":
                self.last_ok=isinstance(data,dict) and bool(data)
                return data if self.last_ok else {}
            if not isinstance(data,list):return []
            self.last_ok=True
            if capture_history and path=="fixtures" and (params or {}).get("status")=="FT":
                for f in data:
                    try:
                        if not approved(f["league"]) or f["fixture"]["status"]["short"]!="FT":continue
                        ft=f.get("score",{}).get("fulltime") or f.get("goals") or {}
                        ht=f.get("score",{}).get("halftime") or {}
                        h,a=ft.get("home"),ft.get("away")
                        if type(h) is not int or type(a) is not int or min(h,a)<0:continue
                        hh,ah=ht.get("home"),ht.get("away")
                        half=f"{hh}-{ah}" if type(hh) is int and type(ah) is int and 0<=hh<=h and 0<=ah<=a else None
                        fid=f["fixture"]["id"];league=f["league"]
                        self.history_results[fid]={"match_id":"af:"+str(fid),"api_fixture_id":fid,"api_league_id":league.get("id"),"scope_active":True,"league":str(league.get("country") or "")+" · "+league["name"],"home_team":f["teams"]["home"]["name"],"away_team":f["teams"]["away"]["name"],"kickoff":f["fixture"]["date"],"upcoming":False,"settlement":{"status":"finished","score":f"{h}-{a}","half_score":half}}
                    except (KeyError,ValueError,TypeError):continue
            return data
        except (requests.RequestException,ValueError,TypeError):
            self.errors.add("API-Football connection error")
            return []

    def prepare(self,matches):
        from history_model import teamkey,dt
        if not self.enabled:return
        if not self.checked:
            self.checked=True
            self.request("status")
            if self.remaining is None:self.enabled=False
        # All games for each UTC date in one request; avoid ambiguous names.
        for day in sorted({dt(m["kickoff"]).date().isoformat() for m in matches}):
            if self.plan_blocked:break
            if day in self.loaded_days:continue
            self.loaded_days.add(day)
            batch=self.request("fixtures",{"date":day,"timezone":"UTC"})
            if self.last_ok:self.successful_days.add(day)
            for f in batch:
                try:
                    h,a=f["teams"]["home"],f["teams"]["away"]
                    k=(teamkey(h["name"]),teamkey(a["name"]))
                    self.index[k].append(f)
                    self.by_day[day].append(f)
                except (KeyError,TypeError):continue

        print("API-Football indexed fixtures:",sum(len(v) for v in self.index.values()))

    @lru_cache(maxsize=256)
    def league_history(self,league,season):
        if self.plan_blocked:return []
        if self.allowed_seasons and not self.allowed_seasons[0]<=season<=self.allowed_seasons[1]:
            return []
        return self.request("fixtures",{"league":league,"season":season,"status":"FT","timezone":"UTC"})

    @lru_cache(maxsize=512)
    def team_history(self,team,league,season):
        # API supports team + last; use only finished, regular-time results.
        return self.request("fixtures",{"team":team,"league":league,"season":season,"status":"FT","timezone":"UTC"})

    @lru_cache(maxsize=512)
    def all_team_history(self,team,season):
        return self.request("fixtures",{"team":team,"season":season,"status":"FT","timezone":"UTC"})

    def forecast(self,m,cutoff,tier=1):
        from history_model import dt,record,forecast,unavailable
        if not self.enabled:return None
        day=dt(m["kickoff"]).date().isoformat()
        f=match_fixture(m,self.by_day.get(day,[]))
        if not f:
            self.unmatched+=1
            return None
        self.matched+=1
        league=f["league"]["id"];season=f["league"]["season"]
        h,a=str(f["teams"]["home"]["id"]),str(f["teams"]["away"]["id"])
        records={}
        def ingest(rows):
            for row in rows:
                try:
                    if row["fixture"]["status"]["short"]!="FT" or row["league"]["season"]!=season or not approved(row["league"]):continue
                    if tier<3 and row["league"]["id"]!=league:continue
                    gh,ga=row["goals"]["home"],row["goals"]["away"]
                    if type(gh) is not int or type(ga) is not int:continue
                    ht=row["score"].get("halftime") or {}
                    hh,ah=ht.get("home"),ht.get("away")
                    if type(hh) is not int or type(ah) is not int:hh=ah=None
                    ph,pa=row["teams"]["home"],row["teams"]["away"]
                    r=record(str(ph["id"]),str(pa["id"]),gh,ga,hh,ah,dt(row["fixture"]["date"]),"API-Football",str(row["league"]["id"]),ph["name"],pa["name"])
                    if r and r["date"]<cutoff:records[row["fixture"]["id"]]=r
                except (KeyError,ValueError,TypeError):continue
        if tier<3:
            ingest(self.league_history(league,season))
        else:
            for team in (h,a):ingest(self.all_team_history(team,season))
        def count(team,side,half=False):
            return sum(r[side]==team and (not half or r["hh"] is not None) for r in records.values())
        if tier<3:
            for team,side in ((h,"home"),(a,"away")):
                if not records or count(team,side)<1:
                    ingest(self.team_history(team,league,season))
        if not records:
            self.insufficient+=1
            return unavailable("API-Football fikstürü eşleşti, geçmiş maç bulunamadı.")
        result=forecast(list(records.values()),h,a,cutoff,"API-Football",names=(m["home_team"],m["away_team"]),tier=tier)
        if result["model_status"]!="ready":self.insufficient+=1
        for k in ("history_home","history_away"):
            if result.get(k):result[k]["recent"]=[]
        return result

def selftest_matching():
    m={"league":"İngiltere Premier Lig","home_team":"Manchester Utd","away_team":"Arsenal","kickoff":"2026-12-03T19:00:00Z"}
    def fixture(home,away,league="Premier League",country="England",date="2026-12-03T19:00:00Z"):
        return {"fixture":{"date":date},"league":{"name":league,"country":country},"teams":{"home":{"name":home},"away":{"name":away}}}
    good=fixture("Manchester United","Arsenal")
    assert match_fixture(m,[good])==good
    assert match_fixture(m,[good,good]) is None
    assert match_fixture(m,[fixture("Manchester United","Arsenal",country="Spain")]) is None
    assert match_fixture(m,[fixture("Manchester United","Arsenal",league="U20 League")]) is None
    assert match_fixture(m,[fixture("Manchester United","Arsenal",date="2026-12-03T23:00:00Z")]) is None
    good["fixture"]["id"]=12
    good["league"]["id"]=39
    with_id={**m,"api_fixture_id":12,"api_league_id":39}
    assert match_fixture(with_id,[good])==good
    assert match_fixture({**with_id,"api_league_id":40},[good]) is None
    assert match_fixture({**with_id,"away_team":"Chelsea"},[good]) is None
    assert similarity("Villarreal B","Villarreal")==0.0
    assert similarity("Yeni Zelanda (K)","New Zealand W")==1.0
    print("API-Football matching tests passed")
