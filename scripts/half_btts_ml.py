"""Leakage-aware half-BTTS probability models. Only aggregate reports are published."""
from collections import defaultdict, deque
from datetime import datetime, timezone, timedelta
import math
import warnings
import numpy as np
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.neural_network import MLPClassifier
from sklearn.impute import SimpleImputer
from sklearn.preprocessing import StandardScaler
from sklearn.pipeline import make_pipeline
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import average_precision_score, brier_score_loss, log_loss, precision_score, recall_score, f1_score
from sklearn.exceptions import ConvergenceWarning
from league_scope import approved
from history_model import dt, WEIGHTS
from pressure_features import collect_pressure, vector as pressure_vector, summarize as pressure_summary

VERSION="half-btts-pressure-v2"
HALVES=("first_half_btts","second_half_btts")
COUNTRIES=("England","Germany","Spain","Italy","Netherlands","France","Turkey","Portugal","World")
MIN_ROWS=1200
BUFFER=timedelta(hours=3)
NAN=float("nan")

def fixture(row, cutoff=None):
    try:
        f,l,t=row["fixture"],row["league"],row["teams"]
        if not approved(l):return None
        when=dt(f["date"])
        if cutoff is None:
            return (int(f["id"]),when,int(l["id"]),int(l["season"]),int(t["home"]["id"]),int(t["away"]["id"]))
        if f["status"]["short"]!="FT" or when+BUFFER>cutoff:return None
        s=row.get("score") or {};ft=s.get("fulltime") or row.get("goals") or {};ht=s.get("halftime") or {}
        h,a,hh,ah=ft.get("home"),ft.get("away"),ht.get("home"),ht.get("away")
        if any(type(x) is not int for x in (h,a,hh,ah)) or not (0<=hh<=h and 0<=ah<=a):return None
        return (*fixture(row),hh,ah,h-hh,a-ah)
    except (KeyError,ValueError,TypeError):return None

def collect(af,now,fixtures):
    """Request at most 110 additional endpoints, keeping quota for normal ETL."""
    start_calls=af.calls
    def ok():return af.enabled and af.calls-start_calls<110 and af.calls<af.limit-35 and (af.remaining is None or af.remaining>70)
    pairs=set();history={}
    for f in fixtures:
        r=fixture(f)
        if r:pairs.add((r[2],r[3]))
    # Catalogue discovery uses the exact approved competition scope, not names of teams.
    current=set(pairs)
    for country in COUNTRIES:
        if not ok():break
        for item in af.request("leagues",{"country":country}):
            try:
                l=item["league"];c=item["country"]
                if not approved({"name":l["name"],"country":c["name"]}):continue
                valid=[s for s in item["seasons"] if int(s["year"])>=now.year-3 and str(s.get("start") or "")[:10]<=now.date().isoformat() and s.get("start")]
                for s in sorted(valid,key=lambda x:int(x["year"]),reverse=True)[:3]:
                    pairs.add((int(l["id"]),int(s["year"])))
            except (KeyError,TypeError,ValueError):continue
    # Prioritize live competition histories, then recent years across the approved catalogue.
    for league,season in sorted(pairs,key=lambda p:(p not in current,-p[1],p[0])):
        if not ok():break
        batch=af.request("fixtures",{"league":league,"season":season,"status":"FT","timezone":"UTC"},capture_history=False)
        for f in batch:
            r=fixture(f,now)
            if r:history[r[0]]=r
    print("Half BTTS ML history:",len(history),"| competitions:",len({r[2] for r in history.values()}),"| extra API calls:",af.calls-start_calls)
    return sorted(history.values(),key=lambda r:(r[1],r[0]))

def weighted(a):
    n=len(a)
    return np.average(a,axis=0,weights=np.asarray(WEIGHTS[:n],float)) if n else None

def half_summary(rows,n):
    # row: own first-half goals, conceded first-half, own second-half, conceded second-half
    a=np.asarray([x[1:] for x in list(rows)[-n:]],float)
    if not len(a):return [0]+[NAN]*18
    out=[len(a)]
    for i,j in ((0,1),(2,3)):
        g,c=a[:,i],a[:,j]
        out.extend([g.mean(),c.mean(),(g>0).mean(),(c>0).mean(),((g>0)&(c>0)).mean(),(g+c>=2).mean(),(g==c).mean()])
    gf=a[:,0]+a[:,2];ga=a[:,1]+a[:,3]
    out.extend([gf.mean(),ga.mean(),(gf+ga>=3).mean(),(gf>ga).mean()])
    return out

class State:
    def __init__(self,pressure=None):
        self.pressure=pressure
        self.pressure_all=defaultdict(lambda:deque(maxlen=20))
        self.pressure_venue=defaultdict(lambda:deque(maxlen=20))
        self.all=defaultdict(lambda:deque(maxlen=20))
        self.venue=defaultdict(lambda:deque(maxlen=20))
        self.season=defaultdict(lambda:deque(maxlen=20))
        self.season_venue=defaultdict(lambda:deque(maxlen=20))
        self.h2h=defaultdict(lambda:deque(maxlen=5))
        self.ratings=defaultdict(lambda:1500.)
        self.last={}
        self.leagues=defaultdict(lambda:np.zeros(3,float))
    def add(self,r):
        fid,t,l,s,h,a,hh,ah,sh,sa=r
        for team,other,home,v in ((h,a,1,(hh,ah,sh,sa)),(a,h,0,(ah,hh,sa,sh))):
            x=(t,*v)
            self.all[team].append(x)
            self.venue[team,home].append(x)
            self.season[team,l,s].append(x)
            self.season_venue[team,l,s,home].append(x)
            self.last[team]=t
            if self.pressure is not None:
                pv=pressure_vector(self.pressure.get(fid,{}),bool(home),v)
                self.pressure_all[team].append(pv)
                self.pressure_venue[team,home].append(pv)
        pair=tuple(sorted((h,a)))
        self.h2h[pair].append((int(hh>0 and ah>0),int(sh>0 and sa>0)))
        k=self.leagues[l];k+=np.array([1,int(hh>0 and ah>0),int(sh>0 and sa>0)])
        rh,ra=self.ratings[h],self.ratings[a]
        e=1/(1+10**((ra-rh-60)/400))
        actual=1 if hh+sh>ah+sa else 0 if hh+sh<ah+sa else .5
        delta=20*(actual-e)
        self.ratings[h]+=delta;self.ratings[a]-=delta
    def features(self,r,as_of):
        _,t,l,s,h,a=r[:6]
        if min(len(self.all[h]),len(self.all[a]))<5:return None,None
        feats=[]
        for team,home in ((h,1),(a,0)):
            for n in (5,10,20):feats.extend(half_summary(self.all[team],n))
            feats.extend(half_summary(self.venue[team,home],10))
            feats.extend(half_summary(self.season[team,l,s],10))
            feats.extend(half_summary(self.season_venue[team,l,s,home],10))
            feats.extend([min(60,max(0,(as_of-self.last[team]).total_seconds()/86400)),self.ratings[team]])
        leagues=self.leagues[l]
        feats.extend([leagues[0],(leagues[1]+2)/(leagues[0]+10),(leagues[2]+3)/(leagues[0]+10),self.ratings[h]-self.ratings[a]])
        h2h=list(self.h2h[tuple(sorted((h,a)))])
        feats.extend([len(h2h),np.mean([x[0] for x in h2h]) if h2h else NAN,np.mean([x[1] for x in h2h]) if h2h else NAN])
        # Reproduce the original venue-first, same-season Poisson baseline as
        # closely as possible using the same complete-half training records.
        left=self.season_venue[h,l,s,1];right=self.season_venue[a,l,s,0]
        if not left or not right:left=self.season[h,l,s];right=self.season[a,l,s]
        base=[NAN,NAN]
        if left and right:
            u=weighted([x[1:] for x in list(left)[-10:][::-1]])
            v=weighted([x[1:] for x in list(right)[-10:][::-1]])
            for i,j,k in ((0,1,0),(2,3,1)):
                x=(u[i]+v[j])/2;y=(v[i]+u[j])/2
                base[k]=(1-math.exp(-x))*(1-math.exp(-y))
        feats.extend(base)
        if self.pressure is not None:
            for team,home in ((h,1),(a,0)):
                for n in (5,10,20):feats.extend(pressure_summary(self.pressure_all[team],n))
                feats.extend(pressure_summary(self.pressure_venue[team,home],10))
        return feats,base

def dataset(history,pressure=None):
    state=State(pressure);j=0;X=[];Y=[];B=[];dates=[];leagues=[]
    for r in history:
        # All features only use matches assumed finished at least three hours
        # after their kickoff. Simultaneous games never see each other's scores.
        while j<len(history) and history[j][1]+BUFFER<=r[1]:
            state.add(history[j]);j+=1
        x,b=state.features(r,r[1])
        if x is None:continue
        X.append(x);Y.append([int(r[6]>0 and r[7]>0),int(r[8]>0 and r[9]>0)]);B.append(b);dates.append(r[1].date().isoformat());leagues.append(r[2])
    return np.asarray(X),np.asarray(Y),np.asarray(B),np.asarray(dates),np.asarray(leagues)

def metrics(y,p,t):
    y=np.asarray(y,int);p=np.asarray(p,float);v=p>=t
    return {"n":int(len(y)),"positives":int(y.sum()),"predicted_yes":int(v.sum()),"true_yes":int((v&(y==1)).sum()),"precision":float(precision_score(y,v,zero_division=0)),"recall":float(recall_score(y,v,zero_division=0)),"f1":float(f1_score(y,v,zero_division=0)),"ap":float(average_precision_score(y,p)),"brier":float(brier_score_loss(y,p)),"logloss":float(log_loss(y,np.clip(p,1e-6,1-1e-6),labels=[0,1])),"threshold":float(t)}

def selective_score(m):
    p,r=m["precision"],m["recall"]
    return 1.25*p*r/(.25*p+r) if p+r else 0.

def threshold(y,p):
    prevalence=float(np.mean(y))
    candidates=[metrics(y,p,t) for t in np.linspace(.05,.90,86)]
    # Optimize precision-weighted F0.5, not F1's incentive to predict nearly all games.
    enough=[m for m in candidates if max(15,int(len(y)*.03))<=m["predicted_yes"]<=len(y)*.60 and m["recall"]>=.10]
    feasible=[m for m in enough if m["precision"]>=1.20*prevalence]
    pool=feasible or enough or candidates
    return max(pool,key=lambda m:(selective_score(m),m["precision"],m["threshold"]))["threshold"]

def logit(p):
    p=np.clip(p,1e-5,1-1e-5)
    return np.log(p/(1-p)).reshape(-1,1)

def fit_v5(X, y, baseline, tr, cal):
    # Positive-class weighting improves learning signal, not displayed probability.
    w=np.where(y[tr]==1,min(4.,(1-y[tr].mean())/y[tr].mean()),1.)
    tree=HistGradientBoostingClassifier(max_iter=150,learning_rate=.055,max_leaf_nodes=15,min_samples_leaf=35,l2_regularization=4,early_stopping=False,random_state=42)
    net=make_pipeline(SimpleImputer(strategy="median",keep_empty_features=True),StandardScaler(),MLPClassifier(hidden_layer_sizes=(96,48,24),activation="relu",alpha=.02,batch_size=256,learning_rate_init=.001,max_iter=65,early_stopping=False,random_state=42))
    tree.fit(X[tr],y[tr],sample_weight=w)
    with warnings.catch_warnings():
        warnings.simplefilter("ignore",ConvergenceWarning)
        net.fit(X[tr],y[tr],mlpclassifier__sample_weight=w)
    prior=float(y[tr].mean())
    def stack(x,b):
        valid=np.isfinite(b)
        return np.column_stack((logit(tree.predict_proba(x)[:,1]),logit(net.predict_proba(x)[:,1]),logit(np.where(valid,b,prior)),valid.astype(float)))
    calibrator=LogisticRegression(C=.5,random_state=42).fit(stack(X[cal],baseline[cal]),y[cal])
    return tree, net, calibrator, prior

def predict_v5(model, x, baseline):
    tree, net, calibrator, prior = model
    valid = np.isfinite(baseline)
    features = np.column_stack((logit(tree.predict_proba(x)[:, 1]), logit(net.predict_proba(x)[:, 1]),
                                logit(np.where(valid, baseline, prior)), valid.astype(float)))
    return calibrator.predict_proba(features)[:, 1]

def train(history,now,pressure=None,score_reference=None):
    X,Y,B,dates,leagues=dataset(history,pressure)
    report={"version":VERSION,"generated_at":now.isoformat(),"historical_matches":len(history),"feature_rows":len(X),"competitions":len({r[2] for r in history}),"status":"insufficient","halves":{}}
    if len(X)<MIN_ROWS:return {},report
    days=np.unique(dates)
    if len(days)<90:return {},report
    cuts=[days[int(len(days)*x)] for x in (.60,.75,.85)]
    tr=dates<cuts[0];cal=(dates>=cuts[0])&(dates<cuts[1]);val=(dates>=cuts[1])&(dates<cuts[2]);te=dates>=cuts[2]
    report.update(feature_count=int(X.shape[1]),period={"from":str(days[0]),"train_end_exclusive":str(cuts[0]),"calibration_end_exclusive":str(cuts[1]),"test_start":str(cuts[2]),"to":str(days[-1])},split_rows={k:int(v.sum()) for k,v in (("train",tr),("calibration",cal),("threshold",val),("test",te))},status="tested")
    models={}
    for idx,key in enumerate(HALVES):
        y=Y[:,idx]
        if any(mask.sum()<100 or min(int(y[mask].sum()),int(mask.sum()-y[mask].sum()))<20 for mask in (tr,cal,val,te)):
            report["halves"][key]={"active":False,"reason":"Yetersiz pozitif/negatif test örneği"};continue
        tree,net,calibrator,prior=fit_v5(X,y,B[:,idx],tr,cal)
        def predict(x,b):return predict_v5((tree,net,calibrator,prior),x,b)
        pv=predict(X[val],B[val,idx]);pt=predict(X[te],B[te,idx]);t=threshold(y[val],pv)
        # Compare on exactly the same historical matches with a defined Poisson baseline.
        bv=val&np.isfinite(B[:,idx]);bt=te&np.isfinite(B[:,idx])
        alltest=metrics(y[te],pt,t)
        if bt.sum()<150 or bv.sum()<100 or y[bt].sum()<20:
            report["halves"][key]={"active":False,"reason":"Yetersiz ortak Poisson test örneği","candidate":alltest};continue
        base_t=threshold(y[bv],B[bv,idx])
        base=metrics(y[bt],B[bt,idx],base_t)
        old=metrics(y[bt],B[bt,idx],.5)
        cand=metrics(y[bt],predict(X[bt],B[bt,idx]),t)
        prevalence=float(y[bt].mean())
        # A real positive-class signal must beat prevalence and tuned Poisson,
        # and must not simply flag every fixture as KG Var.
        active=bool(20<=cand["predicted_yes"]<=.60*cand["n"] and cand["precision"]>=1.20*prevalence and cand["precision"]>=base["precision"] and cand["recall"]>=.10 and selective_score(cand)>selective_score(base)+.005 and cand["ap"]>=base["ap"] and cand["brier"]<=base["brier"]+.002)
        reference=(score_reference or {}).get("halves",{}).get(key,{}).get("candidate")
        added_value=None
        if pressure is not None:
            added_value=bool(reference and reference["n"]==cand["n"] and cand["ap"]>=reference["ap"]+.002 and cand["brier"]<=reference["brier"]+.002 and selective_score(cand)>=selective_score(reference))
            active=active and added_value
        report["halves"][key]={"active":active,"threshold":t,"candidate":cand,"poisson_tuned":base,"poisson_50":old,"all_test":alltest,"prevalence":prevalence,"precision_lift":cand["precision"]/max(prevalence,1e-9),"score_only_candidate":reference,"pressure_added_value":added_value,"reason":"Seçici KG Var ve kalibrasyon testi geçildi" if active else "Seçicilik, sıralama veya ek veri katkısı eşiği geçilmedi"}
        # Explicit experimental deployment: preserve validation outcome and calibrated probabilities.
        report["halves"][key]["validation_passed"]=active
        report["halves"][key]["experimental"]=not active
        report["halves"][key]["active"]=True
        models[key]=(tree,net,calibrator,t,prior,idx)
    return models,report

def apply(matches,af,now):
    fixtures=[f for batch in af.by_day.values() for f in batch]
    try:
        history=collect(af,now,fixtures)
        pressure,pressure_report=collect_pressure(af,history,now)
        return apply_prepared(matches, fixtures, now, history, pressure, pressure_report)
    except Exception as e:
        print("Half BTTS ML fallback:",type(e).__name__)
        return {"version":VERSION,"generated_at":now.isoformat(),"status":"error","reason":type(e).__name__,"halves":{}}

def pressure_eligible(history, report):
    return report["full_matches"] >= max(1200, len(history)*.35)

def apply_prepared(matches, fixtures, now, history, pressure, pressure_report):
    try:
        # Avoid claiming a pressure-trained model before broad historical coverage.
        use_pressure=pressure_eligible(history, pressure_report)
        if use_pressure:
            _,score_report=train(history,now)
            models,report=train(history,now,pressure,score_reference=score_report)
        else:
            models,report=train(history,now)
        report['pressure']=pressure_report
        report['pressure_features_enabled']=use_pressure
        state=State(pressure if use_pressure else None)
        for r in history:state.add(r)
        by_id={str(f.get("fixture",{}).get("id")):f for f in fixtures}
        counts=defaultdict(int)
        for m in matches:
            if m.get("model_status")!="ready":continue
            f=by_id.get(str(m.get("api_fixture_id")))
            r=fixture(f) if f else None
            if not r:continue
            x,base=state.features(r,min(r[1],now))
            if x is None:continue
            x=np.asarray([x])
            details={}
            for key,(tree,net,cal,t,prior,idx) in models.items():
                old=m.get(key);b=base[idx];valid=math.isfinite(b)
                z=np.column_stack((logit(tree.predict_proba(x)[:,1]),logit(net.predict_proba(x)[:,1]),logit(np.asarray([b if valid else prior])),np.asarray([float(valid)])))
                p=float(cal.predict_proba(z)[0,1])
                if not math.isfinite(p):continue
                m[key]=p;details[key]={"probability":p,"threshold":t,"baseline":old,"yes":p>=t};counts[key]+=1
            if details:m["half_ml"]={"version":VERSION if use_pressure else "half-btts-score-v1","halves":details,"pressure_features":use_pressure,"experimental":any(report["halves"][k].get("experimental",False) for k in details)}
        report["applied_matches"]=dict(counts)
        print("Half BTTS ML report:",report)
        return report
    except Exception as e:
        print("Half BTTS ML fallback:",type(e).__name__)
        return {"version":VERSION,"generated_at":now.isoformat(),"status":"error","reason":type(e).__name__,"halves":{}}

def selftest():
    now=datetime(2026,12,5,tzinfo=timezone.utc)
    rows=[(i,now+timedelta(days=i),39,2026,1,2,1,0,0,1) for i in range(10)]
    X,Y,B,dates,leagues=dataset(rows)
    assert len(X)==5 and len(Y)==5 and np.all(Y==0)
    # First eligible row sees five completed games, no score from itself.
    assert X[0,0]==5
    changed=list(rows);changed[5]=(*changed[5][:6],8,8,8,8)
    x2,_,_,_,_=dataset(changed)
    assert np.allclose(X[0],x2[0],equal_nan=True)
    assert metrics([0,1,0,1],[.1,.8,.3,.6],.5)["f1"]==1
    assert 0<threshold(np.array([0,1]*30),np.array([.1,.8]*30))<=.9
    px,_,_,_,_=dataset(rows,{i:{"home":{"full":{"corners":i}}} for i in range(10)})
    altered,_,_,_,_=dataset(rows,{i:{"home":{"full":{"corners":999 if i==5 else i}}} for i in range(10)})
    assert px.shape[1]>X.shape[1] and np.allclose(px[0],altered[0],equal_nan=True)
    print("Half BTTS feature leakage and metrics tests passed")
if __name__=="__main__":selftest()
