#!/usr/bin/env python3
"""Mon fil sport - met a jour data/news.json et data/matches.json.

Lance toutes les 2 heures par GitHub Actions. Aucune dependance :
uniquement la bibliotheque standard de Python 3.
- News : flux RSS Google News (en francais par defaut) pour chaque requete
  definie dans data/teams.json, triees en transfert / blessure / match / club.
- Matchs : API gratuite TheSportsDB (dernier et prochain match).
"""
import json, os, re, sys, time, unicodedata, hashlib
import urllib.request, urllib.parse
import xml.etree.ElementTree as ET
from datetime import datetime, timezone, timedelta
from email.utils import parsedate_to_datetime

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA = os.path.join(ROOT, "data")
KEEP_DAYS = 21
MAX_PER_TEAM = 60
UA = "Mozilla/5.0 (compatible; MonFilSport/1.0)"
TSDB_KEY = os.environ.get("TSDB_KEY", "123")
LANGS = {"fr": ("fr", "CH", "CH:fr"), "de": ("de", "CH", "CH:de"),
         "en": ("en-GB", "GB", "GB:en"), "pt": ("pt-PT", "PT", "PT:pt-150")}

def norm(s):
    s = unicodedata.normalize("NFD", (s or "").lower())
    return "".join(c for c in s if unicodedata.category(c) != "Mn")

def get(url, timeout=25):
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()

# ---------- classement des news ----------
KW_TRANSFER = ["mercato", "transfert", "transfer", "recrue", "signe ", "signature", "prolong", "piste", "cible",
               "offre", "interet", "interesse", "convoite", "vise ", "pret ", "depart", "rumeur", "wechsel",
               "geruch", "vertrag", "verlang", "interesse an", "transferencia", "contratacao", "reforco",
               "renova", "bid", "linked", "target", "loan", "signing", "move for", "deal", "agreement", "accord"]
KW_OFFICIAL = ["officiel", "official", "oficial", "offiziell", "here we go", "confirme", "confirmed", "est arrive", "s'engage"]
KW_INJURY = ["blesse", "blessure", "forfait", "indisponible", "absent", "touche", "operation", "operé", "rechute",
             "verletz", "ausfall", "faellt aus", "fallt aus", "lesao", "lesionado", "injury", "injured", "ruled out",
             "sidelined", "hamstring", "muscle", "cheville", "genou", "ischio"]
KW_MATCH = ["victoire", "defaite", "match nul", "s'impose", "battu", "bat ", "score", "but de", "doublé", "triplé",
            "remporte", "chute", "renverse", "compo", "derby", "sieg", "niederlage", "remis", "vitoria", "derrota",
            "empate", "win over", "beat ", "draw", "defeat", "vs", "face a", "contre", "journee", "spieltag", "jornada"]

KW_GOSSIP = ["changement de ski", "change de ski", "marque de ski", "nouveaux skis", "equipementier", "materiel",
             "technicien", "serviceman", "servicemann", "skiwechsel", "materialwechsel", "trainerwechsel", "polemique",
             "clash", "tension", "dispute", "critique", "coup de gueule", "retraite", "comeback", "sponsor", "head ",
             "rossignol", "atomic", "fischer", "van deer", "salomon", "kastle", "kaestle", "stockli", "voelkl", "volkl"]

def classify(title):
    t = norm(title)
    if any(k in t for k in KW_GOSSIP):
        return "coulisses", None
    if any(k in t for k in KW_TRANSFER):
        return "transfert", not any(k in t for k in KW_OFFICIAL)
    if any(k in t for k in KW_INJURY):
        return "blessure", None
    if re.search(r"\b\d{1,2}\s*[-:]\s*\d{1,2}\b", t) or any(k in t for k in KW_MATCH):
        return "match", None
    return "club", None

def feed_url(query):
    lang = "fr"
    m = re.match(r"^([a-z]{2}):(.*)$", query)
    if m and m.group(1) in LANGS:
        lang, query = m.group(1), m.group(2)
    hl, gl, ceid = LANGS[lang]
    q = urllib.parse.quote(query + " when:7d")
    return f"https://news.google.com/rss/search?q={q}&hl={hl}&gl={gl}&ceid={ceid}", lang

def parse_feed(xml_bytes):
    out = []
    root = ET.fromstring(xml_bytes)
    for it in root.iter("item"):
        title = (it.findtext("title") or "").strip()
        link = (it.findtext("link") or "").strip()
        src_el = it.find("source")
        source = (src_el.text or "").strip() if src_el is not None and src_el.text else ""
        if source and title.endswith(" - " + source):
            title = title[: -len(" - " + source)].strip()
        elif not source and " - " in title:
            title, source = title.rsplit(" - ", 1)
        try:
            dt = parsedate_to_datetime(it.findtext("pubDate") or "")
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=timezone.utc)
        except Exception:
            continue
        if title and link.startswith("https://"):
            out.append({"title": title, "url": link, "source": source, "dt": dt})
    return out

def title_key(t):
    return re.sub(r"[^a-z0-9]+", " ", norm(t)).strip()[:80]

def update_news(teams, old):
    now = datetime.now(timezone.utc)
    cutoff = now - timedelta(days=KEEP_DAYS)
    by_id = {n["id"]: n for n in old if n.get("id")}
    seen_titles = {title_key(n["title"]) for n in old}
    added = 0
    for t in teams:
        base = {"foot": ["basket", "volley", "handball", "futsal", "femin", "women", "frauen", "wsl", "esport"],
                "hockey": ["football", "basket", "unihockey", "frauen", "women", "femin", "u20", "juniors"]}.get(t.get("sport"), [])
        excl = [norm(x) for x in base + t.get("exclude", [])]
        kws = [norm(x) for x in t.get("kw", [])] or [norm(t["name"])]
        for q in t.get("queries", []):
            url, lang = feed_url(q)
            strict = '"' not in q  # requete entre guillemets = deja precise
            try:
                items = parse_feed(get(url))
            except Exception as e:
                print(f"  ! {t['id']} '{q}': {e}", file=sys.stderr)
                continue
            for it in items:
                if it["dt"] < cutoff:
                    continue
                nt = norm(it["title"])
                if any(x in nt for x in excl) or (strict and not any(k in nt for k in kws)):
                    continue
                key = title_key(it["title"])
                if not key or key in seen_titles:
                    continue
                nid = t["id"] + "-" + hashlib.sha1(key.encode()).hexdigest()[:10]
                if nid in by_id:
                    continue
                cat, rumeur = classify(it["title"])
                doc = {"id": nid, "team": t["id"], "title": it["title"], "source": it["source"], "url": it["url"],
                       "date": it["dt"].astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
                       "added": int(time.time() * 1000), "cat": cat, "lang": lang}
                if cat == "transfert":
                    doc["rumeur"] = bool(rumeur)
                by_id[nid] = doc
                seen_titles.add(key)
                added += 1
            time.sleep(1)
    news = [n for n in by_id.values() if n.get("date", "") >= cutoff.strftime("%Y-%m-%d")]
    news.sort(key=lambda n: n["date"], reverse=True)
    per, kept = {}, []
    for n in news:
        per[n["team"]] = per.get(n["team"], 0) + 1
        if per[n["team"]] <= MAX_PER_TEAM:
            kept.append(n)
    print(f"news: +{added}, total {len(kept)}")
    return kept

# ---------- matchs (TheSportsDB) ----------
def tsdb(path, **params):
    url = f"https://www.thesportsdb.com/api/v1/json/{TSDB_KEY}/{path}?" + urllib.parse.urlencode(params)
    return json.loads(get(url).decode("utf-8") or "{}")

def ev_time(e):
    ts = e.get("strTimestamp")
    if ts:
        try:
            return datetime.fromisoformat(ts.replace("Z", "")).replace(tzinfo=timezone.utc)
        except Exception:
            pass
    d, h = e.get("dateEvent"), e.get("strTime") or "00:00:00"
    try:
        return datetime.fromisoformat(f"{d}T{h[:8]}").replace(tzinfo=timezone.utc)
    except Exception:
        return None

COMP = {"German Bundesliga": "Bundesliga", "English Premier League": "Premier League",
        "Portuguese Primeira Liga": "Liga Portugal", "UEFA Champions League": "Ligue des champions",
        "UEFA Europa League": "Ligue Europa", "UEFA Conference League": "Ligue Conférence",
        "German DFB Pokal": "Coupe d'Allemagne", "German DFB-Pokal": "Coupe d'Allemagne", "DFB Pokal": "Coupe d'Allemagne", "English League Cup": "Coupe de la Ligue",
        "English FA Cup": "FA Cup", "Swiss National League": "National League",
        "Portuguese Taca de Portugal": "Coupe du Portugal", "Champions Hockey League": "Champions Hockey League"}

def comp(e):
    l = e.get("strLeague") or ""
    return COMP.get(l, l)

def side(e, tid):
    return str(e.get("idHomeTeam")) == str(tid)

def update_matches(teams, old, ids):
    out = dict(old)
    for t in teams:
        if not t.get("tsdb") or t.get("sport") == "ski":
            continue
        try:
            tid = ids.get(t["id"])
            if not tid:
                res = tsdb("searchteams.php", t=t["tsdb"]).get("teams") or []
                want = "Ice Hockey" if t["sport"] == "hockey" else "Soccer"
                res = [r for r in res if r.get("strSport") == want] or res
                if not res:
                    continue
                tid = res[0]["idTeam"]
                ids[t["id"]] = tid
            m = {}
            last = (tsdb("eventslast.php", id=tid).get("results") or [])
            if last:
                e = last[0]
                home = side(e, tid)
                hs, as_ = e.get("intHomeScore"), e.get("intAwayScore")
                if hs not in (None, "") and as_ not in (None, ""):
                    a, b = (int(hs), int(as_)) if home else (int(as_), int(hs))
                    m["last"] = {"date": e.get("dateEvent"), "opp": e.get("strAwayTeam") if home else e.get("strHomeTeam"),
                                 "home": home, "score": f"{a}-{b}", "result": "V" if a > b else "D" if a < b else "N",
                                 "comp": comp(e)}
            nxt = (tsdb("eventsnext.php", id=tid).get("events") or [])
            nxt = [e for e in nxt if (ev_time(e) or datetime.max.replace(tzinfo=timezone.utc)) > datetime.now(timezone.utc) - timedelta(hours=3)]
            if nxt:
                e = nxt[0]
                home = side(e, tid)
                dt = ev_time(e)
                m["next"] = {"date": dt.strftime("%Y-%m-%dT%H:%M:%SZ") if dt else e.get("dateEvent"),
                             "opp": e.get("strAwayTeam") if home else e.get("strHomeTeam"), "home": home,
                             "comp": comp(e)}
            if m:
                prev_tv = ((old.get(t["id"]) or {}).get("next") or {}).get("tv")
                if prev_tv and "next" in m and "tv" not in m["next"] and (old.get(t["id"]) or {}).get("next", {}).get("opp") == m["next"]["opp"]:
                    m["next"]["tv"] = prev_tv
                out[t["id"]] = m
            time.sleep(2)
        except Exception as e:
            print(f"  ! matchs {t['id']}: {e}", file=sys.stderr)
    return out

def load(name, default):
    try:
        with open(os.path.join(DATA, name), encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return default

def save(name, obj):
    with open(os.path.join(DATA, name), "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=1)

def main():
    teams = load("teams.json", [])
    if os.environ.get("ONLY") != "matches":
        save("news.json", update_news(teams, load("news.json", [])))
    if os.environ.get("ONLY") != "news":
        ids = load("tsdb_ids.json", {})
        save("matches.json", update_matches(teams, load("matches.json", {}), ids))
        save("tsdb_ids.json", ids)
    save("status.json", {"updatedAt": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")})

if __name__ == "__main__":
    main()
