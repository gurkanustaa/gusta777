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
from performance import update_performance

SB = "https://sportsbookv2.iddaa.com/sportsbook"
UA = {
    "User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 Chrome/124 Safari/537.36",
    "Accept": "application/json,text/plain,*/*",
}
HORIZON_HOURS = int(os.getenv("IDDAA_HORIZON_HOURS", "48"))
MAX_EVENTS = int(os.getenv("IDDAA_MAX_EVENTS", "400"))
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


# Prioritize major domestic divisions and cups, continental competitions and
# Turkish football. Keep all priority fixtures even when the ordinary cap is reached.
PRIORITY_LEAGUES = {
    "england":{"premier league","championship","fa cup","league cup","efl cup"},
    "spain":{"la liga","segunda division","copa del rey"},
    "italy":{"serie a","serie b","coppa italia"},
    "germany":{"bundesliga","2 bundesliga","dfb pokal"},
    "france":{"ligue 1","ligue 2","coupe de france"},
    "turkey":{"super lig","1 lig","cup","turkish cup"},
    "netherlands":{"eredivisie","knvb beker"},
    "portugal":{"primeira liga","taca de portugal","taca da liga"},
    "belgium":{"jupiler pro league","cup"},
    "scotland":{"premiership","fa cup","league cup"},
    "brazil":{"serie a","copa do brasil"},
    "argentina":{"liga profesional argentina","copa argentina"},
}
CONTINENTAL={"uefa champions league","uefa europa league","uefa europa conference league","uefa conference league","copa libertadores","copa sudamericana","world cup","uefa nations league"}
def is_priority(f):
    league=f.get("league") or {}
    name=key(league.get("name"))
    country=key(league.get("country"))
    return name in CONTINENTAL or name in PRIORITY_LEAGUES.get(country,set())

def iddaa_priority(name):
    from history_model import LEAGUES
    return LEAGUES.get(key(name)) in {"E0","E1","FAC","SP1","SP2","I1","I2","D1","D2","F1","F2","T1","N1","P1","B1","SC0","CL","BR1","AR1"} or any(x in key(name) for x in ("sampiyonlar ligi","avrupa ligi","konferans ligi","turkiye kupasi","italya kupasi","ispanya kral kupasi","almanya kupasi","fransa kupasi"))

def api_row(f):
    league=f["league"];teams=f["teams"];fid=f["fixture"]["id"]
    return {"match_id":"af:"+str(fid),"api_fixture_id":fid,"fixture_source":"API-Football",
            "league":str(league.get("country") or "")+" · "+str(league["name"]),
            "home_team":teams["home"]["name"],"away_team":teams["away"]["name"],
            "kickoff":dt(f["fixture"]["date"]).isoformat().replace("+00:00","Z"),
            "priority":is_priority(f),"market":{},"iddaa_odds":{}}

def merge_fixtures(iddaa, fixtures, previous, start, end, cap):
    by_day={}
    eligible={}
    for f in fixtures:
        try:
            when=dt(f["fixture"]["date"])
            if not start<when<=end or f["fixture"]["status"]["short"] not in {"NS","TBD"}:continue
            if f["fixture"]["status"]["short"]=="TBD":continue
            fid=str(f["fixture"]["id"])
            eligible[fid]=f
            by_day.setdefault(when.date().isoformat(),[]).append(f)
        except (KeyError,ValueError,TypeError):continue
    # Preserve previously issued IDs so archive/performance records stay stable.
    previous_ids={}
    for m in previous.get("matches",[]):
        try:
            f=match_fixture(m,by_day.get(dt(m["kickoff"]).date().isoformat(),[]))
            if f:previous_ids[str(f["fixture"]["id"])]=str(m["match_id"])
        except (KeyError,ValueError,TypeError):continue
    rows=[];seen=set()
    for m in iddaa:
        m["fixture_source"]="iddaa.com"
        m["priority"]=iddaa_priority(m["league"])
        f=match_fixture(m,by_day.get(dt(m["kickoff"]).date().isoformat(),[]))
        if f:
            fid=str(f["fixture"]["id"])
            if fid in seen:continue
            seen.add(fid)
            m["api_fixture_id"]=f["fixture"]["id"]
            m["fixture_source"]="iddaa.com + API-Football"
            m["priority"]=m["priority"] or is_priority(f)
            m["match_id"]=previous_ids.get(fid,m["match_id"])
        rows.append(m)
    # Include important missing fixtures first, then other scheduled games.
    for fid,f in sorted(eligible.items(),key=lambda p:(not is_priority(p[1]),p[1]["fixture"]["date"])):
        if fid in seen:continue
        try:
            row=api_row(f)
            row["match_id"]=previous_ids.get(fid,row["match_id"])
            rows.append(row)
        except (KeyError,ValueError,TypeError):continue
    rows.sort(key=lambda m:(not m.get("priority"),m["fixture_source"]=="API-Football",dt(m["kickoff"])))
    # Do not cut priority fixtures, even on unusually busy days.
    return rows[:max(cap,sum(bool(m.get("priority")) for m in rows))] if cap>0 else rows

def fixture_selftest():
    start=dt("2026-12-03T18:00:00Z");end=start+timedelta(hours=48)
    f={"fixture":{"id":10,"date":"2026-12-03T20:00:00Z","status":{"short":"NS"}},"league":{"name":"Premier League","country":"England"},"teams":{"home":{"name":"Arsenal"},"away":{"name":"Chelsea"}}}
    m={"match_id":"abc","league":"İngiltere Premier Lig","home_team":"Arsenal","away_team":"Chelsea","kickoff":"2026-12-03T20:00:00Z"}
    rows=merge_fixtures([m],[f],{},start,end,400)
    assert len(rows)==1 and rows[0]["api_fixture_id"]==10 and rows[0]["priority"]
    rows=merge_fixtures([],[f],{},start,end,400)
    assert len(rows)==1 and rows[0]["match_id"]=="af:10" and rows[0]["market"]=={}
    assert not merge_fixtures([],[f],{},end,end+timedelta(days=1),400)
    print("Merged fixture tests passed")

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

    events = []
    for event in ((events_json.get("data") or {}).get("events") or []):
        start = float(event.get("d") or 0)
        if event.get("il") or not (now < start <= horizon):
            continue
        if not event.get("hn") or not event.get("an"):
            continue
        events.append(event)

    events.sort(key=lambda e: (not iddaa_priority(competitions.get(str(e.get("ci")), "")), e.get("d", 0)))
    if MAX_EVENTS>0:events=events[:max(MAX_EVENTS,sum(iddaa_priority(competitions.get(str(e.get("ci")), "")) for e in events))]

    def work(event):
        league = competitions.get(str(event.get("ci")), str(event.get("ci") or "Diğer"))
        try:
            return analyze_event(event, league)
        except Exception as exc:
            print(f"event {event.get('i')} skipped: {exc}")
            return None

    with ThreadPoolExecutor(max_workers=8) as pool:
        matches = [row for row in pool.map(work, events) if row]

    # Empty future bulletin is valid; retain the previous archive.

    history = History()
    start=datetime.fromtimestamp(now,timezone.utc)
    end=datetime.fromtimestamp(horizon,timezone.utc)
    days=(end.date()-start.date()).days+1
    history.prepare([{"kickoff":(start+timedelta(days=i)).isoformat()} for i in range(days)])
    fixtures=[f for batch in history.af.by_day.values() for f in batch]
    matches=merge_fixtures(matches,fixtures,previous,start,end,MAX_EVENTS)
    if not matches and not events_json.get("isSuccess") and not fixtures:
        raise SystemExit("Both fixture sources unavailable; preserving published data")
    print("Combined fixtures:",len(matches),"| API-only:",sum(m.get("fixture_source")=="API-Football" for m in matches),"| priority:",sum(bool(m.get("priority")) for m in matches))
    # Settle archived predictions before the history requests consume the run budget.
    past, _ = archive_started(previous, [], datetime.now(timezone.utc))
    update_performance(past, history.af, datetime.now(timezone.utc))
    previous = {**previous, "archive": past}
    for m in matches:
        try:
            m.update(history.match(m))
        except Exception as exc:
            # No credentials or API response details in logs.
            print("History error:", type(exc).__name__)
            m.update(unavailable("Geçmiş veri işlenemedi."))
    archive, matches = archive_started(previous, matches, datetime.now(timezone.utc))
    matches.sort(key=lambda m:dt(m["kickoff"]))
    covered = sum(m["model_status"] == "ready" for m in matches)
    print(f"History model: {covered}/{len(matches)} matches, Sportmonks configured: {bool(history.token)}")
    print("API-Football configured:", bool(history.af.token), "| requests:", history.af.calls)
    print("History source errors:", ", ".join(sorted(history.errors | history.af.errors)) or "none")
    leagues = sorted({m["league"] for m in matches})
    payload = {
        "mode": "live",
        "source": "iddaa.com + API-Football",
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "model": "history-tiered-season-poisson-v3",
        "history_coverage": covered,
        "history_sources": sorted({m["history_source"] for m in matches if m.get("history_source")}),
        "source_note": "İddaa ve API-Football fikstürleri; yalnızca İddaa maçlarında piyasa olasılıkları; bağımsız model aynı sezonda üç kademeli organizasyon ve saha filtresiyle en fazla son 10 maçtan hesaplanır.",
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

    text = json.dumps(payload, ensure_ascii=False, indent=2)
    for path in OUTS:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")

    print(f"iddaa: {len(matches)} maç / {len(leagues)} lig yazıldı")


if __name__ == "__main__":
    import sys
    if "--selftest" in sys.argv:fixture_selftest()
    else:main()
