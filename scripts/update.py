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
import html as htmlmod
from html.parser import HTMLParser
from datetime import datetime, timezone, timedelta
from email.utils import parsedate_to_datetime

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA = os.path.join(ROOT, "data")
KEEP_DAYS = 10
UA = "Mozilla/5.0 (compatible; MonFilSport/1.0)"
TSDB_KEY = os.environ.get("TSDB_KEY", "123")
LANGS = {"fr": ("fr", "CH", "CH:fr"), "de": ("de", "CH", "CH:de"),
         "en": ("en-GB", "GB", "GB:en"), "pt": ("pt-PT", "PT", "PT:pt-150")}

def norm(s):
    s = unicodedata.normalize("NFD", (s or "").lower())
    return "".join(c for c in s if unicodedata.category(c) != "Mn")

def get(url, timeout=25, data=None, headers=None, limit=None):
    h = {"User-Agent": UA, "Accept-Language": "fr,en;q=0.8", "Cookie": "CONSENT=YES+cb"}
    h.update(headers or {})
    req = urllib.request.Request(url, data=data, headers=h)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read(limit) if limit else r.read()

# ---------- classement des news ----------
MAX_MAIN, MAX_GROUP, MAX_SKI = 20, 8, 14
KW_TRANSFER = ["mercato", "transfert", "recrue", "signe ", "signature", "prolong", "piste", "cible", "viseur",
               "offre", "interet", "interesse", "convoite", "courtise", "vise ", "pret ", "depart", "rumeur", "wechsel",
               "geruch", "vertrag", "transferencia", "contratacao", "reforco", "renova", "transfer", "bid ", "linked",
               "target", "loan", "signing", "move for", "agreement", "accord", "clause"]
KW_OFFICIAL = ["officiel", "official", "oficial", "offiziell", "here we go", "confirme", "confirmed", "s'engage"]
KW_INJURY = ["blesse", "blessure", "forfait", "indisponible", "operation", "rechute", "verletz", "ausfall",
             "lesao", "lesionado", "injury", "injured", "ruled out", "sidelined", "ischio", "ligament", "fracture"]
KW_MATCH = ["victoire", "defaite", "match nul", "s'impose", "battu", "bat ", "remporte", "renverse", "derby",
            "sieg", "niederlage", "vitoria", "derrota", "empate", "win over", "beat ", "defeat", "podium", "gagne",
            "triomphe", "domine", "wins ", "won ", "1er", "premiere victoire"]
KW_GOSSIP = ["changement de ski", "change de ski", "marque de ski", "nouveaux skis", "nouvelle marque", "equipementier",
             "materiel", "technicien", "serviceman", "servicemann", "skiwechsel", "materialwechsel", "trainerwechsel",
             "polemique", "clash", "coup de gueule", "tacle", "retraite", "comeback", "sponsor", "head ", "rossignol",
             "atomic", "fischer", "van deer", "salomon", "kastle", "stockli", "voelkl", "volkl", "dynastar", "nordica",
             "en froid", "reglement de comptes", "brouille", "sanction", "suspendu", "amende"]
NOISE = ["pronostic", "prognostico", "vorhersage", "prediction", "tipp ", "palpite", "prono ", "cotes", "paris sportif", "betting", "odds", "tips", "billet", "ticket", "streaming",
         "en direct", "live :", "live:", "direct :", "minute par minute", "heure et chaine", "chaine tv", "quelle chaine",
         "tv channel", "how to watch", "where to watch", "live stream", "u17", "u18", "u19", "u20", "u21", "u23",
         "youth league", "juniors", "espoirs", "feminin", "women", "frauen", "wsl", "quiz", "fantasy", "fpl ",
         "ea fc", "replay", "highlights", "compos probables", "compo probable", "predicted lineup", "predicted xi",
         "probable lineup", "voraussichtliche aufstellung", "ticker", "liveblog", "noten", "player ratings",
         "notes des joueurs", "les notes", "resume et buts", "video :", "en images", "photos :", "horaire", "programme tv"]
BAD_SOURCES = ["facebook", "youtube", "instagram", "tiktok", "twitter", "reddit", "pinterest", "sportskeeda",
               "newsnow", "dailymotion", "bettingexpert", "oddschecker", "flashscore", "sofascore", "livescore"]
TRUSTED = ["equipe", "rmc", "eurosport", "footmercato", "foot mercato", "le parisien", "20 minutes", "24 heures", "blick",
           "le matin", "rts.ch", "rts sport", "watson", "le temps", "la region", "planete hockey", "kicker", "sport bild", "bild",
           "abendzeitung", "tz.de", "merkur", "sky", "sport1", "suddeutsche", "sueddeutsche", "fcbinside", "spox",
           "bbc", "guardian", "football.london", "evening standard", "athletic", "independent", "telegraph",
           "a bola", "record", "o jogo", "maisfutebol", "expresso", "srf", "nzz", "tages-anzeiger", "ski-nordique",
           "skiracing", "fis-ski", "ski chrono", "orf.at", "krone", "stuttgarter", "nrk", "vg.no", "dagbladet", "maxifoot",
           "madeinfoot", "but!", "le10sport", "onze mondial", "so foot", "tribuna"]
FOREIGN = re.compile(r"[Ѐ-ӿ֐-ۿ฀-๿぀-ヿ一-鿿가-힯]")
STOP = set("le la les de des du un une et a au aux en pour sur dans avec par the of to in and for on at is der die das und von mit o a os as do da em".split())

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

def clean_title(t):
    t = re.sub(r"\s+", " ", t).strip()
    t = re.sub(r"^(video|vid[ée]o|direct|live|exclu|officiel|info|breaking|urgent)\s*[:\-–|.]\s*", "", t, flags=re.I)
    t = re.sub(r"\s*[|•]\s*[^|•]{2,40}$", "", t)
    t = re.sub(r"[\U0001F300-\U0001FAFF☀-➿]+", "", t).strip(" -–:|")
    if len(t) > 150:
        t = t[:147].rsplit(" ", 1)[0] + "…"
    return t[:1].upper() + t[1:] if t else t

def tokens(t):
    return {w for w in re.findall(r"[a-z0-9]+", norm(t)) if len(w) > 2 and w not in STOP}

def similar(a, b):
    if not a or not b:
        return False
    return len(a & b) / max(1, min(len(a), len(b))) >= 0.6

def feed_url(query):
    lang = "fr"
    m = re.match(r"^([a-z]{2}):(.*)$", query)
    if m and m.group(1) in LANGS:
        lang, query = m.group(1), m.group(2)
    hl, gl, ceid = LANGS[lang]
    q = urllib.parse.quote(query + " when:4d")
    return f"https://news.google.com/rss/search?q={q}&hl={hl}&gl={gl}&ceid={ceid}", lang

def parse_feed(xml_bytes):
    out = []
    root = ET.fromstring(xml_bytes)
    for it in root.iter("item"):
        title = (it.findtext("title") or "").strip()
        link = (it.findtext("link") or "").strip()
        src_el = it.find("source")
        source = (src_el.text or "").strip() if src_el is not None and src_el.text else ""
        site = ""
        if src_el is not None and src_el.get("url"):
            site = urllib.parse.urlparse(src_el.get("url")).netloc.replace("www.", "")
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
            out.append({"title": title, "url": link, "source": source, "site": site, "dt": dt})
    return out

def title_key(t):
    return re.sub(r"[^a-z0-9]+", " ", norm(t)).strip()[:80]

def has_kw(text, kws):
    return any(re.search(r"(?<![a-z0-9])" + re.escape(k) + r"(?![a-z0-9])", text) for k in kws if k)

def score(n, skier_kw):
    s = {"coulisses": 3.5, "transfert": 2.6, "blessure": 2.2, "match": 1.8, "club": 1.0}.get(n["cat"], 1)
    src = norm(n.get("source", "") + " " + n.get("site", ""))
    if any(k in src for k in TRUSTED):
        s += 2
    if n.get("lang") == "fr":
        s += 0.6
    if n["team"] == "ski" and has_kw(norm(n["title"]), skier_kw):
        s += 1.5
    try:
        age = (datetime.now(timezone.utc) - datetime.fromisoformat(n["date"].replace("Z", "+00:00"))).total_seconds() / 3600
    except Exception:
        age = 48
    return s - age / 18

def update_news(teams, old):
    now = datetime.now(timezone.utc)
    cutoff = now - timedelta(days=KEEP_DAYS)
    skiers = load("skiers.json", [])
    skier_kw = [norm(x.get("search") or x.get("name", "")) for x in skiers if x.get("search") or x.get("name")]
    by_id = {n["id"]: n for n in old if n.get("id")}
    merged = {m["id"] for n in old for m in n.get("more", []) if m.get("id")}
    # re-verifie les anciennes news avec les regles actuelles (ex. infos hors sujet deja enregistrees)
    tmap = {t["id"]: t for t in teams}
    for nid, n in list(by_id.items()):
        t = tmap.get(n["team"])
        if not t:
            del by_id[nid]
            continue
        if t.get("sport") == "ski":
            continue
        nt = norm(n.get("orig") or n["title"]) + " " + norm(n["title"])
        src = norm(n.get("source", "") + " " + n.get("site", ""))
        kws = [norm(x) for x in t.get("kw", [])] or [norm(t["name"])]
        own = [norm(x) for x in t.get("own", [])]
        excl = [norm(x) for x in t.get("exclude", []) + NOISE]
        if any(x in nt for x in excl) or not (has_kw(nt, kws) or (own and any(o in src for o in own))):
            del by_id[nid]
    added = 0
    for t in teams:
        base = {"foot": ["volley", "basket", "handball", "futsal", "hockey"], "hockey": ["football", "basket", "unihockey"],
                "ski": ["ski de fond", "biathlon", "saut a ski", "snowboard", "freestyle", "langlauf", "skicross"]}.get(t.get("sport"), [])
        excl = [norm(x) for x in base + t.get("exclude", []) + NOISE]
        kws = [norm(x) for x in t.get("kw", [])] or [norm(t["name"])]
        own = [norm(x) for x in t.get("own", [])]
        if t.get("sport") == "ski":
            kws += skier_kw
        for q in t.get("queries", []):
            url, lang = feed_url(q)
            try:
                items = parse_feed(get(url))
            except Exception as e:
                print(f"  ! {t['id']} '{q}': {e}", file=sys.stderr)
                continue
            for it in items:
                if it["dt"] < cutoff:
                    continue
                title = clean_title(it["title"])
                nt = norm(title)
                src = norm(it["source"] + " " + it["site"])
                if len(title) < 25 or FOREIGN.search(title) or FOREIGN.search(it["source"]):
                    continue
                if any(x in nt for x in excl) or any(b in src for b in BAD_SOURCES):
                    continue
                if not has_kw(nt, kws) and not (own and any(o in src for o in own)):
                    continue  # le titre doit parler du club (sauf site officiel du club)
                cat, rumeur = classify(title)
                if t.get("sport") == "ski" and cat == "club" and not has_kw(nt, skier_kw):
                    continue  # ski : seulement coulisses, resultats et skieurs suivis
                nid = t["id"] + "-" + hashlib.sha1(title_key(title).encode()).hexdigest()[:10]
                if nid in by_id or nid in merged:
                    continue
                doc = {"id": nid, "team": t["id"], "title": title, "source": it["source"], "site": it["site"],
                       "url": it["url"], "date": it["dt"].astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
                       "added": int(time.time() * 1000), "cat": cat, "lang": lang}
                if cat == "transfert":
                    doc["rumeur"] = bool(rumeur)
                by_id[nid] = doc
                added += 1
            time.sleep(1)
    kept = cap_news(teams, list(by_id.values()), factor=3)
    print(f"news: +{added}, total {len(kept)}")
    return kept

def team_cap(t):
    return MAX_SKI if t.get("sport") == "ski" else MAX_GROUP if t.get("group") else MAX_MAIN

def cap_news(teams, news, factor=1):
    skiers = load("skiers.json", [])
    skier_kw = [norm(x.get("search") or x.get("name", "")) for x in skiers if x.get("search") or x.get("name")]
    cut = (datetime.now(timezone.utc) - timedelta(days=KEEP_DAYS)).strftime("%Y-%m-%d")
    kept = []
    for t in teams:
        mine = [n for n in news if n["team"] == t["id"] and n.get("date", "") >= cut]
        mine.sort(key=lambda n: score(n, skier_kw) + 0.4 * len(n.get("more", [])), reverse=True)
        kept += mine[:team_cap(t) * factor]
    kept.sort(key=lambda n: n["date"], reverse=True)
    return kept

# ---------- regrouper la meme info venant de plusieurs journaux ----------
GENERIC = set(norm(w) for w in """national league ligue nationale hockey football foot ski coupe monde champions league
 premier bundesliga liga portugal europa conference janvier fevrier mars avril mai juin juillet aout septembre octobre
 novembre decembre lundi mardi mercredi jeudi vendredi samedi dimanche les des une nos son ses leur suisse officiel
 mercato video direct transfert rumeur info exclu breaking lions fc hc club""".split())

def entities(title, team_words):
    """Noms propres du titre : un seul mot-cle par nom (ex. 'Roberto De Zerbi' -> 'zerbi')."""
    ws = re.findall(r"[A-Za-zÀ-ÿ][\w'’\-]*|[^\sA-Za-zÀ-ÿ]+", title)
    out, run = set(), []
    def flush():
        good = [p for w in run for p in [norm(x) for x in re.split(r"['’\-]", w)]
                if len(p) >= 3 and p not in GENERIC and p not in team_words and p not in STOP]
        if good:
            out.add(ALIAS.get(good[-1], good[-1]))
        run.clear()
    for i, w in enumerate(ws):
        cap = w[:1].isupper() and w[:1].isalpha()
        if i == 0 and cap and not w.isupper() and not (len(ws) > 1 and ws[1][:1].isupper()):
            continue  # 1er mot : majuscule de phrase, sauf prenom + nom
        if cap or (run and norm(w) in ("de", "van", "von", "da", "dos", "del", "di", "le")):
            run.append(w)
        else:
            flush()
    flush()
    return out

WEAK = set("""contre face avant apres match matchs saison pour par plus est sont aux sur ses son sa nul leur qui que
 pas tout tous apres lors fait faire veut doit peut entre sans sous vers chez deja encore comme mais aussi tres
 cet cette ces hiver ete soir demain hier aujourd joueur joueurs equipe club coach entraineur annonce selon nouvelle nouveau premier premiere dernier derniere
 victory against after before season player players team says could would with from into over will has have""".split())

# memes clubs/pays ecrits autrement (surnoms, allemand, anglais)
ALIAS = {"ajoulots": "ajoie", "jurassiens": "ajoie", "zug": "zoug", "zougois": "zoug", "bern": "berne", "bernois": "berne",
         "biel": "bienne", "biennois": "bienne", "gotteron": "fribourg", "fribourgeois": "fribourg", "genf": "geneve",
         "servette": "geneve", "genevois": "geneve", "grenats": "geneve", "emmentalois": "langnau", "tigers": "langnau",
         "luganesi": "lugano", "bianconeri": "lugano", "leventins": "ambri", "piotta": "ambri", "grisons": "davos",
         "lakers": "rapperswil", "saint": "st", "lausannois": "lausanne", "vaudois": "lausanne", "zurich": "zsc",
         "zurichois": "zsc", "munchen": "munich", "muenchen": "munich", "spurs": "tottenham", "aguias": "benfica"}

def same_story(a, b, team_words):
    if title_key(a["title"]) == title_key(b["title"]):
        return True
    ta, tb = a["_tk"] - team_words - WEAK, b["_tk"] - team_words - WEAK
    if min(len(ta), len(tb)) < 2:
        return False
    short = min(len(ta), len(tb)) < 3
    common = ta & tb
    sim = len(common) / max(1, min(len(ta), len(tb)))
    ent = a["_en"] & b["_en"]
    return (sim >= 0.5 and not short) or len(ent) >= 2 or (len(ent) >= 1 and len(common) >= 3)

def matches_group(n, host, w):
    return any(same_story(n, m, w) for m in [host] + host.get("_mem", []))

def cluster(news, teams):
    """Fusionne les news d'un meme club qui racontent la meme chose (48 h d'ecart max)."""
    tw = {t["id"]: {norm(w) for w in re.findall(r"\w+", " ".join([t["name"]] + t.get("cluster_ignore", t.get("kw", []))))} for t in teams}
    dedupe = {t["id"]: t.get("dedupe_with", []) for t in teams}
    def ts(n):
        try:
            return datetime.fromisoformat(n["date"].replace("Z", "+00:00")).timestamp()
        except Exception:
            return 0
    al = lambda ws: {ALIAS.get(w, w) for w in ws}
    for n in news:
        if n.get("cv") != 2:
            n.pop("more", None)
        n["cv"] = 2
    for n in news:
        n["_tk"] = al(tokens(n["title"]))
        n["_en"] = al(entities(n["title"], tw.get(n["team"], set())))
        n["_ts"] = ts(n)
    skiers = load("skiers.json", [])
    skier_kw = [norm(x.get("search") or x.get("name", "")) for x in skiers if x.get("search") or x.get("name")]
    later = {t for t, d in dedupe.items() if d}
    order = sorted(news, key=lambda n: (n["team"] not in later, bool(n.get("summary")), score(n, skier_kw)), reverse=True)
    heads, out, fused, dropped = {}, [], 0, 0
    for n in order:
        w = tw.get(n["team"], set())
        # deja dans la carte d'un club suivi -> pas besoin dans la carte generale
        if any(same_story(n, h, w | tw.get(o, set())) and abs(n["_ts"] - h["_ts"]) < 172800
               for o in dedupe.get(n["team"], []) for h in heads.get(o, [])):
            dropped += 1
            continue
        host = next((h for h in heads.get(n["team"], []) if abs(n["_ts"] - h["_ts"]) < 172800 and matches_group(n, h, w)), None)
        if host is None:
            heads.setdefault(n["team"], []).append(n)
            out.append(n)
            continue
        fused += 1
        host.setdefault("_mem", []).append({"title": n["title"], "_tk": n["_tk"], "_en": n["_en"]})
        more = host.setdefault("more", [])
        for m in [n] + n.get("more", []):
            if m.get("source") and m.get("source") in [host.get("source")] + [x.get("source") for x in more]:
                if m is n:
                    more.append({"id": n["id"], "dup": 1})
                continue
            more.append({k: m[k] for k in ("id", "title", "source", "site", "url", "link", "date") if m.get(k)})
        if not host.get("summary") and n.get("summary"):
            host["summary"] = n["summary"]
    for n in news:
        for k in ("_tk", "_en", "_ts", "_mem"):
            n.pop(k, None)
        if "more" in n:
            n["more"].sort(key=lambda m: m.get("dup", 0))
    print(f"regroupement: {fused} doublons fusionnes, {dropped} deja dans un club suivi")
    return cap_news(teams, out)

# ---------- traduction en francais ----------
FR_HINT = re.compile(r"\b(le|la|les|des|du|une|est|pour|avec|dans|sur|apres|contre|qui|pas)\b")

def translate(text):
    url = ("https://translate.googleapis.com/translate_a/single?client=gtx&sl=auto&tl=fr&dt=t&q="
           + urllib.parse.quote(text))
    data = json.loads(get(url, timeout=15).decode("utf-8"))
    out = "".join(seg[0] for seg in (data[0] or []) if seg and seg[0])
    src = data[2] if len(data) > 2 and isinstance(data[2], str) else ""
    return out.strip(), src

def translate_news(news, limit=250):
    done = errors = 0
    for d in news:
        if d.get("tr") or done >= limit:
            continue
        if d.get("lang", "fr") == "fr" and len(FR_HINT.findall(norm(d["title"]))) >= 2:
            d["tr"] = 1
            continue
        try:
            t, src = translate(d["title"])
        except Exception as e:
            print(f"  ! traduction: {e}", file=sys.stderr)
            errors += 1
            if errors >= 6:
                break
            time.sleep(3)
            continue
        d["tr"] = 1
        done += 1
        ok = src and not src.startswith("fr") and (d.get("lang") != "fr" or src[:2] in ("en", "de", "pt", "es", "it", "nl"))
        if ok and t and t.lower() != d["title"].lower():
            d["orig"], d["from"], d["title"] = d["title"], src, clean_title(t)
            if d.get("cat") == "club":
                c, r = classify(d["title"])
                d["cat"] = c
                if c == "transfert":
                    d["rumeur"] = bool(r)
        time.sleep(0.3)
    print(f"traductions: {done}")
    return news

# ---------- resume de chaque news ----------
def gnews_real_url(url):
    """Retrouve l'adresse du journal derriere un lien Google News."""
    p = urllib.parse.urlparse(url)
    parts = p.path.split("/")
    if p.netloc != "news.google.com" or len(parts) < 3 or parts[-2] not in ("articles", "read"):
        return url
    art = parts[-1]
    page = get(f"https://news.google.com/articles/{art}", timeout=15).decode("utf-8", "replace")
    sg = re.search(r'data-n-a-sg="([^"]+)"', page)
    ts = re.search(r'data-n-a-ts="([^"]+)"', page)
    if not sg or not ts:
        return url
    inner = ('["garturlreq",[["X","X",["X","X"],null,null,1,1,"US:en",null,1,null,null,null,null,null,0,1],'
             '"X","X",1,[1,1,1],1,1,null,0,0,null,0],"%s",%s,"%s"]' % (art, ts.group(1), sg.group(1)))
    body = "f.req=" + urllib.parse.quote(json.dumps([[["Fbv4je", inner]]]))
    resp = get("https://news.google.com/_/DotsSplashUi/data/batchexecute", timeout=15, data=body.encode(),
               headers={"Content-Type": "application/x-www-form-urlencoded;charset=UTF-8"}).decode("utf-8", "replace")
    parsed = json.loads(resp.split("\n\n")[1])[:-2]
    real = json.loads(parsed[0][2])[1]
    return real if isinstance(real, str) and real.startswith("http") else url

class MetaParser(HTMLParser):
    def __init__(self):
        super().__init__()
        self.meta = {}
    def handle_starttag(self, tag, attrs):
        if tag != "meta":
            return
        a = {k.lower(): (v or "") for k, v in attrs}
        key = (a.get("property") or a.get("name") or "").lower()
        if key in ("og:description", "twitter:description", "description") and a.get("content"):
            self.meta.setdefault(key, a["content"])

def teaser(page_url):
    raw = get(page_url, timeout=15, limit=1_500_000)
    m = re.search(rb'charset=["\']?([A-Za-z0-9_-]+)', raw[:4000])
    enc = m.group(1).decode() if m else "utf-8"
    try:
        txt = raw.decode(enc, "replace")
    except LookupError:
        txt = raw.decode("utf-8", "replace")
    head = txt.split("</head>", 1)[0]
    mp = MetaParser()
    try:
        mp.feed(head)
    except Exception:
        pass
    cands = [htmlmod.unescape(v).strip() for v in mp.meta.values()]
    cands = [re.sub(r"\s+", " ", c) for c in cands if len(c) > 40]
    if not cands:
        return ""
    t = max(cands, key=len)
    t = re.sub(r"\s*[|–]\s*[^|–.]{3,80}$", "", t).strip()  # enleve " | Nom du site, slogan"
    if len(t) > 700:
        cut = t[:700]
        t = cut[: max(cut.rfind(". "), cut.rfind("! "), cut.rfind("? "), 400) + 1].strip() + " …"
    return t

def enrich(news, limit=70):
    done = 0
    for d in news:
        if d.get("enr", 0) >= 2 or done >= limit:
            continue
        d["enr"] = d.get("enr", 0) + 1
        done += 1
        try:
            real = gnews_real_url(d["url"])
            if real != d["url"]:
                d["link"] = real
                if not d.get("site"):
                    d["site"] = urllib.parse.urlparse(real).netloc.replace("www.", "")
            if "news.google.com" in (d.get("link") or d["url"]):
                continue
            s = teaser(d.get("link") or d["url"])
            if s and title_key(s)[:60] != title_key(d.get("orig") or d["title"])[:60]:
                if not (len(FR_HINT.findall(norm(s))) >= 3):
                    try:
                        tr, src = translate(s)
                        if tr and src and not src.startswith("fr"):
                            s = tr
                    except Exception:
                        pass
                d["summary"] = s
                d["enr"] = 2
        except Exception as e:
            print(f"  ! resume {d['id']}: {e}", file=sys.stderr)
        time.sleep(0.8)
    print(f"resumes: {done} essais, {sum(1 for d in news if d.get('summary'))} avec resume")
    return news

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
        news = translate_news(update_news(teams, load("news.json", [])))
        save("news.json", enrich(translate_news(cluster(news, teams))))
    if os.environ.get("ONLY") != "news":
        ids = load("tsdb_ids.json", {})
        save("matches.json", update_matches(teams, load("matches.json", {}), ids))
        save("tsdb_ids.json", ids)
    save("status.json", {"updatedAt": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")})

if __name__ == "__main__":
    main()
