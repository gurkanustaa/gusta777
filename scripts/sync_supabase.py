"""Synchronize the published football feed to Supabase without exposing credentials."""
import json
import os
from pathlib import Path
import requests

FIELDS=("match_id","api_fixture_id","league","home_team","away_team","kickoff","model_status",
        "model_version","home_win","draw","away_win","over_2_5","first_half_btts","second_half_btts","predicted_score","settlement","api_league_id","scope_active","btts","expected_total_goals","total_goals")

def payload(data):
    history_file=Path("data/history_sync.json")
    rows=json.loads(history_file.read_text(encoding="utf-8")) if history_file.exists() else []
    for key in ("archive","matches"):
        for match in data.get(key,[]):
            row={k:match[k] for k in FIELDS if k in match}
            row["upcoming"]=key=="matches"
            rows.append(row)
    return {"p_generated_at":data["generated_at"],"p_model":data["model"],"p_rows":rows}

def main():
    key=os.environ.get("SUPABASE_SECRET_KEY","").strip()
    url=os.environ.get("SUPABASE_URL","").rstrip("/")
    if not key or not url:
        raise SystemExit("Supabase configuration missing")
    data=json.loads(Path("docs/data/site.json").read_text())
    headers={"apikey":key,"Content-Type":"application/json"}
    if not key.startswith("sb_secret_"):
        headers["Authorization"]="Bearer "+key
    try:
        response=requests.post(url+"/rest/v1/rpc/football_import",headers=headers,json=payload(data),timeout=90)
    except requests.RequestException:
        raise SystemExit("Supabase network request failed")
    if not response.ok:
        # Never print credentials or full HTTP request details.
        raise SystemExit("Supabase sync failed: HTTP "+str(response.status_code))
    print("Supabase imported rows:",response.json())

if __name__=="__main__":
    main()
