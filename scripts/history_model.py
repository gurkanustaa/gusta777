"""Independent, pre-match form model; no bookmaker inputs."""
import csv
import io
import json
from pathlib import Path
import math
import os
import re
import time
import unicodedata
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from functools import lru_cache

import requests
from api_football import ApiFootball, selftest_matching

UTC = timezone.utc
WEIGHTS = (20,16,14,12,10,8,7,5,4,4)
KEYS = ("home_win","draw","away_win","over_2_5","first_half_btts","second_half_btts","btts","expected_total_goals","total_goals")
MIN_MATCHES = 1

def key(s):
    s = unicodedata.normalize("NFKD", str(s or "").lower().replace("ı","i"))
    s = "".join(c for c in s if not unicodedata.combining(c))
    s = re.sub(r"[^a-z0-9]+", " ", s).strip()
    s = " ".join(x for x in s.split() if x not in ("fc","cf","sc","fk","afc"))
    return s

ALIASES = {"manchester united":"man united","manchester city":"man city",
           "tottenham hotspur":"tottenham","brighton hove albion":"brighton",
           "brighton and hove albion":"brighton","wolverhampton wanderers":"wolves",
           "nottingham forest":"nott m forest","newcastle united":"newcastle",
           "west ham united":"west ham","leeds united":"leeds",
           "bayern munchen":"bayern munich","borussia monchengladbach":"m gladbach",
           "atletico madrid":"ath madrid","athletic bilbao":"ath bilbao",
           "internazionale":"inter","paris saint germain":"paris sg",
           "olympique marseille":"marseille","olympique lyonnais":"lyon",
           "sporting cp":"sporting lisbon","besiktas jk":"besiktas",
           "fenerbahce sk":"fenerbahce","galatasaray sk":"galatasaray"}
def teamkey(s):
    k=key(s)
    return ALIASES.get(k,k)

# Explicit competition mapping: never fuzzy-match a team across leagues.
LEAGUES = {
    "ingiltere premier lig":"E0","ingiltere premier league":"E0",
    "ingiltere championship":"E1","ingiltere 1 lig":"E2","ingiltere 2 lig":"E3",
    "ispanya la liga":"SP1","ispanya primera division":"SP1","ispanya la liga 2":"SP2",
    "almanya bundesliga":"D1","almanya 2 bundesliga":"D2","almanya bundesliga 2":"D2",
    "italya serie a":"I1","italya serie b":"I2",
    "fransa lig 1":"F1","fransa ligue 1":"F1","fransa lig 2":"F2","fransa ligue 2":"F2",
    "turkiye super lig":"T1","turkiye super ligi":"T1",
    "hollanda eredivisie":"N1","hollanda 1 lig":"N1",
    "portekiz premier lig":"P1","portekiz primeira liga":"P1","portekiz super lig":"P1",
    "belcika pro lig":"B1","belcika 1 lig":"B1","yunanistan super lig":"G1",
    "iskocya premier lig":"SC0","iskocya premiership":"SC0",
    "brezilya serie a":"BR1","brezilya serie b":"BR2","arjantin primera division":"AR1",
    "japonya j1 lig":"JP1","japonya j1 ligi":"JP1","japonya j league":"JP1","japonya j lig":"JP1",
    "abd mls":"MLS","cin super lig":"CN1","kolombiya primera a":"CO1",
    "avusturya bundesliga":"AT1","avusturya 2 lig":"AT2","avustralya a ligi":"AU1",
    "misir premier lig":"EG1","misir premier ligi":"EG1","fas botola pro":"MA1",
    "cezayir lig 1":"DZ1","cezayir 1 lig":"DZ1","meksika liga mx":"MX1","uefa sampiyonlar ligi":"CL",
    "ingiltere federasyon kupasi":"FAC","ingiltere fa cup":"FAC","ingiltere league one":"E2","ingiltere league two":"E3","ispanya segunda division":"SP2",
    "almanya bundesliga 1":"D1","almanya 3 lig":"D3","italya seri a":"I1","italya seri b":"I2",
}

# football-data.org API v4 competition codes, scoped to the actual league.
FD_CODES={"E0":"PL","E1":"ELC","E2":"EL1","E3":"EL2","D1":"BL1","D2":"BL2",
          "D3":"BL3","SP1":"PD","SP2":"SD","I1":"SA","I2":"SB","F1":"FL1",
          "F2":"FL2","N1":"DED","P1":"PPL","B1":"BJL","G1":"GSL","SC0":"SPL",
          "T1":"TSL","BR1":"BSA","CL":"CL","FAC":"FAC"}
def target_season(code,kickoff):
    if code in {"BR1","BR2","AR1","MLS","CN1","CO1"}:
        return str(kickoff.year)
    if code in {"JP1","MX1"}:
        return None  # transitional or split competitions: use provider fixture season
    year=kickoff.year-(kickoff.month<7)
    return f"{year}-{(year+1)%100:02d}"

def fd_score(value):
    if not isinstance(value,dict):return None
    h,a=value.get("home"),value.get("away")
    return (h,a) if type(h) is int and type(a) is int and min(h,a)>=0 else None

def fd_record(m,code):
    if m.get("status")!="FINISHED":return None
    score=m.get("score") or {}
    ft=fd_score(score.get("fullTime")) if score.get("duration")=="REGULAR" else fd_score(score.get("regularTime"))
    if ft is None:return None
    ht=fd_score(score.get("halfTime")) or (None,None)
    h,a=m.get("homeTeam") or {},m.get("awayTeam") or {}
    if not h.get("id") or not a.get("id") or not h.get("name") or not a.get("name"):return None
    return record(str(h["id"]),str(a["id"]),*ft,*ht,dt(m["utcDate"]),"Football-Data.org",code,h["name"],a["name"])

def dt(s):
    return datetime.fromisoformat(str(s).replace("Z","+00:00")).astimezone(UTC)

def record(home,away,hg,ag,hh,ah,when,source,league,home_name=None,away_name=None):
    if min(hg,ag)<0: return None
    if hh is None or ah is None or not (0<=hh<=hg and 0<=ah<=ag):
        hh=ah=None
    return dict(home=home,away=away,hg=hg,ag=ag,hh=hh,ah=ah,date=when,source=source,league=league,home_name=home_name or home,away_name=away_name or away)

def pair(f):
    p={x.get("meta",{}).get("location"):x for x in f.get("participants",[])}
    return p.get("home"),p.get("away")

def fixture_time(f):
    try:
        return datetime.fromtimestamp(float(f["starting_at_timestamp"]),UTC)
    except (KeyError,ValueError,TypeError):
        return datetime.fromisoformat(f["starting_at"]).replace(tzinfo=UTC)

def sm_record(f):
    # Only regular-time finished fixtures; exclude ET, penalties, awarded games.
    if f.get("state_id")!=5:return None
    h,a=pair(f)
    if not h or not a:return None
    scores={(s.get("description"),s.get("score",{}).get("participant")):s.get("score",{}).get("goals") for s in f.get("scores",[])}
    try:
        hg,ag=(int(scores[("CURRENT",side)]) for side in ("home","away"))
    except (KeyError,ValueError,TypeError):return None
    hh,ah=(scores.get(("1ST_HALF",side)) for side in ("home","away"))
    if not isinstance(hh,int) or not isinstance(ah,int):hh=ah=None
    r=record(str(h["id"]),str(a["id"]),hg,ag,hh,ah,fixture_time(f),"Sportmonks",str(f.get("league_id")),h.get("name"),a.get("name"))
    if r:r["season_id"]=f.get("season_id")
    return r

class History:
    def __init__(self):
        self.token=os.getenv("SPORTMONKS_API_TOKEN","").strip()
        self.sm_enabled=bool(self.token and self.token!="YOUR_TOKEN_HERE")
        self.session=requests.Session()
        self.session.headers["User-Agent"]="football-history-model/1.0"
        self.now=datetime.now(UTC)
        self.errors=set()
        self.fd_token=os.getenv("FOOTBALL_DATA_API_TOKEN","").strip()
        self.fd_enabled=bool(self.fd_token)
        self.fd_last=0.0
        self.af=ApiFootball()

    @lru_cache(maxsize=512)
    def sm(self,path):
        if not self.sm_enabled:return []
        result=[]
        for page in range(1,31):
            try:
                r=self.session.get("https://api.sportmonks.com/v3/football/"+path,
                    params={"include":"participants;scores","per_page":50,"page":page},
                    headers={"Authorization":self.token,"Accept":"application/json"},timeout=15)
                if r.status_code!=200:
                    self.errors.add("Sportmonks HTTP "+str(r.status_code))
                    if r.status_code in (401,403,429):self.sm_enabled=False
                    return []
                j=r.json()
                if not isinstance(j.get("data"),list):return []
                result.extend(j["data"])
                if not j.get("pagination",{}).get("has_more"):return result
            except (requests.RequestException,ValueError):
                self.errors.add("Sportmonks erişim hatası")
                return []
        self.errors.add("Sportmonks sayfalama sınırı")
        return []

    @lru_cache(maxsize=256)
    def sm_history(self,team):
        start=(self.now-timedelta(days=365)).date()
        end=self.now.date()
        return [r for f in self.sm(f"fixtures/between/{start}/{end}/{team}") if (r:=sm_record(f)) is not None]

    @lru_cache(maxsize=64)
    def open_history(self,code,season):
        records={}
        for path in Path("data/history").glob(f"{code}_{season}.json"):
            try:
                rows=json.loads(path.read_text(encoding="utf-8"))
                for row in rows:
                    if row.get("league")!=code:continue
                    h,a=teamkey(row["home"]),teamkey(row["away"])
                    hg,ag=row["ft"];hh,ah=row["ht"] or (None,None)
                    when=datetime.fromisoformat(row["date"]).replace(tzinfo=UTC)
                    rec=record(h,a,hg,ag,hh,ah,when,"OpenFootball",code,row["home"],row["away"])
                    if rec and h and a:
                        k=(when,h,a)
                        if k not in records or rec["hh"] is not None:records[k]=rec
            except (OSError,ValueError,TypeError,KeyError):
                self.errors.add("OpenFootball archive: "+path.name)
        return list(records.values())

    @lru_cache(maxsize=32)
    def csv_history(self,code,season_label):
        year=int(season_label[:4])
        records={}
        for y in (year,):
            season=f"{y%100:02d}{(y+1)%100:02d}"
            try:
                r=self.session.get(f"https://www.football-data.co.uk/mmz4281/{season}/{code}.csv",timeout=15)
                r.raise_for_status()
                for row in csv.DictReader(io.StringIO(r.content.decode("utf-8-sig",errors="replace"))):
                    try:
                        date=datetime.strptime(row["Date"],"%d/%m/%Y").replace(tzinfo=UTC)
                    except (ValueError,KeyError):
                        try:date=datetime.strptime(row["Date"],"%d/%m/%y").replace(tzinfo=UTC)
                        except (ValueError,KeyError):continue
                    try:
                        h,a=teamkey(row["HomeTeam"]),teamkey(row["AwayTeam"])
                        hg,ag=int(row["FTHG"]),int(row["FTAG"])
                        hh,ah=int(row["HTHG"]),int(row["HTAG"])
                    except (KeyError,ValueError,TypeError):continue
                    if not h or not a or date.date()>=self.now.date():continue
                    rec=record(h,a,hg,ag,hh,ah,date,"Football-Data.co.uk",code,row["HomeTeam"],row["AwayTeam"])
                    if rec:records[(date,h,a)]=rec
            except requests.RequestException:
                self.errors.add("Football-Data erişim hatası: "+code)
        return list(records.values())

    @lru_cache(maxsize=64)
    def fd_matches(self,code,season):
        api_code=FD_CODES.get(code)
        if not self.fd_enabled or not api_code:return []
        # One cached request per competition per refresh, below the free-plan rate limit.
        time.sleep(max(0,6.5-(time.monotonic()-self.fd_last)))
        self.fd_last=time.monotonic()
        try:
            r=self.session.get("https://api.football-data.org/v4/competitions/"+api_code+"/matches",
                params={"status":"FINISHED","season":int(season[:4])},headers={"X-Auth-Token":self.fd_token,"Accept":"application/json"},timeout=20)
            if r.status_code!=200:
                self.errors.add("Football-Data.org "+api_code+" HTTP "+str(r.status_code))
                if r.status_code in (401,429):self.fd_enabled=False
                return []
            rows=r.json().get("matches",[])
            return rows if isinstance(rows,list) else []
        except (requests.RequestException,ValueError,TypeError):
            self.errors.add("Football-Data.org erişim hatası: "+api_code)
            return []

    def fd_forecast(self,m,code,kickoff,tier=1):
        season=target_season(code,kickoff)
        if not season:return None
        matches=self.fd_matches(code,season)
        matches=[x for x in matches if str((x.get("season") or {}).get("startDate",""))[:4]==season[:4]]
        if not matches:return None
        names=defaultdict(set)
        for match in matches:
            for field in ("homeTeam","awayTeam"):
                team=match.get(field) or {}
                if team.get("id"):
                    for label in ("name","shortName"):
                        if team.get(label):names[teamkey(team[label])].add(str(team["id"]))
        h=names.get(teamkey(m["home_team"]),set())
        a=names.get(teamkey(m["away_team"]),set())
        if len(h)!=1 or len(a)!=1 or h==a:return None
        records={}
        for match in matches:
            try:
                row=fd_record(match,code)
                if row:records[(row["date"],row["home"],row["away"])]=row
            except (ValueError,TypeError,KeyError):continue
        return forecast(list(records.values()),next(iter(h)),next(iter(a)),min(kickoff,self.now),
                        "Football-Data.org",names=(m["home_team"],m["away_team"]),tier=tier)

    def prepare(self,matches):
        self.af.prepare(matches)

    def match(self,m):
        partial=None
        for tier in (1,2,3):
            result=self.match_tier(m,tier)
            if result and result["model_status"]=="ready":return result
            if result:partial=result
        return partial or unavailable("Uygun geçmiş maç bulunamadı.")

    def match_tier(self,m,tier):
        kickoff=dt(m["kickoff"])
        h,a=teamkey(m["home_team"]),teamkey(m["away_team"])
        partial=None
        if self.sm_enabled and tier<3:
            fixtures=self.sm("fixtures/date/"+str(kickoff.date()))
            candidates=[]
            for f in fixtures:
                ph,pa=pair(f)
                if not ph or not pa:continue
                if teamkey(ph.get("name"))==h and teamkey(pa.get("name"))==a and abs((fixture_time(f)-kickoff).total_seconds())<=5400:
                    candidates.append(f)
            if len(candidates)==1:
                ph,pa=pair(candidates[0]);hi,ai=str(ph["id"]),str(pa["id"])
                season_id=candidates[0].get("season_id")
                hist=[r for r in self.sm_history(hi)+self.sm_history(ai) if season_id is not None and r.get("season_id")==season_id and r["league"]==str(candidates[0].get("league_id"))]
                uniq={(r["date"],r["home"],r["away"],r["league"]):r for r in hist}
                if hist:
                    result=forecast(list(uniq.values()),hi,ai,min(kickoff,self.now),"Sportmonks",names=(m["home_team"],m["away_team"]),tier=tier)
                    if result["model_status"]=="ready":return result
                    partial=result
        code=LEAGUES.get(key(m.get("league")))
        if tier<3 and code and (season:=target_season(code,kickoff)):
            fd=self.fd_forecast(m,code,kickoff,tier=tier)
            if fd and fd["model_status"]=="ready":return fd
            if fd and partial is None:partial=fd
            records=self.open_history(code,season)
            if records:
                result=forecast(records,h,a,min(kickoff,self.now),"OpenFootball",strict_date=True,names=(m["home_team"],m["away_team"]),tier=tier)
                if result["model_status"]=="ready":return result
                partial=result
            # CSV use is deliberately opt-in only after obtaining permission.
            if os.getenv("FOOTBALL_DATA_CSV_AUTHORIZED")=="1":
                result=forecast(self.csv_history(code,season),h,a,min(kickoff,self.now),"Football-Data.co.uk",strict_date=True,names=(m["home_team"],m["away_team"]))
                if result["model_status"]=="ready":return result
                if partial is None:partial=result
        af=self.af.forecast(m,min(kickoff,self.now),tier=tier)
        if af and af["model_status"]=="ready":return af
        return af or partial or unavailable("Geçmiş veri kaynağında doğrulanmış maç eşleşmesi yok.")

def unavailable(reason,home=None,away=None):
    return dict(model_status="insufficient",model_reason=reason,history_home=home,history_away=away,
                **{k:None for k in KEYS},predicted_score=None,confidence=None,model_label="Yetersiz geçmiş veri")

def perspective(r,t):
    h=r["home"]==t
    gf,ga=(r["hg"],r["ag"]) if h else (r["ag"],r["hg"])
    hf,ha=(r["hh"],r["ah"]) if h else (r["ah"],r["hh"])
    return dict(date=r["date"].date().isoformat(),opponent=r["away_name"] if h else r["home_name"],
                venue="Ev" if h else "Dep",gf=gf,ga=ga,hf=hf,ha=ha,
                sf=None if hf is None else gf-hf,sa=None if ha is None else ga-ha,
                outcome="G" if gf>ga else "B" if gf==ga else "M",
                over=int(gf+ga>=3),btts=int(gf>0 and ga>0),
                fh_btts=None if hf is None else int(hf>0 and ha>0),
                sh_btts=None if hf is None else int(gf>hf and ga>ha))

def weighted(rows,k):
    vals=[(WEIGHTS[i],r[k]) for i,r in enumerate(rows[:10]) if r[k] is not None]
    return sum(w*v for w,v in vals)/sum(w for w,v in vals) if vals else None

def summary(rows,name):
    r=rows[:10];n=len(r)
    return dict(team=name,matches=n,half_matches=sum(x["hf"] is not None for x in r),
                wins=sum(x["outcome"]=="G" for x in r),draws=sum(x["outcome"]=="B" for x in r),
                losses=sum(x["outcome"]=="M" for x in r),gf_avg=weighted(r,"gf"),ga_avg=weighted(r,"ga"),
                over_rate=weighted(r,"over"),btts_rate=weighted(r,"btts"),
                fh_rate=weighted(r,"fh_btts"),sh_rate=weighted(r,"sh_btts"),form=" ".join(x["outcome"] for x in r),
                recent=r)

def goal_rate(rows,venue,k):
    return weighted([r for r in rows if r["venue"]==venue],k)

def prob(lh,la):
    # Independent Poisson scores, normalized after negligible tail truncation.
    def dist(l):
        p=[math.exp(-l)]
        for i in range(1,25):p.append(p[-1]*l/i)
        return p
    pairs=[(i,j,x*y) for i,x in enumerate(dist(lh)) for j,y in enumerate(dist(la))]
    total=sum(p for _,_,p in pairs)
    return [sum(p for i,j,p in pairs if cond(i,j))/total for cond in
            (lambda i,j:i>j,lambda i,j:i==j,lambda i,j:i<j)],max(pairs,key=lambda x:x[2])[:2]

def adaptive_rates(hr, ar, half=False):
    """Empirical shrinkage toward conservative venue priors; no future observations."""
    keys = ("hf","ha","sf","sa") if half else ("gf","ga")
    def rate(rows, k, prior):
        vals = [(WEIGHTS[i], row[k]) for i,row in enumerate(rows[:10]) if row[k] is not None]
        if not vals: return prior
        n = sum(w for w,v in vals)**2 / sum(w*w for w,v in vals)
        mean = sum(w*v for w,v in vals)/sum(w for w,v in vals)
        return (n*mean+5*prior)/(n+5)
    def pair(kf,ka,hp,ap):
        return ((rate(hr,kf,hp)+rate(ar,ka,hp))/2,
                (rate(ar,kf,ap)+rate(hr,ka,ap))/2)
    if half:
        return pair("hf","ha",0.68,0.52),pair("sf","sa",0.82,0.68)
    return pair("gf","ga",1.50,1.20)

def forecast(records,h,a,cutoff,source,strict_date=False,names=None,tier=1):
    valid=sorted((r for r in records if r["date"]<cutoff and (not strict_date or r["date"].date()<cutoff.date())),key=lambda x:x["date"],reverse=True)
    hr=[perspective(r,h) for r in valid if (r["home"]==h if tier==1 else h in (r["home"],r["away"]))][:10]
    ar=[perspective(r,a) for r in valid if (r["away"]==a if tier==1 else a in (r["home"],r["away"]))][:10]
    hs,as_=summary(hr,(names or (h,a))[0]),summary(ar,(names or (h,a))[1])
    minimum=5 if tier==3 else 1
    if min(len(hr),len(ar))<minimum:return unavailable(f"Kademe {tier}: her takım için en az {minimum} uygun maç gerekli.",hs,as_)
    # Use only the matching venue, up to ten prior fixtures per team.
    def expected(kf,ka):
        return ((weighted(hr,kf)+weighted(ar,ka))/2,
                (weighted(ar,kf)+weighted(hr,ka))/2)
    lh,la=adaptive_rates(hr,ar)
    probs,score=prob(lh,la)
    total=lh+la
    over=1-math.exp(-total)*(1+total+total*total/2)
    goal_p=[math.exp(-total)]
    for i in range(1,6):goal_p.append(goal_p[-1]*total/i)
    total_goals={"0-1":sum(goal_p[:2]),"2-3":sum(goal_p[2:4]),"4-5":sum(goal_p[4:6]),"6+":max(0.0,1-sum(goal_p))}
    btts=(1-math.exp(-lh))*(1-math.exp(-la))
    fh=sh=None
    if min(hs["half_matches"],as_["half_matches"])>=MIN_MATCHES:
        (h1,a1),(h2,a2)=adaptive_rates(hr,ar,half=True)
        fh=(1-math.exp(-h1))*(1-math.exp(-a1))
        sh=(1-math.exp(-h2))*(1-math.exp(-a2))
    h2h=[r for r in valid if {r["home"],r["away"]}=={h,a}][:5]
    return dict(model_status="ready",model_label={1:"Aynı sezon/organizasyon · İç/dış saha",2:"Aynı sezon/organizasyon · Tüm sahalar",3:"Tüm organizasyonlar · Tüm sahalar"}[tier],history_source=source,history_tier=tier,
                history_home=hs,history_away=as_,home_win=probs[0],draw=probs[1],away_win=probs[2],
                over_2_5=over,first_half_btts=fh,second_half_btts=sh,btts=btts,expected_total_goals=total,total_goals=total_goals,
                predicted_score=f"{score[0]}-{score[1]}",confidence=None,
                expected_goals_home=lh,expected_goals_away=la,h2h_count=len(h2h),
                sample_coverage=min(hs["matches"],as_["matches"])/10,
                sample_warning=("Genişletilmiş örneklem; organizasyonlar farklı olabilir." if tier==3 else "Saha filtresi kaldırıldı." if tier==2 else "Az maç verisi; tahmin belirsizliği yüksek." if min(hs["matches"],as_["matches"])<5 else None))

def selftest():
    now=datetime(2026,12,3,tzinfo=UTC)
    assert target_season("E0",now)=="2026-27"
    assert target_season("BR1",now)=="2026"
    assert target_season("E0",datetime(2027,2,1,tzinfo=UTC))=="2026-27"
    rows=[record("a","other"+str(i),2,1,1,0,now-timedelta(days=i+1),"test","test") for i in range(12)]+[record("other"+str(i),"b",1,2,0,1,now-timedelta(days=i+1),"test","test") for i in range(12)]
    result=forecast(rows,"a","b",now,"test")
    assert result["model_status"]=="ready" and result["history_home"]["matches"]==10
    assert abs(sum(result[k] for k in KEYS[:3])-1)<1e-9
    assert 0<=result["over_2_5"]<=1 and 0<=result["second_half_btts"]<=1
    assert 0<=result["btts"]<=1 and abs(sum(result["total_goals"].values())-1)<1e-9
    assert abs(result["expected_total_goals"]-result["expected_goals_home"]-result["expected_goals_away"])<1e-9
    assert forecast(rows,"a","missing",now,"test")["model_status"]=="insufficient"
    assert forecast(rows+[record("a","b",99,99,1,1,now+timedelta(days=1),"test","test")],"a","b",now,"test")==result
    match={"status":"FINISHED","utcDate":"2026-12-01T20:00:00Z","homeTeam":{"id":1,"name":"Test A"},"awayTeam":{"id":2,"name":"Test B"},"score":{"duration":"REGULAR","fullTime":{"home":3,"away":2},"halfTime":{"home":1,"away":1}}}
    rec=fd_record(match,"E0")
    assert rec["hg"]==3 and rec["ah"]==1 and rec["home"]=="1"
    match["status"]="SCHEDULED"
    assert fd_record(match,"E0") is None
    stale=[{**r,"date":r["date"]-timedelta(days=150)} for r in rows]
    assert forecast(stale,"a","b",now,"test")["model_status"]=="ready"
    for n in (1,2,3):
        small=[record("a","other"+str(i),2,1,1,0,now-timedelta(days=i+1),"test","cup") for i in range(n)]+[record("other"+str(i),"b",1,2,0,1,now-timedelta(days=i+1),"test","cup") for i in range(n)]
        res=forecast(small,"a","b",now,"test")
        assert res["model_status"]=="ready" and res["history_home"]["matches"]==n and res["first_half_btts"] is not None
    wrong_venue=[record("other","a",8,9,3,4,now-timedelta(hours=1),"test","test"),record("b","other",9,8,4,3,now-timedelta(hours=1),"test","test")]
    assert forecast(rows+wrong_venue,"a","b",now,"test")==result
    assert forecast(wrong_venue,"a","b",now,"test")["model_status"]=="insufficient"
    assert all(r["venue"]=="Ev" for r in result["history_home"]["recent"])
    assert all(r["venue"]=="Dep" for r in result["history_away"]["recent"])
    assert forecast(wrong_venue,"a","b",now,"test",tier=2)["history_tier"]==2
    assert forecast(wrong_venue,"a","b",now,"test",tier=3)["model_status"]=="insufficient"
    assert forecast(rows,"a","b",now,"test",tier=3)["history_tier"]==3
    assert forecast(rows[:4]+rows[12:16],"a","b",now,"test",tier=3)["model_status"]=="insufficient"
    assert sum(adaptive_rates([{"gf":8,"ga":0}],[{"gf":0,"ga":8}])) < 8
    print("History model unit checks passed")

if __name__=="__main__":
    selftest()
    selftest_matching()
