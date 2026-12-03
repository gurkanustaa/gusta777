"""Quota-aware API-Football provider. Raw responses stay in memory."""
import os
import time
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
        self.last=0.0
        self.index=defaultdict(list)
        self.checked=False

    def request(self,path,params=None):
        if not self.enabled or self.calls>=self.limit:return []
        if self.remaining is not None and self.remaining<=0:return []
        time.sleep(max(0,6.5-(time.monotonic()-self.last)))
        self.last=time.monotonic()
        self.calls+=1
        try:
            r=self.session.get(BASE+path,params=params or {},headers={"x-apisports-key":self.token},timeout=25)
            header=r.headers.get("x-ratelimit-requests-remaining")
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
                self.errors.add("API-Football "+("season/plan restriction" if "plan" in keys else "request rejected"))
                if keys & {"token","requests","rateLimit"}:self.enabled=False
                return []
            data=j.get("response",[])
            if path=="status":
                if not isinstance(data,dict):return []
                req=data.get("requests") or {}
                if type(req.get("limit_day")) is int and type(req.get("current")) is int:
                    self.remaining=max(0,req["limit_day"]-req["current"])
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
            for f in self.request("fixtures",{"date":day,"timezone":"UTC"}):
                try:
                    h,a=f["teams"]["home"],f["teams"]["away"]
                    k=(teamkey(h["name"]),teamkey(a["name"]))
                    self.index[k].append(f)
                except (KeyError,TypeError):continue

    @lru_cache(maxsize=128)
    def league_history(self,league,season):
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
        f=candidates[0]
        league=f["league"]["id"];season=f["league"]["season"]
        h,a=str(f["teams"]["home"]["id"]),str(f["teams"]["away"]["id"])
        records={}
        for row in self.league_history(league,season):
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
        result=forecast(list(records.values()),h,a,cutoff,"API-Football",names=(m["home_team"],m["away_team"]))
        # Do not publish provider raw match rows without redistribution permission.
        for k in ("history_home","history_away"):
            if result.get(k):
                result[k]["recent"]=[]
        return result
