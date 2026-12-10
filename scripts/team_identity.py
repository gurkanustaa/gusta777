"""Shared canonical team names for exact cross-provider fixture lookups."""
import re
import unicodedata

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

