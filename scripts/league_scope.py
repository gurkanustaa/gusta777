"""Explicitly approved senior competitions; no fuzzy country or youth matching."""
import re
import unicodedata

def norm(value):
    s=unicodedata.normalize("NFKD",str(value or "").lower().replace("ı","i"))
    return re.sub(r"[^a-z0-9]+"," ","".join(c for c in s if not unicodedata.combining(c))).strip()

DOMESTIC={
 "england":{"premier league","fa cup","league cup","efl cup"},
 "germany":{"bundesliga","dfb pokal"},
 "spain":{"la liga","copa del rey"},
 "italy":{"serie a","coppa italia"},
 "netherlands":{"eredivisie","knvb beker","knvb cup"},
 "france":{"ligue 1","coupe de france"},
 "turkey":{"super lig","cup","turkish cup","turkiye kupasi"},
}
INTERNATIONAL={"uefa champions league","uefa europa league","uefa europa conference league","uefa conference league","uefa super cup","uefa nations league","euro championship","euro championship qualification","uefa euro","uefa euro qualification","world cup","fifa world cup","fifa club world cup","club world cup","world cup qualification"}
QUALIFIERS={"europe","africa","asia","south america","concacaf","oceania","intercontinental play offs","intercontinental playoffs","intercontinental play off","intercontinental playoff"}
def approved(league):
    c,n=norm(league.get("country")),norm(league.get("name"))
    return n in DOMESTIC.get(c,set()) or (c in {"world","europe"} and (n in INTERNATIONAL or n in {"world cup qualification "+x for x in QUALIFIERS}))

def approved_label(label):
    c,sep,n=str(label or "").partition(" · ")
    if sep:return approved({"country":c,"name":n})
    return norm(label) in {"ingiltere premier lig","almanya bundesliga","ispanya la liga","italya serie a","hollanda eredivisie","fransa lig 1","fransa ligue 1","turkiye super lig","turkiye super ligi","ingiltere federasyon kupasi","ingiltere fa cup","uefa sampiyonlar ligi","uefa avrupa ligi","uefa konferans ligi","turkiye kupasi","italya kupasi","ispanya kral kupasi","almanya kupasi","fransa kupasi","hollanda kupasi"}

def selftest():
    assert approved({"country":"England","name":"Premier League"})
    assert not approved({"country":"England","name":"Championship"})
    assert not approved({"country":"England","name":"Premier League 2"})
    assert not approved({"country":"England","name":"FA Women's Cup"})
    assert approved({"country":"World","name":"World Cup - Qualification Europe"})
    assert not approved({"country":"World","name":"World Cup - U20"})
    assert approved({"country":"Turkey","name":"Süper Lig"})
