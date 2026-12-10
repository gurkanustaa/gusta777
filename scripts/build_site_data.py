# Data source: iddaa.com public pre-match football bulletin (auto-refresh)
from __future__ import annotations

import json
import math
import os
import re
import time
import unicodedata
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone, timedelta
from pathlib import Path

import requests
from history_model import History, unavailable, KEYS, key, dt
from api_football import match_fixture
from performance import update_performance, settle
from goal_minutes import enrich as enrich_goal_minutes, enrich_archive as enrich_archive_goal_minutes
from adaptive_v6 import VERSION as V6, Match, apply_validated, train_validate, verified
from half_btts_ml import apply_prepared, collect, pressure_eligible
from pressure_features import collect_pressure
from league_scope import approved, approved_label, selftest as scope_selftest

SB = "https://sportsbookv2.iddaa.com/sportsbook"
UA = {
    "User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 Chrome/124 Safari/537.36",
    "Accept": "application/json,text/plain,*/*",
}
HORIZON_HOURS = int(os.getenv("IDDAA_HORIZON_HOURS", "168"))
MAX_EVENTS = 0  # All fixtures in the approved scope.
OUTS = [Path("data/site.json"), Path("docs/data/site.json")]
session = requests.Session()


def get_json(url: str, params=None, tries: int = 3):
    for attempt in range(tries):
        try:
            response = session.get(url, headers=UA, params=params, timeout=25)
            if response.status_code == 200:
                return response.json()
        except (requests.RequestException, ValueError):
            pass
        time.sleep(1.2 * (attempt + 1))
    return None


def norm(value) -> str:
    text = str(value or "").replace("İ", "I").replace("ı", "i")
    text = unicodedata.normalize("NFKD", text)
    text = "".join(ch for ch in text if not unicodedata.combining(ch))
    return re.sub(r"\s+", " ", text).strip().lower()


def as_odd(value):
    try:
        odd = float(value)
        return odd if odd > 0 else None
    except (TypeError, ValueError):
        return None


def normalize_market(odds):
    valid = {k: v for k, v in odds.items() if v and v > 0}
    if not valid or len(valid) != len(odds):
        return {}
    inv = {k: 1.0 / v for k, v in valid.items()}
    total = sum(inv.values())
    return {k: v / total for k, v in inv.items()} if total else {}


def market_name(market):
    values = [market.get(k) for k in ("n", "name", "sn", "mn", "gn", "title")]
    return norm(" ".join(str(v) for v in values if v))


def outcomes_map(market):
    result = {}
    for row in market.get("o") or []:
        odd = as_odd(row.get("odd"))
        if odd:
            result[norm(row.get("n"))] = odd
    return result


def parse_markets(markets):
    found = {
        "ms": {},
        "o25": {},
        "full_btts": {},
        "fh_btts": {},
        "sh_btts": {},
        "joint_half_btts": {},
    }

    for m in markets or []:
        t, st = m.get("t"), m.get("st")
        sov = str(m.get("sov") or "").replace(",", ".")
        om = outcomes_map(m)
        name = market_name(m)

        if t == 1 and st == 1:
            for raw, key in (("1", "1"), ("0", "X"), ("2", "2")):
                if raw in om:
                    found["ms"][key] = om[raw]

        if t == 2 and st == 101 and sov == "2.5":
            if "ust" in om:
                found["o25"]["over"] = om["ust"]
            if "alt" in om:
                found["o25"]["under"] = om["alt"]

        if t == 2 and st == 89:
            if "var" in om:
                found["full_btts"]["yes"] = om["var"]
            if "yok" in om:
                found["full_btts"]["no"] = om["yok"]

        if t == 2 and st == 720:
            if "var" in om:
                found["fh_btts"]["yes"] = om["var"]
            if "yok" in om:
                found["fh_btts"]["no"] = om["yok"]

        joint_keys = {"evet / evet", "evet / hayir", "hayir / evet", "hayir / hayir"}
        if joint_keys.issubset(set(om)):
            found["joint_half_btts"] = {k: om[k] for k in joint_keys}

        if ("ikinci yari" in name or "2. yari" in name) and "karsilikli gol" in name:
            if "var" in om:
                found["sh_btts"]["yes"] = om["var"]
            if "yok" in om:
                found["sh_btts"]["no"] = om["yok"]

    return found


def probability_two_way(odds, yes_key, no_key):
    probs = normalize_market({yes_key: odds.get(yes_key), no_key: odds.get(no_key)})
    return probs.get(yes_key)


def poisson_lambda_from_over25(p_over):
    if p_over is None:
        return 2.55
    target = min(0.94, max(0.06, p_over))
    lo, hi = 0.4, 6.0
    for _ in range(36):
        mid = (lo + hi) / 2
        p = 1 - math.exp(-mid) * (1 + mid + mid * mid / 2)
        if p < target:
            lo = mid
        else:
            hi = mid
    return (lo + hi) / 2


def model_half_btts(total_lambda, home_p, away_p, half_share):
    edge = max(-0.6, min(0.6, home_p - away_p))
    home_share = max(0.30, min(0.70, 0.5 + 0.22 * edge))
    lh = total_lambda * half_share * home_share
    la = total_lambda * half_share * (1 - home_share)
    return (1 - math.exp(-lh)) * (1 - math.exp(-la))


def analyze_event(event, league_name):
    detail = get_json(f"{SB}/event/{event['i']}")
    markets = ((detail or {}).get("data") or {}).get("m") if detail and detail.get("isSuccess") else event.get("m")
    parsed = parse_markets(markets or [])

    ms = normalize_market(parsed["ms"]) if set(parsed["ms"]) == {"1","X","2"} else {}
    home_p, draw_p, away_p = ms.get("1"), ms.get("X"), ms.get("2")

    o25_probs = normalize_market(parsed["o25"]) if set(parsed["o25"]) == {"over","under"} else {}
    over25 = o25_probs.get("over")

    joint = normalize_market(parsed["joint_half_btts"])
    if joint:
        fh_btts = joint.get("evet / evet", 0) + joint.get("evet / hayir", 0)
        sh_btts = joint.get("evet / evet", 0) + joint.get("hayir / evet", 0)
        half_source = "İddaa yarı-KG marketi"
    else:
        fh_btts = probability_two_way(parsed["fh_btts"], "yes", "no")
        sh_btts = probability_two_way(parsed["sh_btts"], "yes", "no")
        half_source = "İddaa marketi"

    kickoff = datetime.fromtimestamp(float(event["d"]), tz=timezone.utc).isoformat().replace("+00:00", "Z")
    raw_odds = {
        "1": parsed["ms"].get("1"),
        "X": parsed["ms"].get("X"),
        "2": parsed["ms"].get("2"),
        "over_2_5": parsed["o25"].get("over"),
        "under_2_5": parsed["o25"].get("under"),
    }

    return {
        "match_id": str(event.get("i")),
        "league": league_name,
        "home_team": event.get("hn") or "",
        "away_team": event.get("an") or "",
        "kickoff": kickoff,
        "market": {
            "home_win": home_p, "draw": draw_p, "away_win": away_p,
            "over_2_5": over25, "first_half_btts": fh_btts, "second_half_btts": sh_btts,
        },
        "iddaa_odds": raw_odds,
        "mbs": event.get("mbs") or event.get("mb"),
    }


def mean(values):
    vals = [v for v in values if isinstance(v, (int, float))]
    return sum(vals) / len(vals) if vals else None


def archive_started(previous, upcoming, cutoff):
    """Preserve previously published pre-match predictions, never recompute after kickoff."""
    archive = {str(m["match_id"]): m for m in previous.get("archive", [])}
    for m in previous.get("matches", []):
        try:
            if datetime.fromisoformat(m["kickoff"].replace("Z", "+00:00")) <= cutoff:
                archive.setdefault(str(m["match_id"]), m)
        except (KeyError, ValueError, TypeError):
            continue
    future = [m for m in upcoming if datetime.fromisoformat(m["kickoff"].replace("Z", "+00:00")) > cutoff and str(m["match_id"]) not in archive]
    return sorted(archive.values(), key=lambda m: m["kickoff"], reverse=True), future


def api_row(f):
    league=f["league"];teams=f["teams"];fid=f["fixture"]["id"]
    return {"match_id":"af:"+str(fid),"api_fixture_id":fid,"api_league_id":league.get("id"),
            "scope_active":True,"fixture_source":"API-Football",
            "league":str(league.get("country") or "")+" · "+str(league["name"]),
            "home_team":teams["home"]["name"],"away_team":teams["away"]["name"],
            "kickoff":dt(f["fixture"]["date"]).isoformat().replace("+00:00","Z"),
            "priority":True,"market":{},"iddaa_odds":{}}

def merge_fixtures(iddaa, fixtures, previous, start, end, cap=0):
    eligible={}
    conflicting=set()
    by_day={}
    for f in fixtures:
        try:
            when=dt(f["fixture"]["date"])
            if not approved(f["league"]) or not start<when<=end or f["fixture"]["status"]["short"]!="NS":continue
            fid=str(f["fixture"]["id"])
            home,away=(f["teams"][side] for side in ("home","away"))
            if not home.get("id") or not away.get("id") or home["id"]==away["id"]:continue
            if not home.get("name") or not away.get("name"):continue
            if fid in eligible and f!=eligible[fid]:conflicting.add(fid)
            eligible[fid]=f
        except (KeyError,ValueError,TypeError):continue
    for fid in conflicting:eligible.pop(fid)
    for f in eligible.values():
        when=dt(f["fixture"]["date"])
        by_day.setdefault(when.date().isoformat(),[]).append(f)
    previous_ids={}
    for m in previous.get("matches",[]):
        try:
            f=match_fixture(m,by_day.get(dt(m["kickoff"]).date().isoformat(),[]))
            if f:previous_ids[str(f["fixture"]["id"])]=str(m["match_id"])
        except (KeyError,ValueError,TypeError):continue
    odds={}
    for m in iddaa:
        f=match_fixture(m,by_day.get(dt(m["kickoff"]).date().isoformat(),[]))
        if f:odds[str(f["fixture"]["id"])]=m
    rows=[]
    for fid,f in eligible.items():
        try:
            row=api_row(f)
            row["match_id"]=previous_ids.get(fid,odds.get(fid,{}).get("match_id",row["match_id"]))
            if fid in odds:
                for k in ("market","iddaa_odds","mbs"):
                    if k in odds[fid]:row[k]=odds[fid][k]
                row["fixture_source"]="iddaa.com + API-Football"
            rows.append(row)
        except (KeyError,ValueError,TypeError):continue
    return sorted(rows,key=lambda m:dt(m["kickoff"]))

def model_transitions(previous, active, generated_at):
    transitions = previous.get("model_transitions", [])
    if previous.get("model") == active:
        return transitions
    return [*transitions, {"model": active, "activated_at": generated_at}]


def fixture_selftest():
    scope_selftest()
    start=dt("2026-12-03T18:00:00Z");end=start+timedelta(hours=48)
    f={"fixture":{"id":10,"date":"2026-12-03T20:00:00Z","status":{"short":"NS"}},"league":{"name":"Premier League","country":"England"},"teams":{"home":{"id":1,"name":"Arsenal"},"away":{"id":2,"name":"Chelsea"}}}
    m={"match_id":"abc","league":"İngiltere Premier Lig","home_team":"Arsenal","away_team":"Chelsea","kickoff":"2026-12-03T20:00:00Z"}
    rows=merge_fixtures([m],[f],{},start,end,400)
    assert len(rows)==1 and rows[0]["api_fixture_id"]==10 and rows[0]["priority"]
    rows=merge_fixtures([],[f],{},start,end,400)
    assert len(rows)==1 and rows[0]["match_id"]=="af:10" and rows[0]["market"]=={}
    assert not merge_fixtures([],[f],{},end,end+timedelta(days=1),400)
    other={**f,"league":{"name":"Championship","country":"England"}}
    assert not merge_fixtures([m],[other],{},start,end,0)
    cup={**f,"league":{"name":"Taça de Portugal","country":"Portugal"}}
    assert not merge_fixtures([m],[cup],{},start,end)
    swapped={**f,"teams":{"home":f["teams"]["away"],"away":f["teams"]["home"]}}
    assert not merge_fixtures([m],[f,swapped],{},start,end)
    historical={**m,"first_half_btts":.25,"model_version":"Adaptive Football Model V5"}
    archive,_=archive_started({"archive":[historical]},[dict(historical,first_half_btts=.8)],end)
    assert archive==[historical]
    deployed = {"model": "history-scoped-half-ml-v5"}
    transition = model_transitions(deployed, "adaptive-football-v6", start.isoformat())
    assert transition == [{"model": "adaptive-football-v6", "activated_at": start.isoformat()}]
    assert model_transitions({"model": "adaptive-football-v6", "model_transitions": transition},
                             "adaptive-football-v6", end.isoformat()) == transition
    print("Scoped fixture and model transition tests passed")

def select_model(matches, history, fixtures, as_of):
    raw = collect(history.af, as_of, fixtures)
    pressure, coverage = collect_pressure(history.af, raw, as_of)
    clean, integrity = verified(Match(*row) for row in raw)
    v5_pressure = pressure if pressure_eligible(raw, coverage) else None
    features = pressure if pressure_eligible(clean, coverage) else None
    try:
        report, prepared = train_validate(clean, features, v5_pressure)
        report.update(source="API-Football", integrity=integrity, pressure=coverage,
                      pressure_features=features is not None)
        if os.getenv("FOOTBALL_COUPON_BACKTEST") == "1":
            from coupon_backtest import compare
            try:
                report["coupon_backtest"] = compare(clean, features, report.get("winners"))
                print("Coupon backtest:", json.dumps(report["coupon_backtest"], allow_nan=False))
            except (KeyError, ValueError) as exc:
                report["coupon_backtest"] = {"error": str(exc)}
                print("Coupon backtest unavailable:", str(exc))
        if report.get("gate", {}).get("passed") and features is None:
            report["gate"]["passed"] = False
            report["gate"]["failures"].append("Canlı baskı verisi kapsama eşiği karşılanmadı.")
        if report.get("gate", {}).get("passed"):
            applied = apply_validated(matches, fixtures, clean, features, report, prepared, as_of)
            if applied:
                report["applied_matches"] = applied
                return "adaptive-football-v6", report, None
            report["gate"]["passed"] = False
            report["gate"]["failures"].append("Güncel fikstürlerde V6 kapsamı yetersiz.")
    except Exception as exc:
        print("V6 validation error:", type(exc).__name__)
        report = {"version": V6, "status": "error", "reason": type(exc).__name__}
    baseline = apply_prepared(matches, fixtures, as_of, raw, pressure, coverage)
    version = "history-scoped-half-ml-v5" if any(m.get("half_ml") for m in matches) else "history-scoped-poisson-v4"
    for match in matches:
        if match.get("model_status") == "ready":
            match["model_version"] = "Adaptive Football Model V5" if match.get("half_ml") else "Poisson V4"
    return version, report, baseline


def main():
    previous = json.loads(OUTS[1].read_text(encoding="utf-8")) if OUTS[1].exists() else {}

    events_json = get_json(f"{SB}/events", {"st": 1, "type": 0, "version": 0})
    comps_json = get_json(f"{SB}/competitions")
    if not events_json or not events_json.get("isSuccess"):
        print("Iddaa bulletin unavailable; trying API-Football fixtures")
        events_json={}

    competitions = {str(c.get("i")): c.get("n") for c in (comps_json or {}).get("data") or []}
    now = time.time()
    horizon = now + HORIZON_HOURS * 3600

    history = History()
    start=datetime.fromtimestamp(now,timezone.utc)
    end=datetime.fromtimestamp(horizon,timezone.utc)
    days=(end.date()-start.date()).days+1
    required={(start+timedelta(days=i)).date().isoformat() for i in range(days)}
    history.prepare([{"kickoff":(start+timedelta(days=i)).isoformat()} for i in range(days)])
    if not required.issubset(history.af.successful_days):
        raise SystemExit("API-Football fixture dates incomplete; preserving last published feed")
    fixtures=[f for batch in history.af.by_day.values() for f in batch]
    scoped_by_day={}
    for f in fixtures:
        try:
            if approved(f["league"]) and f["fixture"]["status"]["short"]=="NS" and start<dt(f["fixture"]["date"])<=end:
                scoped_by_day.setdefault(dt(f["fixture"]["date"]).date().isoformat(),[]).append(f)
        except (KeyError,ValueError,TypeError):continue
    events=[]
    for event in ((events_json.get("data") or {}).get("events") or []):
        try:
            when=datetime.fromtimestamp(float(event.get("d") or 0),tz=timezone.utc)
            if event.get("il") or not start<when<=end or not event.get("hn") or not event.get("an"):continue
            league=competitions.get(str(event.get("ci")),str(event.get("ci") or ""))
            candidate={"league":league,"home_team":event["hn"],"away_team":event["an"],"kickoff":when.isoformat()}
            if match_fixture(candidate,scoped_by_day.get(when.date().isoformat(),[])):events.append(event)
        except (ValueError,TypeError,KeyError,OverflowError):continue

    def work(event):
        league=competitions.get(str(event.get("ci")),str(event.get("ci") or "Diğer"))
        try:return analyze_event(event,league)
        except Exception:return None

    with ThreadPoolExecutor(max_workers=8) as pool:
        iddaa=[row for row in pool.map(work,events) if row]
    matches=merge_fixtures(iddaa,fixtures,previous,start,end)
    print("Scoped fixtures:",len(matches),"| leagues:",len({m["api_league_id"] for m in matches}),"| API fixture IDs:",len({m["api_fixture_id"] for m in matches}))
    # Settle archived predictions before the history requests consume the run budget.
    past, _ = archive_started(previous, [], datetime.now(timezone.utc))
    update_performance(past, history.af, datetime.now(timezone.utc))
    previous = {**previous, "archive": past}
    for m in matches:
        try:
            result=None
            for tier in (1,2,3):
                r=history.af.forecast(m,min(dt(m["kickoff"]),history.now),tier=tier)
                if r:result=r
                if r and r["model_status"]=="ready":break
            m.update(result or unavailable("API-Football geçmiş veri yetersiz."))
        except Exception as exc:
            # No credentials or API response details in logs.
            print("History error:", type(exc).__name__)
            m.update(unavailable("Geçmiş veri işlenemedi."))
    enrich_goal_minutes(matches,history.af,previous,datetime.now(timezone.utc))
    active, validation, half_ml_report = select_model(matches, history, fixtures, datetime.now(timezone.utc))
    print("V6 validation:", validation.get("status"), "| test rows:", validation.get("test_rows"),
          "| gate:", validation.get("gate"), "| active:", active)
    archive, matches = archive_started(previous, matches, datetime.now(timezone.utc))
    for m in archive:m["scope_active"]=approved_label(m.get("league"))
    enrich_archive_goal_minutes(archive,history.af,datetime.now(timezone.utc))
    matches.sort(key=lambda m:dt(m["kickoff"]))
    covered = sum(m["model_status"] == "ready" for m in matches)
    print(f"History model: {covered}/{len(matches)} matches, Sportmonks configured: {bool(history.token)}")
    print("API-Football configured:", bool(history.af.token), "| requests:", history.af.calls)
    print("History source errors:", ", ".join(sorted(history.errors | history.af.errors)) or "none")
    leagues = sorted({m["league"] for m in matches})
    generated_at = datetime.now(timezone.utc).isoformat()
    payload = {
        "mode": "live",
        "source": "iddaa.com + API-Football",
        "generated_at": generated_at,
        "model": active,
        "model_transitions": model_transitions(previous, active, generated_at),
        "validation_v6": validation,
        "half_ml_report": half_ml_report,
        "history_coverage": covered,
        "history_sources": sorted({m["history_source"] for m in matches if m.get("history_source")}),
        "source_note": "Üst ligler ve uluslararası turnuvalar · API-Football fikstürü ve eşleşen İddaa piyasa verisi.",
        "scope_enabled": True,
        "bulletin": {
            "matches": len(matches),
            "leagues": len(leagues),
            "over_2_5_avg": mean([m["over_2_5"] for m in matches]),
            "first_half_btts_avg": mean([m["first_half_btts"] for m in matches]),
            "second_half_btts_avg": mean([m["second_half_btts"] for m in matches]),
            "horizon_hours": HORIZON_HOURS,
        },
        "matches": matches,
        "archive": archive,
        "leagues": leagues,
    }

    text = json.dumps(payload, ensure_ascii=False, indent=2, allow_nan=False)
    for path in OUTS:
        path.parent.mkdir(parents=True, exist_ok=True)
        temporary = path.with_suffix(".tmp")
        temporary.write_text(text, encoding="utf-8")
        temporary.replace(path)

    # Normalized result-only records stay out of the public website payload.
    Path("data/history_sync.json").write_text(json.dumps(list(history.af.history_results.values()),ensure_ascii=False),encoding="utf-8")
    print("Scoped historical result rows:",len(history.af.history_results))
    print(f"iddaa: {len(matches)} maç / {len(leagues)} lig yazıldı")


if __name__ == "__main__":
    import sys
    if "--selftest" in sys.argv:fixture_selftest()
    else:main()
