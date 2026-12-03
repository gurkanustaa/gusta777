"""Quota-aware API-Football provider. Raw responses stay in memory."""
import os
import time
import re
from collections import defaultdict
from functools import lru_cache
from datetime import datetime, timezone, timedelta
import requests

BASE="https://v3.football.api-sports.io/"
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
        self.checked=False
        self.allowed_seasons=None
        self.plan_blocked=False
        self.plan_name=None

    def request(self,path,params=None):
        if not self.enabled or self.calls>=self.limit:return []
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
                    # Paid plans: budget up to 120 requests per refresh; reserve daily headroom.
                    if self.daily_limit>100 and self.plan_name!="free":
                        self.limit=min(120,max(7,self.daily_limit//16))
                    print("API-Football daily limit:",self.daily_limit,"| run budget:",self.limit)
                if self.remaining is None:
                    self.enabled=False
                    self.errors.add("API-Football quota not verified")
                print("API-Football connection: HTTP 200; daily requests remaining:",self.remaining)
                return []
            if (j.get("paging") or {}).get("total",1)>1:
                self.errors.add("API-Football incomplete paginated result")
                return []
            return data if isinstance(data,list) else []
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
            for f in self.request("fixtures",{"date":day,"timezone":"UTC"}):
                try:
                    h,a=f["teams"]["home"],f["teams"]["away"]
                    k=(teamkey(h["name"]),teamkey(a["name"]))
                    self.index[k].append(f)
                except (KeyError,TypeError):continue

        print("API-Football indexed fixtures:",sum(len(v) for v in self.index.values()))

    @lru_cache(maxsize=256)
    def league_history(self,league,season):
        if self.plan_blocked:return []
        if self.allowed_seasons and not self.allowed_seasons[0]<=season<=self.allowed_seasons[1]:
            return []
        return self.request("fixtures",{"league":league,"season":season,"status":"FT","timezone":"UTC"})

    def forecast(self,m,cutoff):
        from history_model import teamkey,dt,record,forecast
        if not self.enabled:return None
        k=(teamkey(m["home_team"]),teamkey(m["away_team"]))
        candidates=[]
        for f in self.index.get(k,[]):
            try:
                if abs((dt(f["fixture"]["date"])-dt(m["kickoff"])).total_seconds())<=5400:
                    candidates.append(f)
            except (KeyError,ValueError,TypeError):continue
        if len(candidates)!=1:return None
        self.matched+=1
        f=candidates[0]
        league=f["league"]["id"];season=f["league"]["season"]
        h,a=str(f["teams"]["home"]["id"]),str(f["teams"]["away"]["id"])
        records={}
        rows=self.league_history(league,season)
        # One fallback season only, if the provider allows it. Forecast's 365-day
        # window and the 120-day freshness check below prevent stale form.
        previous=season-1
        if not rows and not self.plan_blocked:
            if self.allowed_seasons and self.allowed_seasons[1]<previous:
                previous=self.allowed_seasons[1]
            if previous>=cutoff.year-1:
                rows=self.league_history(league,previous)
        for row in rows:
            try:
                if row["fixture"]["status"]["short"]!="FT" or row["league"]["id"]!=league:continue
                gh,ga=row["goals"]["home"],row["goals"]["away"]
                if type(gh) is not int or type(ga) is not int:continue
                ht=row["score"].get("halftime") or {}
                hh,ah=ht.get("home"),ht.get("away")
                if type(hh) is not int or type(ah) is not int:hh=ah=None
                ph,pa=row["teams"]["home"],row["teams"]["away"]
                r=record(str(ph["id"]),str(pa["id"]),gh,ga,hh,ah,dt(row["fixture"]["date"]),"API-Football",str(league),ph["name"],pa["name"])
                if r:records[row["fixture"]["id"]]=r
            except (KeyError,ValueError,TypeError):continue
        if not records:return None
        recent=[r for r in records.values() if r["date"]<cutoff]
        if any(not any(t in (r["home"],r["away"]) and r["date"]>=cutoff-timedelta(days=120) for r in recent) for t in (h,a)):
            self.errors.add("API-Football historical data too old for current form")
            return None
        result=forecast(list(records.values()),h,a,cutoff,"API-Football",names=(m["home_team"],m["away_team"]))
        # Do not publish provider raw match rows without redistribution permission.
        for k in ("history_home","history_away"):
            if result.get(k):
                result[k]["recent"]=[]
        return result
