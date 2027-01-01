#!/usr/bin/env python3
"""Mon fil sport - met a jour data/news.json et data/matches.json.

Lance toutes les 2 heures par GitHub Actions. Aucune dependance :
uniquement la bibliotheque standard de Python 3.
- News : flux RSS Google News (en francais par defaut) pour chaque requete
  definie dans data/teams.json, triees en transfert / blessure / match / club.
- Matchs : API gratuite TheSportsDB (dernier et prochain match).
"""
import json, os, re, sys, time, unicodedata, hashlib
import urllib.request, urllib.parse, urllib.error
import xml.etree.ElementTree as ET
import html as htmlmod
from html.parser import HTMLParser
from datetime import datetime, timezone, timedelta
from email.utils import parsedate_to_datetime

START = time.time()
import faulthandler, socket
socket.setdefaulttimeout(30)  # aucune connexion ne peut bloquer indefiniment
faulthandler.dump_traceback_later(19 * 60, exit=False)  # si ca bloque encore : on saura ou
BUDGET = 13 * 60  # au-dela, on arrete les extras (resumes, lectures) et on enregistre

def time_left():
    return BUDGET - (time.time() - START)

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA = os.path.join(ROOT, "data")
KEEP_DAYS = 10
UA = "Mozilla/5.0 (compatible; MonFilSport/1.0)"
TSDB_KEY = os.environ.get("TSDB_KEY", "123")
LANGS = {"fr": ("fr", "CH", "CH:fr"), "de": ("de", "CH", "CH:de"),
         "en": ("en-GB", "GB", "GB:en"), "pt": ("pt-PT", "PT", "PT:pt-150")}

def norm(s):
    s = unicodedata.normalize("NFD", (s or "").lower().replace("’", "'").replace("`", "'"))
    return "".join(c for c in s if unicodedata.category(c) != "Mn")

def get(url, timeout=25, data=None, headers=None, limit=None):
    h = {"User-Agent": UA, "Accept-Language": "fr,en;q=0.8", "Cookie": "CONSENT=YES+cb"}
    h.update(headers or {})
    req = urllib.request.Request(url, data=data, headers=h)
    # avec un carnet de cookies : certains journaux redirigent en boucle sans
    opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor())
    with opener.open(req, timeout=timeout) as r:
        return r.read(limit) if limit else r.read()

# ---------- classement des news ----------
MAX_MAIN, MAX_GROUP, MAX_SKI = 20, 8, 14
KW_TRANSFER = ["mercato", "transfert", "recrue", "signe ", "signature", "prolong", "piste", "cible", "viseur",
               "offre", "interet", "interesse", "convoite", "courtise", "vise ", "pret ", "depart", "rumeur", "wechsel",
               "geruch", "vertrag", "transferencia", "contratacao", "reforco", "renova", "transfer", "bid ", "linked",
               "target", "loan", "signing", "move for", "agreement", "accord", "clause", "verpflicht", "unterschreib",
               "holt ", "verlaesst", "rejoint", "rejoindra", "rejoindre", "saison prochaine", "nachste saison", "naechste saison",
               "nachster saison", "naechster saison", "verlasst", "debarque", "quitte ", "engage ", "joins ", "joining", "s'engage"]
KW_OFFICIAL = ["officiel", "official", "oficial", "offiziell", "here we go", "confirme", "confirmed", "s'engage", "a prolonge",
               "prolonge son", "prolonge le contrat", "prolonge jusqu", "prolongation du contrat", "annonce la prolongation",
               "finira la saison", "jusqu'au terme", "verlangert", "renova", "renovou", "extends contract", "signs new"]
KW_INJURY = ["blesse", "blessure", "forfait", "indisponible", "operation", "rechute", "verletz", "ausfall",
             "lesao", "lesionado", "injury", "injured", "ruled out", "sidelined", "ischio", "ligament", "fracture"]
KW_MATCH = ["victoire", "defaite", "match nul", "s'impose", "battu", "bat ", "remporte", "renverse", "derby",
            "sieg", "niederlage", "vitoria", "derrota", "empate", "win over", "beat ", "defeat", "podium", "gagne",
            "triomphe", "domine", "wins ", "won ", "1er", "premiere victoire", "revanche", "tirs au but", "prolongation",
            "enchaine", "serie de victoires", "a la suite", "s'incline", "chute ", "battent", "victoires", "succes",
            "neutralisent", "accroche", "freine", "derby", "remontada", "s'imposent"]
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
         "notes des joueurs", "les notes", "resume et buts", "video :", "en images", "photos :", "photo :", "foto:", "fotos:", "▶", "📺", "horaire", "programme tv",
         "emprego", "offre d'emploi", "oferta de emprego", "telepizza", "apartamento", "moradia", "imobiliario"]
BAD_SOURCES = ["facebook", "youtube", "instagram", "tiktok", "twitter", "reddit", "pinterest", "sportskeeda",
               "newsnow", "dailymotion", "bettingexpert", "oddschecker", "flashscore", "sofascore", "livescore"]
TRUSTED = ["swisshabs", "hockeyfans", "planete hockey", "planetehockey", "rts", "equipe", "rmc", "eurosport", "footmercato", "foot mercato", "le parisien", "20 minutes", "24 heures", "blick",
           "le matin", "rts.ch", "rts sport", "watson", "le temps", "la region", "planete hockey", "kicker", "sport bild", "bild",
           "abendzeitung", "tz.de", "merkur", "sky", "sport1", "suddeutsche", "sueddeutsche", "fcbinside", "spox",
           "bbc", "guardian", "football.london", "evening standard", "athletic", "independent", "telegraph",
           "a bola", "record", "o jogo", "maisfutebol", "expresso", "srf", "nzz", "tages-anzeiger", "ski-nordique",
           "skiracing", "fis-ski", "ski chrono", "orf.at", "krone", "stuttgarter", "nrk", "vg.no", "dagbladet", "maxifoot",
           "madeinfoot", "but!", "le10sport", "onze mondial", "so foot", "tribuna"]
FOREIGN = re.compile(r"[Ѐ-ӿ֐-ۿ฀-๿぀-ヿ一-鿿가-힯]")
STOP = set("le la les de des du un une et a au aux en pour sur dans avec par the of to in and for on at is der die das und von mit o a os as do da em".split())

KW_TIFO = ["tifo", "choreo", "choreografie", "choreographie", "choregraphie", "chorégraphie", "fan-choreo", "fankurve",
           "sudkurve", "suedkurve", "banderole", "spruchband", "fanmarsch", "cortege des supporters"]
def classify(title):
    t = norm(title)
    if any(k in t for k in KW_TIFO):
        return "tifo", None
    if any(k in t for k in KW_GOSSIP):
        return "coulisses", None
    hits = [k for k in KW_TRANSFER if k in t]
    is_match = re.search(r"\b\d{1,2}\s*[-:]\s*\d{1,2}\b", t) or any(k in t for k in KW_MATCH)
    if hits and not (is_match and set(hits) <= {"signe ", "offre", "depart", "accord", "interet"}):
        return "transfert", not any(k in t for k in KW_OFFICIAL)
    if any(k in t for k in KW_INJURY):
        return "blessure", None
    if re.search(r"\b\d{1,2}\s*[-:]\s*\d{1,2}\b", t) or any(k in t for k in KW_MATCH):
        return "match", None
    return "club", None

CRUMBS = {"sport", "sports", "fussball", "football", "foot", "bundesliga", "fussball-bundesliga", "premier league",
          "news", "actualite", "actualites", "nachrichten", "desporto", "futebol", "bayern", "vfb", "hockey", "eishockey"}
MEDIA = {"sky sport", "sky sports", "sky sport news", "sky.de", "kicker", "bild", "sport bild", "sport1", "tz", "abendzeitung",
         "transfermarkt", "90min", "goal", "goal.com", "the athletic", "football.london", "football london", "bbc sport",
         "record", "a bola", "o jogo", "maisfutebol", "l'equipe", "rmc sport", "foot mercato", "le matin", "blick", "watson",
         "24 heures", "rts", "srf", "nzz", "mundo deportivo", "marca", "as", "sport", "the guardian", "the independent",
         "evening standard", "london evening standard", "daily mail", "mirror", "the sun", "espn", "fcbinside", "tribuna"}
# erreurs de traduction connues (jargon du foot traduit mot a mot)
TR_FIX = [(r"\bgr[eè]ve\b", "strike", "offensive"), (r"\bfrappe de transfert\b", "strike", "offensive de transfert"),
          (r"\bOG\b", "OG", "csc"), (r"\ble patron\b", "boss", "l'entraîneur"), (r"\bpatron des Spurs\b", "boss", "entraîneur des Spurs"),
          (r"\bdéchirante\b", "", "fracassante"), (r"\bclubber\b", "", "joueur de club"),
          (r"\b[Pp]ackage surprise\b", "surprise package", "La surprise"), (r"\bl'édenté\b", "toothless", "l'inoffensif"),
          (r"\bcsc\b", "", "csc"), (r"\bdoublé de\b", "", "doublé de"),
          (r"\bFraude\b", "Swindon", "Swindon"), (r"\b([Ll]e) Bayer\b(?! Leverkusen)", "Bayer", r"\1 Bayer Leverkusen")]
def tr_fix(orig, out):
    for pat, need, rep in TR_FIX:
        if not need or need.lower() in (orig or "").lower():
            out = re.sub(pat, rep, out)
    out = re.sub(r"Bayer Leverkusen Leverkusen", "Bayer Leverkusen", out)
    return out

def strip_crumbs(t, source=""):
    """'Titre - Bayern - SZ.de' / 'Bundesliga - Titre' / 'Ang. : Titre' -> 'Titre'."""
    t = re.sub(r"^(Ang|All|Esp|Ita|Por|Fra|Ned|Hol|Tur|Sui|Bel|Arg|Bré|Bre|Mex|Eco|Sco|Aut|Gre|Rus|Ukr|USA|Mon)\.?\s*:\s*", "", t)
    t = re.sub(r"^(Hockey sur glace|Hockey|Ski alpin|Ski|Football|Foot|Fussball|Fußball|Eishockey|Futebol|Premier League|PL|"
               r"Bundesliga|Liga Portugal|National League|NL|Mercato|Transferts?|Transfer|Exclu|Exclusif|Exclusive|Officiel|Official|"
               r"Breaking|Update|Info)\s*[:|]\s+(?=\S)", "", t, flags=re.I)
    t = re.sub(r"\s+[–-]\s+(rapport|report|reports|exclusif|exclusive|officiel|official|vid[eé]o|live)\s*$", "", t, flags=re.I)
    m = re.match(r"^([A-ZÀ-Ý0-9'’ .&-]{3,32})\s+[–-]\s+(?=\S)(.{20,})$", t)
    if m and m.group(1).upper() == m.group(1) and any(ch.isalpha() for ch in m.group(1)):
        t = m.group(2)  # « ZSC LIONS – », « NATIONAL LEAGUE – », « GENÈVE – »
    t = re.sub(r"\s*[:–-]\s*(actualit[ée]s|news|nouvelles)( et rumeurs| and rumou?rs| und ger[üu]chte)? (sur|on|zu|about) [^:]{3,40}$", "", t, flags=re.I)
    src = norm(source)
    for _ in range(3):
        m = re.match(r"^(.*\S)\s+[-–|]\s+([^-–|]{2,30})$", t)
        if not m:
            break
        seg = norm(m.group(2)).strip(" .")
        if (src and (seg == src or seg in src or src in seg)) or seg in CRUMBS or seg in MEDIA or re.search(r"\.(de|ch|fr|com|pt|co\.uk|net)$", seg):
            t = m.group(1)
        else:
            break
    m = re.match(r"^(.{2,28}?)\s+[-–]\s+(.{25,})$", t)
    if m and norm(m.group(1)).replace("ß", "ss").strip() in CRUMBS | {"fussball-bundesliga", "2. bundesliga", "champions league", "liga portugal"}:
        t = m.group(2)
    return t.strip()

# anciens joueurs, joueurs pretes, ex-stars : pas l'equipe premiere actuelle
EX_PLAYER = re.compile(r"(?<![a-z])(ex-[a-z]|ex [a-z]+-?(spieler|star|profi|joueur|jogador)|ehemalige[rn]?|leihspieler|"
                       r"leihgabe|verliehene[rn]?|ancien(ne)?s? (joueur|joueuse|star|pro|professionnel|capitaine|gardien|attaquant|"
                       r"defenseur|milieu|international|pensionnaire|lion|aigle|du |de l)|joueur prete|joueurs pretes|prete par|"
                       r"former [a-z]+ (star|player|striker|midfielder|defender|keeper|captain|boss|manager)|former (star|player)|"
                       r"ex-?(tottenham|spurs|bayern|benfica|vfb|palace)|antigo (jogador|avancado|medio|defesa|guarda-redes|capitao)|"
                       r"emprestado|cedido|loanee|loaned out|on loan at|out on loan)")
def ex_player(text, t=None):
    """Ancien joueur / joueur prete DU club suivi (« ex-Bayern » compte pour le Bayern, pas pour Benfica ou Palhinha joue)."""
    nt = norm(text)
    for m in EX_PLAYER.finditer(nt):
        if t is None:
            return True
        win = nt[max(0, m.start() - 25):m.end() + 35]
        words = [norm(w) for w in [t["name"]] + [k for k in t.get("kw", []) if len(k) > 2][:8]]
        if any(re.search(r"(?<![a-z])" + re.escape(w), win) for w in words if w):
            return True
    return False

def clean_title(t):
    t = re.sub(r"\s+", " ", t).strip()
    t = strip_crumbs(t)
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

def _clean_html(x):
    x = re.sub(r"<!\[CDATA\[|\]\]>", "", x or "")
    x = htmlmod.unescape(re.sub(r"<[^>]+>", " ", x))
    x = re.sub(r"L.article .{0,200}est apparu en premier sur .*$", "", x)
    return re.sub(r"\s+", " ", x).strip()

GQ = {"blocked": False}  # recherches Google News bloquees pour ce passage
FEEDMEMO = {}  # un meme flux sert a plusieurs clubs : on ne le telecharge qu'une fois

def parse_direct(xml_bytes, name):
    """Flux RSS d'un journal (sans passer par Google) : titre, lien direct, date, chapeau."""
    out = []
    xml_bytes = re.sub(rb'xmlns="http://purl.org/rss/1.0/"', b"", xml_bytes)  # flux RSS 1.0 (ex. tz.de)
    root = ET.fromstring(xml_bytes)
    for it in root.iter("item"):
        title = _clean_html(it.findtext("title"))
        link = (it.findtext("link") or "").strip()
        raw = (it.findtext("pubDate") or it.findtext("{http://purl.org/dc/elements/1.1/}date") or "").strip()
        try:
            dt = parsedate_to_datetime(raw)
        except Exception:
            try:
                dt = datetime.fromisoformat(raw.replace("Z", "+00:00"))
            except Exception:
                continue
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        desc = _clean_html(it.findtext("description"))
        if desc and title_key(desc)[:50] == title_key(title)[:50]:
            desc = ""
        if title and link.startswith("http"):
            out.append({"title": title, "url": link, "source": name, "dt": dt, "desc": desc[:900],
                        "site": urllib.parse.urlparse(link).netloc.replace("www.", "")})
    A = "{http://www.w3.org/2005/Atom}"
    for it in root.iter(A + "entry"):  # flux Atom (ex. watson)
        title = _clean_html(it.findtext(A + "title"))
        le = it.find(A + "link[@rel='alternate']") or it.find(A + "link")
        link = (le.get("href") if le is not None else "") or ""
        raw = (it.findtext(A + "published") or it.findtext(A + "updated") or "").strip()
        try:
            dt = datetime.fromisoformat(raw.replace("Z", "+00:00"))
        except Exception:
            continue
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        desc = _clean_html(it.findtext(A + "summary") or it.findtext(A + "content"))
        if desc and title_key(desc)[:50] == title_key(title)[:50]:
            desc = ""
        if title and link.startswith("http"):
            out.append({"title": title, "url": link, "source": name, "dt": dt, "desc": desc[:900],
                        "site": urllib.parse.urlparse(link).netloc.replace("www.", "")})
    return out

def title_key(t):
    return re.sub(r"[^a-z0-9]+", " ", norm(t)).strip()[:80]

def has_kw(text, kws):
    return any(re.search(r"(?<![a-z0-9])" + re.escape(k) + r"(?![a-z0-9])", text) for k in kws if k)

HOCKEY_CTX = ["hockey", "eishockey", "national league", "ligue nationale", "match", "matchs", "victoire", "defaite",
              "s'impose", "s'incline", "tirs au but", "penalty", "prolongation", "derby", "gardien", "attaquant", "defenseur",
              "entraineur", "coach", "patinoire", "glace", "lions", "play-off", "playoffs", "saison reguliere", "but", "buts",
              "classement", "sieg", "niederlage", "spiel", "trainer", "sturmer", "verteidiger", "goalie", "torhuter", "transfer",
              "transfert", "contrat", "prolonge", "signe", "renfort", "blessure", "blesse", "suspendu", "serie", "succes",
              "vaudoise arena", "zsc", "lhc", "tigers", "lakers", "kloten", "ajoie", "ambri", "langnau", "hockeyeur",
              "hockeyeurs", "hockeyeuse", "hc", "ehc", "sc", "cp", "ev"]

def team_match(nt, t):
    """Le titre parle-t-il du club ? Les mots 'faibles' (ex. 'Lausanne', la ville) doivent etre accompagnes
    d'un mot du sport (ex. 'hockey', 'victoire', 'gardien'), sinon c'est peut-etre une autre info (manif, piscine...)."""
    strong = [norm(x) for x in t.get("kw", [])] or [norm(t["name"])]
    if has_kw(nt, strong):
        return True
    weak = [norm(x) for x in t.get("weak", [])]
    return bool(weak) and has_kw(nt, weak) and has_kw(nt, [norm(x) for x in t.get("ctx", HOCKEY_CTX)])

NOISE_N = None
# news qui n'apportent presque rien a lire (direct, compositions, photos, videos...) : mots entiers
LOWVAL = ["2eme mi-temps", "1ere mi-temps", "mi-temps", "halbzeit", "intervalo", "minute par minute", "direct", "en direct", "live", "liveticker", "live-ticker", "compositions", "composition", "aufstellung",
          "aufstellungen", "lineups", "line-ups", "onze", "xi", "o onze", "spielinfos", "informations sur le jeu", "bilder",
          "fotos", "fotogalerie", "galerie", "photos", "en images", "na integra", "en integralite", "in voller lange",
          "em direto", "direto", "relato", "cm radio", "reportagem", "as it happened", "live blog", "video", "videos",
          "videos:", "multimedia", "images", "les images", "autres matchs", "autres matches", "les buteurs des",
          "die tore der", "os golos da", "resultats et classement", "arbitre", "arbitres", "arbitrage", "schiedsrichter",
          "referee", "referees", "ref watch", "arbitro", "arbitragem", "var"]
LOWVAL_N = None
# news hors sport (tram aux couleurs du club, enquete de police...) : on ne garde que le sport
HORS_SPORT = ["tram", "rame", "transports publics", "strassenbahn"]
def bex(t):
    return [norm(x) for x in t.get("body_exclude", []) + HORS_SPORT]
def low_value(text):
    global LOWVAL_N
    if LOWVAL_N is None:
        LOWVAL_N = [norm(x) for x in LOWVAL]
    return has_kw(norm(text), LOWVAL_N)

WOMEN = ["frauen", "damen", "spielerin", "spielerinnen", "nationalspielerin", "frauen-bundesliga", "women's", "womens", "wsl",
         "liga bpi", "feminino", "feminina", "feminine", "feminines", "joueuse", "joueuses", "equipe feminine", "lionesses",
         "dfb-frauen", "women's super league", "championnat feminin", "d1 arkema", "jogadoras", "uwcl", "women's champions league", "champions league feminina",
         "liga dos campeoes feminina", "ligue des champions feminine", "frauen-champions-league", "futebol feminino", "frauenfussball"]
FLUFF = ["schema de jeu", "spielschema", "liveticker", "live-ticker", "feuille de match", "spielbericht", "match sheet", "ficha de jogo", "audioconference", "audio-conference", "medienkonferenz", "weihnachtsmarkt", "marche de noel", "newsblog", "news-blog", "liveblog", "live-blog", "blog d'actualite", "fan-shop", "instagram", "memes", "meme prefere", "tiktok", "programme du football", "programme du week-end", "quiz", "horoscope", "- effectif 20", "effectif 2027", "- national league (", "audio-conference de", "informations sur le jeu", "dernieres actualites, potins", "statistiques et donnees du match", "latest news, transfer gossip", "spielinfos", "spielinformationen"]
def excluded(nt, t):
    """Mots exclus du club (mots entiers, ex. 'volley', 'benfica b') + bruit general (pronostics...)."""
    global NOISE_N
    if NOISE_N is None:
        NOISE_N = [norm(x) for x in NOISE]
    if t.get("sport") in ("foot", "hockey") and ex_player(nt, t):
        return True
    if has_kw(nt, FLUFF):
        return True
    return has_kw(nt, [norm(x).strip() for x in t.get("exclude", [])] + [norm(x) for x in HORS_SPORT]) or any(x in nt for x in NOISE_N) or low_value(nt)

OTHER_PATHS = ["/modalidades", "/basquetebol", "/basket", "/hoquei", "/futsal", "/voleibol", "/volei", "/andebol",
               "/handball", "/eishockey", "/volleyball", "/futebol-feminino", "/frauen"]
OTHER_SPORTS = ["nba", "lebron", "76ers", "bronny", "wnba", "hoquei", "hoquei em patins", "basquetebol", "basket", "baskets", "basketball", "euroleague", "easycredit bbl", "voleibol", "volei", "volleyball",
                "andebol", "handball", "futsal", "polo aquatico", "water polo", "rink hockey", "eishockey", "futebol feminino",
                "feminino", "feminina", "women's", "frauen", "basquete", "pallavolo", "pallacanestro", "rugby", "raguebi",
                "rugbi", "vrac"]

LOW_SRC = ["lfm", "lfm.ch", "fcbinside", "fcinside", "tribuna", "fichajes", "sportwitness", "sport witness", "teamtalk", "caughtoffside",
           "footballinsider", "hitc", "givemesport", "footballfancast", "tottenhamhotspurnews", "spurs-web", "glorioso1904",
           "africafoot", "90min", "fussballtransfers", "eplindex", "canoticias", "dailystar", "express.co.uk", "senego",
           "rdcsport", "footnews.be", "score.fr", "football-talk", "sport-ivoire", "ysscores", "tufutbolero", "footballtransfers"]

def score(n, skier_kw):
    s = {"coulisses": 3.5, "transfert": 2.6, "blessure": 2.2, "match": 1.8, "club": 1.0}.get(n["cat"], 1)
    src = norm(n.get("source", "") + " " + n.get("site", ""))
    if any(k in src for k in TRUSTED):
        s += 2
    if any(k in src for k in LOW_SRC):  # sites de fans / a rumeurs : passent apres les vrais journaux
        s -= 2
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
            n["title"] = strip_crumbs(n["title"], n.get("source", "")) or n["title"]
            continue
        nt = norm(n.get("orig") or n["title"]) + " " + norm(n["title"])
        src = norm(n.get("source", "") + " " + n.get("site", ""))
        kws = [norm(x) for x in t.get("kw", [])] or [norm(t["name"])]
        own = [norm(x) for x in t.get("own", [])]
        excl = [norm(x) for x in t.get("exclude", []) + NOISE]
        # les mots exclus se testent sur le titre d'origine (la traduction peut ajouter "espoirs", "dames"...)
        n["title"] = strip_crumbs(n["title"], n.get("source", "") + " " + n.get("site", "")) or n["title"]
        if n.get("orig"):
            n["title"] = tr_fix(n["orig"], n["title"])
        if n.get("orig"):
            n["orig"] = strip_crumbs(n["orig"], n.get("source", "") + " " + n.get("site", "")) or n["orig"]
        if t.get("sport") in ("foot", "hockey") and (ex_player(n["title"], t) or ex_player(n.get("orig") or "", t)):
            del by_id[nid]
            continue
        if t["id"] == "lhc" and not has_kw(norm(n.get("orig") or n["title"]), ["lausanne", "lhc", "lions", "lausanne-hc", "vaudoise arena", "malley"]) \
                and has_kw(norm(n["title"]), ["geneve-servette", "servette", "gshc", "aigles", "grenats", "gotteron", "sierre", "viege", "berne", "zoug", "davos",
                                               "lugano", "ambri", "bienne", "kloten", "langnau", "ajoie", "rapperswil", "zsc", "ehc", "hc sierre"]):
            n["team"] = "nl"  # parle d'un autre club : c'est une news du hockey suisse, pas du LHC
            n["id"] = "nl-" + n["id"].split("-", 1)[-1]
            by_id.pop(nid, None)
            by_id[n["id"]] = n
            continue
        if t["id"] == "nl" and has_kw(norm(n["title"]), ["gotteron", "geneve-servette", "servette", "gshc", "fribourg", "geneve"]) \
                and not has_kw(norm(n["title"]), ["lausanne", "lhc"]) and not has_kw(norm(n["title"]), ["douay"]):
            del by_id[nid]  # jamais de news de Geneve ou Fribourg (sauf si elles touchent Lausanne)
            continue
        if excluded(norm(n.get("orig") or n["title"]), t) or not (team_match(nt, t) or n.get("feed_all") or (n.get("body_ok") and t.get("rescue")) or (own and any(o in src for o in own) and (not t.get("rescue") or n.get("summary")))):
            del by_id[nid]
            continue
        if n.get("cat") != "coulisses":  # reclasse avec les mots-cles actuels (titre traduit + original)
            c, r = classify(n["title"] + " " + n.get("orig", ""))
            n["cat"] = c
            if c == "transfert":
                n["rumeur"] = bool(r)
    added = 0
    checked = set(load("checked.json", []))  # news deja controlees (texte lu, hors sujet)
    rescue = []
    for t in teams:
        base = {"foot": ["volley", "basket", "handball", "futsal", "hockey"], "hockey": ["football", "basket", "unihockey"],
                "ski": ["ski de fond", "biathlon", "saut a ski", "snowboard", "freestyle", "langlauf", "skicross"]}.get(t.get("sport"), [])
        excl = [norm(x) for x in base + t.get("exclude", []) + NOISE]
        kws = [norm(x) for x in t.get("kw", [])] or [norm(t["name"])]
        own = [norm(x) for x in t.get("own", [])]
        if t.get("sport") == "ski":
            kws += skier_kw
        # recherches Google : la moitie a chaque passage (en alternance), pour ne pas se faire bloquer
        hour = datetime.now(timezone.utc).hour
        qs = [q for i, q in enumerate(t.get("queries", [])) if i == 0 or (i + hour) % 2 == 0]
        sources = [("f", f) for f in t.get("feeds", [])] + [("q", q) for q in qs]
        for kind, q in sources:
            direct = kind == "f"
            try:
                if direct:
                    if q["url"] not in FEEDMEMO:
                        FEEDMEMO[q["url"]] = parse_direct(get(q["url"], timeout=20), q["name"])
                    lang, items = q.get("lang", "fr"), FEEDMEMO[q["url"]]
                else:
                    if GQ["blocked"]:
                        continue
                    url, lang = feed_url(q)
                    items = parse_feed(get(url))
            except urllib.error.HTTPError as e:
                if not direct and e.code == 429:
                    GQ["blocked"] = True  # Google News bloque : on arrete les recherches pour ce passage
                    print("  ! Google News limite les recherches : on continue avec les journaux lus directement", file=sys.stderr)
                else:
                    print(f"  ! {t['id']} '{q if not direct else q['name']}': {e}", file=sys.stderr)
                continue
            except Exception as e:
                print(f"  ! {t['id']} '{q if not direct else q['name']}': {e}", file=sys.stderr)
                continue
            for it in items:
                if it["dt"] < cutoff:
                    continue
                title = clean_title(it["title"])
                nt = norm(title)
                src = norm(it["source"] + " " + it["site"])
                if len(title) < 25 or FOREIGN.search(title) or FOREIGN.search(it["source"]):
                    continue
                if excluded(nt, t) or has_kw(nt, [norm(x) for x in base]) or any(b in src for b in BAD_SOURCES):
                    continue
                body_check = False
                if not team_match(nt, t) and not (direct and q.get("all")):
                    if not t.get("rescue") and not (own and any(o in src for o in own)):
                        continue
                    if t.get("rescue"):
                        body_check = True  # le titre ne nomme pas le club (meme sur le site du club) : on lira l'article avant
                cat, rumeur = classify(title)
                if t.get("sport") == "ski" and cat == "club" and not has_kw(nt, skier_kw):
                    continue  # ski : seulement coulisses, resultats et skieurs suivis
                nid = t["id"] + "-" + hashlib.sha1(title_key(title).encode()).hexdigest()[:10]
                if nid in by_id or nid in merged or nid in checked:
                    continue
                doc = {"id": nid, "team": t["id"], "title": title, "source": it["source"], "site": it["site"],
                       "url": it["url"], "date": it["dt"].astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
                       "added": int(time.time() * 1000), "cat": cat, "lang": lang}
                if cat == "transfert":
                    doc["rumeur"] = bool(rumeur)
                if direct and it.get("desc") and (low_value(it["desc"][:120]) or "highlights" in norm(it["desc"][:120])):
                    continue  # le chapeau annonce une video / des images
                if direct:
                    doc["link"] = it["url"]  # lien direct : pas besoin de passer par Google
                    if it.get("desc"):
                        doc["desc"] = it["desc"]
                    if q.get("all"):
                        doc["feed_all"] = 1
                if body_check:
                    if not any(r[0]["id"] == nid for r in rescue):
                        rescue.append((doc, kws, excl))
                    continue
                by_id[nid] = doc
                added += 1
            time.sleep(1)
    # titres sans le nom du club (ex. "X rejoindra Zoug la saison prochaine") : on lit l'article
    saved, per, saved_try = 0, {}, 0
    for doc, kws, excl in sorted(rescue, key=lambda r: r[0]["date"], reverse=True):
        if time_left() < 9 * 60 or GN["blocked"] or saved_try >= 14:
            break
        if per.get(doc["team"], 0) >= 3:
            continue
        saved_try += 1
        per[doc["team"]] = per.get(doc["team"], 0) + 1
        checked.add(doc["id"])
        try:
            real = gnews_real_url(doc["url"])
            if "news.google.com" in real:
                checked.discard(doc["id"])  # adresse pas trouvee : on reessaiera
                continue
            txt = teaser(real)
            ntx = norm(txt)
            # le club doit etre cite des le debut de l'article (pas juste en passant)
            tt = tmap[doc["team"]]
            own_src = any(norm(o) in norm(doc.get("source", "") + " " + doc.get("site", "")) for o in tt.get("own", []))
            other = has_kw(ntx[:900], bex(tt))  # equipe feminine, juniors...
            if txt and (team_match(ntx[:250], tt) or own_src) and not other and not any(has_kw(ntx, [x]) for x in excl):
                doc["link"], doc["body_ok"], doc["sum_raw"] = real, 1, txt
                by_id[doc["id"]] = doc
                saved += 1
        except Exception as e:
            print(f"  ! lecture {doc['id']}: {e}", file=sys.stderr)
        time.sleep(0.8)
    save("checked.json", sorted(checked)[-4000:])
    kept = cap_news(teams, list(by_id.values()), factor=3)
    print(f"news: +{added}, {saved} recuperees en lisant l'article, total {len(kept)}")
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
 mercato video direct transfert rumeur info exclu breaking lions fc hc club munich nous vous city sv vfb tsg
 spurs aguias encarnados""".split())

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
# meme histoire racontee avec d'autres mots (ex. « police attrape des ultras » = « debordements, interpellations »)
for _w in ("ultras", "hooligans", "interpellations", "interpelles", "interpellation", "arrestations", "arretes", "police",
           "policiere", "detention", "debordements", "debordement", "violences", "violence", "emeute", "emeutes",
           "perquisitions", "perquisition", "casseurs", "krawalle", "randale", "chaoten"):
    ALIAS[_w] = "violence"

VIDEO_PATHS = ["/play/", "/video/", "/videos/", "/video-", "/multimedia/", "/tv/"]  # pages video : rien a lire

DISCIPLINES = {"geant", "slalom", "descente", "super", "combine", "riesenslalom", "abfahrt"}
_SKI = []

def ski_names():
    if not _SKI:
        for x in load("skiers.json", []):
            k = norm(x.get("search") or x.get("name", "")).split()
            if k and len(k[-1]) >= 4:
                _SKI.append(k[-1])
    return _SKI

OPP_SKIP = {"city", "united", "fc", "hotspur", "sc", "hc", "club", "sv", "tsg", "vfl", "vfb", "1899", "afc", "cf", "sl", "sad",
            "fk", "ac", "as", "ssc", "rb", "borussia", "1.", "town", "athletic", "albion", "rovers", "wanderers", "county", "ev", "ehc"}
OPP_ALIAS = {"bremen": ["breme"], "munchen": ["munich"], "koln": ["cologne"], "mainz": ["mayence"], "porto": ["fc porto"],
             "gotteron": ["fribourg"], "servette": ["geneve"], "bern": ["berne"], "zug": ["zoug"], "biel": ["bienne"],
             "lisboa": ["lisbonne"], "sporting": ["sporting"], "praha": ["prague"], "london": ["londres"]}

def match_events():
    ev = {}
    for tid, m in load("matches.json", {}).items():
        if not isinstance(m, dict):
            continue
        for g in (m.get("results") or [])[:4] + ([m["next"]] if m.get("next") else []):
            try:
                ko = datetime.fromisoformat(str(g["date"]).replace("Z", "+00:00"))
                if ko.tzinfo is None:
                    ko = ko.replace(tzinfo=timezone.utc)
            except Exception:
                continue
            words = [w for w in re.findall(r"[a-z0-9]+", norm(g.get("opp", ""))) if len(w) >= 4 and w not in OPP_SKIP]
            words += [a for w in words for a in OPP_ALIAS.get(w, [])]
            if words:
                info = {k: g.get(k) for k in ("opp", "score", "result", "home", "comp") if g.get(k) is not None}
                ev.setdefault(tid, []).append((ko.timestamp(), words, f"{tid}:{words[0]}:{ko.date()}", info))
    return ev

def match_key(n, ev):
    """Avant-match, compte rendu, reactions du meme match : la meme cle -> un seul article."""
    if n.get("cat") == "transfert":
        return None
    text = norm(" ".join([n["title"], n.get("orig", ""), (n.get("desc") or n.get("summary") or "")[:300]]))
    for ko, words, key, info in ev.get(n["team"], []):
        d = n["_ts"] - ko
        if (-36 * 3600 < d < 30 * 3600 and has_kw(text, words)) or \
                (0 < d < 20 * 3600 and not n["_en"] and n.get("cat") in ("match", "club", "blessure")):
            n["_game"] = info  # « Tottenham retombe dans ses travers » le soir du match
            return key
    return None

def same_story(a, b, team_words):
    if a.get("_mk") and a.get("_mk") == b.get("_mk"):
        return True
    if "violence" in a["_tk"] and "violence" in b["_tk"] and abs(a.get("_ts", 0) - b.get("_ts", 0)) < 7 * 86400:
        return True  # debordements de supporters : une seule histoire (police, ultras, interpellations...)
    if a.get("team") == b.get("team") == "ski" and abs(a.get("_ts", 0) - b.get("_ts", 0)) < 36 * 3600:
        # meme skieur, meme course : une seule news (sauf si les disciplines sont differentes)
        names = ski_names()
        sk = {x for x in names if x in a["_tk"] and x in b["_tk"]}
        da = {d for d in DISCIPLINES if d in a["_tk"]}
        db = {d for d in DISCIPLINES if d in b["_tk"]}
        if sk and not (da and db and not (da & db)):
            return True
        # meme skieur(se) nomme(e) dans les deux titres (meme non suivi) : la meme course
        na = {norm(x) for x in re.findall(r"\b[A-ZÀ-Ý][a-zà-ÿ]{4,}", a["title"])} - GENERIC - WEAK - FR_COMMON
        nb = {norm(x) for x in re.findall(r"\b[A-ZÀ-Ý][a-zà-ÿ]{4,}", b["title"])} - GENERIC - WEAK - FR_COMMON
        if len(na & nb) >= 2 and not (da and db and not (da & db)):
            return True
    if title_key(a["title"]) == title_key(b["title"]):
        return True
    ta, tb = a["_tk"] - team_words - WEAK, b["_tk"] - team_words - WEAK
    if min(len(ta), len(tb)) < 2:
        return False
    short = min(len(ta), len(tb)) < 3
    common = ta & tb
    sim = len(common) / max(1, min(len(ta), len(tb)))
    ent = a["_en"] & b["_en"]
    if ent and a.get("cat") == b.get("cat") == "match" and abs(a.get("_ts", 0) - b.get("_ts", 0)) < 30 * 3600:
        return True  # meme adversaire, meme jour : c'est le meme match
    if ent and "match" in (a.get("cat"), b.get("cat")) and abs(a.get("_ts", 0) - b.get("_ts", 0)) < 36 * 3600:
        return True  # avant-match, compte rendu, reactions autour du meme adversaire : un seul article
    if a.get("cat") == b.get("cat") == "match" and abs(a.get("_ts", 0) - b.get("_ts", 0)) < 6 * 3600 and not (a["_en"] and b["_en"] and not ent):
        return True  # deux comptes rendus de match a moins de 6 h : le meme match
    if ent and len(common) >= 2 and abs(a.get("_ts", 0) - b.get("_ts", 0)) < 24 * 3600:
        return True  # meme joueur, meme jour, memes mots : la meme info
    return (sim >= 0.5 and not short) or len(ent) >= 2 or (len(ent) >= 1 and len(common) >= 3)

def matches_group(n, host, w):
    return any(same_story(n, m, w) for m in [host] + host.get("_mem", []))

FR_COMMON = set(norm(w) for w in """deux trois quatre cinq apres avant pour dans avec sans cette quand comment pourquoi voici
 affaire nouvelle nouveau grand grande petit encore deja enfin selon contre depuis pendant lors toujours jamais rien
 victoire defaite match saison ligue coupe""".split())

def club_words(t):
    """Mots qui designent le club lui-meme (pas ses joueurs : « Carrick » doit rester un nom pour regrouper les news)."""
    base = {norm(w) for w in re.findall(r"\w+", t["name"])} | {norm(t.get("ab", ""))}
    out = set(base)
    for k in t.get("cluster_ignore", []) + t.get("kw", []):
        ws = {norm(w) for w in re.findall(r"\w+", k)}
        if ws & base or len(k) <= 4:
            out |= ws
    return {w for w in out if w}

def merge_by_summary(news, teams):
    """Deux news du meme club dont les resumes racontent la meme chose (memes noms propres) : un seul article."""
    tw = {t["id"]: club_words(t) for t in teams}
    def ts(n):
        try:
            return datetime.fromisoformat(n["date"].replace("Z", "+00:00")).timestamp()
        except Exception:
            return 0
    info = {}
    for n in news:
        w = tw.get(n["team"], set())
        txt = (n.get("summary") or n.get("desc") or "")[:450]
        full = n["title"] + ". " + n.get("orig", "") + ". " + txt
        ent = {ALIAS.get(x, x) for x in entities(txt, w) | entities(n["title"], w) | entities(n.get("orig", ""), w)} - GENERIC
        bag = {ALIAS.get(x, x) for x in tokens(full)} - w - WEAK - GENERIC
        tn = {ALIAS.get(norm(x), norm(x)) for x in re.findall(r"\b[A-ZÀ-Ý][\wÀ-ÿ'’-]{3,}", n["title"])}
        tn = {x for x in tn if x not in w and x not in WEAK and x not in GENERIC and x not in STOP and x not in FR_COMMON}
        info[n["id"]] = (ent | tn, tokens(txt) - w, ts(n), bag, bool(txt), tn)
    out, gone, merged = [], set(), 0
    for i, a in enumerate(news):
        if a["id"] in gone:
            continue
        ea, ta, sa, ba, ha, na = info[a["id"]]
        for b in news[i + 1:]:
            if b["id"] in gone or b["team"] != a["team"]:
                continue
            eb, tb_, sb, bb, hb, nb_ = info[b["id"]]
            common = ea & eb
            ratio = len(ta & tb_) / max(1, min(len(ta), len(tb_)))
            bratio = len(ba & bb) / max(1, min(len(ba), len(bb)))
            dt = abs(sa - sb)
            same = (ha and hb and dt < 48 * 3600 and len(common) >= 3 and ratio >= 0.3 and (na & nb_ or len(common) >= 4)) or \
                   (ha and hb and dt < 36 * 3600 and len(common) >= 1 and ratio >= 0.33 and (na & nb_ or ratio >= 0.45)) or \
                   (dt < 48 * 3600 and na & nb_ and len(common) >= 2 and bratio >= 0.2)  # un nom en commun dans les titres + resumes proches
            if not same:
                continue
            gone.add(b["id"])
            merged += 1
            c = {k: b[k] for k in ("id", "title", "orig", "source", "site", "url", "link", "date", "desc") if b.get(k)}
            if b.get("summary1") or b.get("summary"):
                c["summary"] = b.get("summary1") or b["summary"]
            a.setdefault("more", []).append(c)
            a["more"].extend(b.get("more", []))
            if c.get("summary"):
                if a.get("summary"):
                    a.setdefault("summary1", a["summary"])
                    a["summary"] = mix_summaries([a["summary1"], c["summary"]])
                    a["mix"] = max(2, a.get("mix", 1) + 1)
                else:
                    a["summary"] = c["summary"]
            ea, ba = ea | eb, ba | bb
        out.append(a)
    # titre vague sans resume (« ce defenseur a convaincu le LHC ») : on le range sous l'article qui nomme le joueur
    def vague_role(n):
        m = VAGUE.search(norm(n["title"]))
        return m and m.group(2)
    keep = []
    for a in out:
        role = vague_role(a) if not a.get("summary") else None
        if role:
            cands = [b for b in out if b is not a and b["team"] == a["team"] and b.get("summary")
                     and abs(ts(a) - ts(b)) < 48 * 3600 and role in norm(b["title"] + " " + b["summary"])
                     and not vague_role(b)]
            if len(cands) == 1:
                b = cands[0]
                c = {k: a[k] for k in ("id", "title", "source", "site", "url", "link", "date", "desc") if a.get(k)}
                b.setdefault("more", []).append(c)
                b["more"].extend(a.get("more", []))
                merged += 1
                continue
        keep.append(a)
    out = keep
    print(f"regroupees grace aux resumes: {merged}")
    return out

def cluster(news, teams):
    """Fusionne les news d'un meme club qui racontent la meme chose (48 h d'ecart max)."""
    tw = {t["id"]: club_words(t) for t in teams}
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
    ev = match_events()
    for n in news:
        n["_tk"] = al(tokens(n["title"]))
        n["_en"] = al(entities(n["title"], tw.get(n["team"], set())))
        n["_ts"] = ts(n)
        n["_mk"] = match_key(n, ev)
        if n["_mk"] and n.get("cat") in ("club", "blessure") and not has_kw(norm(n["title"]), [norm(x) for x in KW_INJURY if x != "rechute"]):
            n["cat"] = "match"
    skiers = load("skiers.json", [])
    skier_kw = [norm(x.get("search") or x.get("name", "")) for x in skiers if x.get("search") or x.get("name")]
    later = {t for t, d in dedupe.items() if d}
    order = sorted(news, key=lambda n: (n["team"] not in later, bool(n.get("summary")), score(n, skier_kw)), reverse=True)
    heads, out, fused, dropped = {}, [], 0, 0
    for n in order:
        w = tw.get(n["team"], set())
        # deja dans la carte d'un club suivi -> pas besoin dans la carte generale
        win = 7 * 86400 if "violence" in n["_tk"] else 172800
        if any(same_story(n, h, w | tw.get(o, set())) and abs(n["_ts"] - h["_ts"]) < win
               for o in dedupe.get(n["team"], []) for h in heads.get(o, [])):
            dropped += 1
            continue
        host = next((h for h in heads.get(n["team"], []) if abs(n["_ts"] - h["_ts"]) < win and matches_group(n, h, w)), None)
        if host is None:
            heads.setdefault(n["team"], []).append(n)
            out.append(n)
            continue
        fused += 1
        host.setdefault("_mem", []).append({k: n.get(k) for k in ("title", "_tk", "_en", "_ts", "cat", "_mk", "team")})
        more = host.setdefault("more", [])
        for m in [n] + n.get("more", []):
            if m.get("source") and m.get("source") in [host.get("source")] + [x.get("source") for x in more]:
                if m is n:
                    more.append({"id": n["id"], "dup": 1})
                continue
            c = {k: m[k] for k in ("id", "title", "source", "site", "url", "link", "date", "desc") if m.get(k)}
            if m.get("summary1") or m.get("summary"):
                c["summary"] = m.get("summary1") or m.get("summary")
            more.append(c)
        if not host.get("summary") and n.get("summary"):
            host["summary"] = n["summary"]
    for n in news:
        if n.get("_mk") and n.get("_game") and n.get("cat") == "match":
            n["game"] = n["_game"]
        else:
            n.pop("game", None)
        for k in ("_tk", "_en", "_ts", "_mem", "_mk", "_game"):
            n.pop(k, None)
        if "more" in n:
            n["more"].sort(key=lambda m: m.get("dup", 0))
    print(f"regroupement: {fused} doublons fusionnes, {dropped} deja dans un club suivi")
    return cap_news(teams, out)

# ---------- traduction en francais ----------
FR_HINT = re.compile(r"\b(le|la|les|des|du|une|est|pour|avec|dans|sur|apres|contre|qui|pas)\b")

TR = {"blocked": False, "last": 0.0}

TRC = None    # memoire des traductions deja faites (un meme titre revient a chaque passage)
LINKS = None  # memoire des adresses reelles derriere les liens Google News

def _caches():
    global TRC, LINKS
    if TRC is None:
        TRC = load("tr_cache.json", {})
        LINKS = load("links.json", {})

def save_caches():
    if NAMES is not None:
        save("names3.json", sorted(NAMES)[-2000:])
    if TRC is not None:
        save("tr_cache.json", dict(list(TRC.items())[-3000:]))
        save("links.json", dict(list(LINKS.items())[-3000:]))

NAMES = None  # noms de famille de joueurs vus ("Bryan Zaragoza" -> Zaragoza), a ne jamais traduire
PAIR = re.compile(r"(?<![.!?:]\s)(?<!^)\b([A-Z][a-zà-ÿ]{2,})\s+([A-ZÀ-Ý][a-zà-ÿ]{2,}(?:-[A-Z][a-zà-ÿ]+)?)\b")

# mots qui ne sont jamais des noms de joueurs (clubs, villes, competitions...)
NOT_FIRST = {"Bayern", "Borussia", "Real", "Crystal", "Hertha", "Eintracht", "Union", "Werder", "Sporting", "Inter", "Manchester",
             "Aston", "West", "Nottingham", "Paris", "Olympique", "Champions", "Europa", "Conference", "Premier", "National",
             "Swiss", "Zsc", "Hc", "Ev", "Sc", "Fc", "Vfb", "Afc", "Sl", "Ehc", "Hcd", "Lhc", "Coupe", "Ligue", "Liga"}
NOT_NAME = {"league", "cup", "liga", "tour", "arena", "coach", "news", "star", "united", "city", "lions", "tigers", "club",
            "transfer", "january", "february", "march", "april", "may", "june", "july", "august", "september", "october",
            "november", "december", "munchen", "munich", "stuttgart", "bern", "zug", "lugano", "davos", "lausanne", "zurich",
            "lisboa", "lisbon", "london", "brugge", "porto", "geneve", "genf", "fribourg", "freiburg", "basel", "for",
            "whispers", "nationale", "hotspur", "palace", "gotteron", "spurs", "benfica", "bayern", "stadium", "park"}

def _names():
    global NAMES
    if NAMES is None:
        NAMES = {n for n in load("names3.json", []) if norm(n) not in NOT_NAME}
    return NAMES

def learn_names(text):
    """Apprend les noms de famille ("Bryan Zaragoza" -> Zaragoza) que Google traduirait comme une ville."""
    names = _names()
    for first, last in PAIR.findall(text or "")[:6]:
        if last in names or first in NOT_FIRST or norm(last) in NOT_NAME or "-" in last:
            continue
        try:
            t_first, t_last = _raw_tr(first)[0].strip(" ."), _raw_tr(last)[0].strip(" .")
        except Exception:
            return
        if t_first == first and t_last != last and " " not in t_last and t_last[:1].isupper():
            # vrai nom propre (ville) : meme ecrit en minuscules, Google le traduit avec une majuscule (zaragoza -> Saragosse)
            try:
                low = _raw_tr(last.lower())[0].strip(" .")
            except Exception:
                return
            if low[:1].isupper() and low != last:
                names.add(last)

def _raw_tr(text):
    key = text.strip()
    if key in TRC:
        return tuple(TRC[key])
    out, src = _translate(text)
    if out and len(key) <= 400:
        TRC[key] = [out, src]
    return out, src

def fix_names(src_text, out):
    """Remet les noms de joueurs que Google a traduits comme des villes (Zaragoza -> Saragosse)."""
    learn_names(src_text)
    names = _names()
    for n in names:
        if not out or n in out or not re.search(r"\b" + re.escape(n) + r"\b", src_text):
            continue
        try:
            t = _raw_tr(n)[0].strip(" .")
        except Exception:
            break
        if t and t != n and t in out:
            out = re.sub(r"\b(?:à |a )?" + re.escape(t) + r"\b", n, out) if t[:1].isupper() else out
    return out

def translate(text):
    _caches()
    out, src = _raw_tr(text)
    if out:
        out = tr_fix(text, out)
        try:
            out = fix_names(text, out)
        except Exception as e:
            print(f"  ! noms: {e}", file=sys.stderr)
    return out, src

def _translate(text):
    if TR["blocked"]:
        raise RuntimeError("traduction en pause (limite Google)")
    wait = 0.6 - (time.time() - TR["last"])
    if wait > 0:
        time.sleep(wait)
    TR["last"] = time.time()
    if TR.get("alt"):
        return _translate_alt(text)
    url = ("https://translate.googleapis.com/translate_a/single?client=gtx&sl=auto&tl=fr&dt=t&q="
           + urllib.parse.quote(text))
    try:
        data = json.loads(get(url, timeout=15).decode("utf-8"))
    except urllib.error.HTTPError as e:
        if e.code == 429:
            TR["alt"] = True  # premier service bloque : on passe au second
            print("  ! Google Traduction (1) limite les requetes : on passe au second service", file=sys.stderr)
            return _translate_alt(text)
        raise
    out = "".join(seg[0] for seg in (data[0] or []) if seg and seg[0])
    src = data[2] if len(data) > 2 and isinstance(data[2], str) else ""
    return out.strip(), src

def _translate_alt(text):
    """Second service de traduction Google (autre limite), utilise quand le premier bloque."""
    url = ("https://clients5.google.com/translate_a/t?client=dict-chrome-ex&sl=auto&tl=fr&q="
           + urllib.parse.quote(text))
    try:
        data = json.loads(get(url, timeout=15).decode("utf-8"))
    except urllib.error.HTTPError as e:
        if e.code == 429:
            TR["blocked"] = True
            print("  ! Google Traduction (2) limite aussi : pause jusqu'au prochain passage", file=sys.stderr)
        raise
    # formes possibles : [["texte", "en"]], ["texte"], {"sentences": [{"trans": ...}], "src": "en"}
    if isinstance(data, dict):
        out = "".join(x.get("trans", "") for x in data.get("sentences", []))
        return out.strip(), data.get("src", "")
    first = data[0] if data else ""
    if isinstance(first, list):
        out, src = str(first[0]).strip(), (first[1] if len(first) > 1 and isinstance(first[1], str) else "")
    else:
        out, src = str(first).strip(), ""
    if not out or (title_key(out) == title_key(text) and not src.startswith("fr")):
        raise RuntimeError("second service : pas de traduction")
    return out, src

def looks_french(text):
    return len(FR_HINT.findall(norm(text))) >= max(2, len(text) // 120)

def to_french(text, tries=3):
    """Traduit en francais si besoin. Renvoie None si la traduction a echoue (on ne garde pas un texte etranger)."""
    if not text or looks_french(text):
        return text
    for k in range(tries):
        if TR["blocked"]:
            return None
        try:
            tr, src = translate(text)
            if src and src.startswith("fr"):
                return text
            if tr:
                return tr
        except Exception as e:
            print(f"  ! traduction resume: {e}", file=sys.stderr)
        time.sleep(1 + 2 * k)
    return None

def translate_news(news, limit=250):
    done = errors = 0
    for d in news:
        if d.get("orig") and d.get("lang") == "fr" and str(d.get("from", ""))[:2] not in ("en", "de", "pt", "es", "it", "nl"):
            d["title"] = d.pop("orig")
            d.pop("from", None)
    for d in news:
        if time_left() < 4 * 60 or TR["blocked"]:
            break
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
GN = {"n": 0, "blocked": False, "last": 0.0}
GN_MAX = 70  # Google limite le nombre de liens qu'on peut "ouvrir" par passage

def gn_cached(url):
    _caches()
    return url.rstrip("/").split("?")[0].split("/")[-1] in LINKS

def gnews_real_url(url):
    """Retrouve l'adresse du journal derriere un lien Google News."""
    p = urllib.parse.urlparse(url)
    parts = p.path.split("/")
    if p.netloc != "news.google.com" or len(parts) < 3 or parts[-2] not in ("articles", "read"):
        return url
    _caches()
    if parts[-1] in LINKS:
        return LINKS[parts[-1]]
    if GN["blocked"] or GN["n"] >= GN_MAX:
        return url  # on reessaiera au prochain passage
    wait = 2.0 - (time.time() - GN["last"])
    if wait > 0:
        time.sleep(wait)
    GN["n"] += 1
    GN["last"] = time.time()
    try:
        real = _gnews_decode(url, parts[-1])
        if real != url:
            LINKS[parts[-1]] = real
        return real
    except urllib.error.HTTPError as e:
        if e.code == 429:
            GN["blocked"] = True
            print("  ! Google limite les requetes : pause jusqu'au prochain passage", file=sys.stderr)
            return url
        raise

def _gnews_decode(url, art):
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

class ParaParser(HTMLParser):
    """Premiers paragraphes du texte de l'article."""
    SKIP = {"script", "style", "noscript", "nav", "footer", "header", "aside", "form", "figcaption", "button"}
    def __init__(self):
        super().__init__()
        self.paras, self.cur, self.inp, self.skip = [], [], 0, 0
    def handle_starttag(self, tag, attrs):
        if tag in self.SKIP:
            self.skip += 1
        elif tag == "p":
            self.inp, self.cur = 1, []
    def handle_endtag(self, tag):
        if tag in self.SKIP and self.skip:
            self.skip -= 1
        elif tag == "p" and self.inp:
            self.inp = 0
            t = re.sub(r"\s+", " ", htmlmod.unescape("".join(self.cur))).strip()
            if t:
                self.paras.append(t)
    def handle_data(self, data):
        if self.inp and not self.skip:
            self.cur.append(data)

BAD_PARA = ["cookie", "abonn", "newsletter", "javascript", "publicit", "inscri", "lire aussi", "a lire", "©", "copyright",
            "werbung", "abo ", "abonnement", "subscribe", "sign up", "consent", "datenschutz", "anmelden", "registr",
            "app ", "telecharg", "partag", "commentaire", "assinatura", "assine", "leia tambem", "mehr zum thema",
            "lesen sie auch", "read more", "click here", "cliquez", "photo :", "foto:", "keystone", "getty"]

def body_paras(html, n=2):
    pp = ParaParser()
    try:
        pp.feed(html)
    except Exception:
        pass
    out = []
    for t in pp.paras:
        nt = norm(t)
        if 110 <= len(t) <= 700 and not any(b in nt for b in BAD_PARA) and t.count("|") < 2:
            out.append(t)
            if len(out) >= n:
                break
    return out

def teaser(page_url):
    raw = get(page_url, timeout=15, limit=1_500_000)
    m = re.search(rb'charset=["\']?([A-Za-z0-9_-]+)', raw[:4000])
    enc = m.group(1).decode() if m else "utf-8"
    try:
        txt = raw.decode(enc, "replace")
    except LookupError:
        txt = raw.decode("utf-8", "replace")
    head, _, body = txt.partition("</head>")
    mp = MetaParser()
    try:
        mp.feed(head)
    except Exception:
        pass
    cands = [htmlmod.unescape(v).strip() for v in mp.meta.values()]
    cands = [re.sub(r"\s+", " ", c) for c in cands if len(c) > 40 and not c.startswith("http")]
    paras = body_paras(body)
    if not cands and not paras:
        return ""
    t = max(cands, key=len) if cands else ""
    # complete avec le debut de l'article quand le chapeau est court
    if len(t) < 350 and paras:
        t = mix_summaries([t] + paras, limit=700) if t else mix_summaries(paras, limit=700)
    t = re.sub(r"\s*[|–]\s*[^|–.]{3,80}$", "", t).strip()  # enleve " | Nom du site, slogan"
    if len(t) > 700:
        cut = t[:700]
        t = cut[: max(cut.rfind(". "), cut.rfind("! "), cut.rfind("? "), 400) + 1].strip() + " …"
    return t

def summary_of(url, title):
    """Adresse reelle + texte de presentation du journal (traduit en francais)."""
    real = gnews_real_url(url)
    if "news.google.com" in real:
        return real, ""
    s = teaser(real)
    if not s or title_key(s)[:60] == title_key(title)[:60]:
        return real, ""
    return real, (to_french(s) or "")

def sentences(text):
    text = re.sub(r"\s*…$|\s*\.\.\.$", "", text.strip())
    return [x.strip() for x in re.split(r"(?<=[.!?»])\s+(?=[A-ZÀ-Ý«\"])", text) if len(x.strip()) > 25]

def mix_summaries(texts, limit=900):
    """Assemble plusieurs resumes en un seul texte, sans repeter ce qui est deja dit."""
    out, seen = [], []
    for t in texts:
        for snt in sentences(t):
            tk = tokens(snt)
            if not tk or any(len(tk & o) >= 3 and len(tk & o) / max(1, min(len(tk), len(o))) >= 0.55 for o in seen):
                continue
            if sum(len(x) + 1 for x in out) + len(snt) > limit:
                return " ".join(out)
            out.append(snt)
            seen.append(tk)
    return " ".join(out)

def mix_group(d, budget):
    """Pour une news vue dans plusieurs journaux : resume fait a partir de tous les articles."""
    more = [m for m in d.get("more", []) if m.get("url")]
    used = 0
    for m in more[:4]:
        if m.get("summary") or m.get("tried") or used >= budget:
            continue
        if GN["blocked"] or GN["n"] >= GN_MAX:
            break
        used += 1
        try:
            real, s = summary_of(m["url"], m.get("title", ""))
            if real != m["url"] or "news.google.com" not in m["url"]:
                m["tried"] = 1
            if real != m["url"]:
                m["link"] = real
            if s:
                m["summary"] = s
        except Exception as e:
            print(f"  ! resume (autre source) {m.get('id')}: {e}", file=sys.stderr)
        time.sleep(0.8)
    parts = [x for x in [d.get("summary1") or d.get("summary")] + [m.get("summary") for m in more[:4]] if x]
    if len(parts) >= 2:
        d.setdefault("summary1", d.get("summary") or parts[0])
        d["summary"] = mix_summaries(parts)
        d["mix"] = len(parts)
    elif parts and not d.get("summary"):
        d["summary"] = parts[0]
    return used


# ---------- vrais resumes : on lit les articles et on garde les phrases importantes ----------
JUNK_SENT = ["cookie", "abonn", "newsletter", "javascript", "publicit", "inscri", "lire aussi", "a lire", "copyright",
             "werbung", "subscribe", "sign up", "datenschutz", "anmelden", "telecharg", "commentaire", "assine",
             "leia tambem", "lesen sie auch", "read more", "click here", "cliquez", "keystone", "getty", "afp/",
             "image:", "photo:", "foto:", "video:", "live-ticker", "liveticker", "en direct", "follow us", "suivez-nous",
             "whatsapp", "instagram", "twitter", "facebook", "tiktok", "app ", "podcast", "updated", "mis a jour",
             "funcionalidade", "fonctionnalite", "autenticad", "registe-se", "registad", "fazer login", "iniciar sessao",
             "vous devez vous connecter", "connectez-vous", "einloggen", "log in", "login", "melde dich"]
FR_JUNK = ["suivez des maintenant votre club", "cela signifie que vous recevez", "contenu adapte a vos besoins",
           "ajoutez plus d'equipes", "obtenez du contenu personnalise", "utilisez egalement la fonction",
           "vous trouverez ici tous les resultats", "fonctionnalite", "vous devez vous connecter", "connectez-vous", "inscrivez-vous", "inscrit sur le site",
           "abonnez-vous", "cookies", "javascript"]
PAGE = {}  # url -> {"title": titre complet, "old": True si l'article a plus de 3 semaines}
OLD_MARK = "__old__"

def page_info(head):
    """Titre complet et date de publication lus dans l'en-tete de la page."""
    info = {}
    m = re.search(r'<meta[^>]+(?:property|name)=["\'](?:og:title|twitter:title)["\'][^>]*content=["\']([^"\']{10,300})', head, re.I) or \
        re.search(r'<meta[^>]+content=["\']([^"\']{10,300})["\'][^>]*(?:property|name)=["\'](?:og:title|twitter:title)', head, re.I)
    if m:
        info["title"] = re.sub(r"\s+", " ", htmlmod.unescape(m.group(1))).strip()
    m = re.search(r'<meta[^>]+(?:property|name)=["\'](?:og:image|twitter:image)(?::src)?["\'][^>]*content=["\'](https://[^"\'\s]{10,500})', head, re.I) or \
        re.search(r'<meta[^>]+content=["\'](https://[^"\'\s]{10,500})["\'][^>]*(?:property|name)=["\'](?:og:image|twitter:image)', head, re.I)
    if m and not re.search(r"logo|default|placeholder|favicon|sprite|share-image|fallback", m.group(1), re.I):
        info["img"] = htmlmod.unescape(m.group(1))
    dates = re.findall(r'(?:published_time|datePublished|date_published|pubdate)["\']?\s*(?:content\s*=\s*|:\s*)["\'](\d{4}-\d{2}-\d{2})', head + "", re.I)
    dates += re.findall(r'content=["\'](\d{4}-\d{2}-\d{2})[^"\']*["\'][^>]*(?:published_time|datePublished)', head, re.I)
    if dates:
        try:
            pub = datetime.strptime(dates[0], "%Y-%m-%d").replace(tzinfo=timezone.utc)  # la premiere date = celle de l'article
            info["old"] = pub < datetime.now(timezone.utc) - timedelta(days=21)
        except ValueError:
            pass
    return info

def page_html(url):
    raw = get(url, timeout=20, limit=1_500_000)
    m = re.search(rb'charset=["\']?([A-Za-z0-9_-]+)', raw[:4000])
    enc = m.group(1).decode() if m else "utf-8"
    try:
        return raw.decode(enc, "replace")
    except LookupError:
        return raw.decode("utf-8", "replace")

def article_sentences(url):
    """Les premieres phrases utiles de l'article (chapeau + debut du texte)."""
    html = page_html(url)
    head, _, body = html.partition("</head>")
    info = page_info(head)
    if "old" not in info and "datePublished" in body[:300_000]:
        info2 = page_info(body[:300_000])  # date dans le JSON-LD du corps de la page
        if "old" in info2:
            info["old"] = info2["old"]
    PAGE[url] = info
    if info.get("old"):
        return [OLD_MARK]  # vieil article remonte par Google News : on le retire
    mp = MetaParser()
    try:
        mp.feed(head)
    except Exception:
        pass
    desc = [re.sub(r"\s+", " ", htmlmod.unescape(v)).strip() for v in mp.meta.values()]
    desc = [d for d in desc if len(d) > 40 and not d.startswith("http")]
    pp = ParaParser()
    try:
        pp.feed(body)
    except Exception:
        pass
    blocks = ([max(desc, key=len)] if desc else []) + [t for t in pp.paras if 60 <= len(t) <= 1500 and t.count("|") < 2]
    out, seen = [], set()
    for b in blocks:
        b = re.sub(r"\s*[|–]\s*[^|–.]{3,80}$", "", b)
        parts = sentences(b) or [b]
        if b.rstrip().endswith(("…", "...")):
            parts = parts[:-1]  # la derniere phrase est coupee
        for snt in parts:
            snt = snt.strip()
            ns = norm(snt)
            if not (40 <= len(snt) <= 330) or any(j in ns for j in JUNK_SENT) or snt.startswith("http"):
                continue
            if not re.search(r"[.!?»\"”)]$", snt):
                continue  # phrase coupee (texte tronque par le journal)
            if snt.count(";") >= 2 or snt.count("(") >= 3 or re.search(r"spect\.|arb\.|zuschauer|schiedsrichter", ns):
                continue  # feuille de match / compositions : pas un resume
            k = title_key(snt)[:80]
            if k in seen:
                continue
            seen.add(k)
            out.append(snt)
            if len(out) >= 14:
                return out
    return out

DATA_WORDS = ["arbitres", "arbitre", "referee", "schiedsrichter", "arbitro", "spect.", "spectateurs :", "sog", "buts :", "classement", "penalites", "tirs au but :",
              "schiedsrichter", "zuschauer", "tore:", "tabelle", "rangliste", "arbitros", "assistencia", "golos:"]

def looks_like_data(x):
    """Resultats, classements, listes de buteurs... : pas une phrase a lire."""
    nx = norm(x)
    digits = sum(ch.isdigit() for ch in x)
    return (digits > 0.12 * max(1, len(x)) or len(re.findall(r"\d+\s*[-:]\s*\d+", x)) >= 3
            or any(w in nx for w in DATA_WORDS) or len(re.findall(r"\(\d", x)) >= 3)

def pick_sentences(groups, title, n=6, limit=820):
    """groups = [phrases de l'article 1, phrases de l'article 2, ...] -> les phrases qui resument le mieux,
    en evitant de repeter la meme info (chaque phrase choisie doit apporter des mots nouveaux)."""
    from collections import Counter
    df = Counter()
    for g in groups:
        for w in set(w for x in g for w in tokens(x)):
            df[w] += 1
    tf = Counter(w for g in groups for x in g for w in tokens(x))
    tt = tokens(title)
    weight = {w: tf[w] * (1 + 0.8 * (df[w] - 1)) + (3 if w in tt else 0) for w in tf}
    cands = []
    for si, g in enumerate(groups):
        for pos, x in enumerate(g):
            tk = tokens(x)
            if len(tk) >= 4 and not looks_like_data(x):
                bonus = (1.35 if pos == 0 else 1.15 if pos <= 2 else 1.0) * (1.15 if re.search(r"\d+\s*[-:]\s*\d+", x) else 1.0)
                cands.append([pos, si, x, tk, bonus])
    chosen, covered, size = [], set(), 0
    while cands and len(chosen) < n:
        def gain(c):
            new = c[3] - covered
            return sum(weight[w] for w in new) / (len(c[3]) ** 0.7) * c[4] * (len(new) / len(c[3]))
        best = max(cands, key=gain)
        if gain(best) <= 0.5 or (size + len(best[2]) > limit and chosen):
            cands.remove(best)
            if size + len(best[2]) > limit and chosen:
                continue
            break
        chosen.append(best)
        covered |= best[3]
        size += len(best[2]) + 1
        cands.remove(best)
    chosen.sort(key=lambda c: (c[0], c[1]))  # dans l'ordre de lecture
    return [c[2] for c in chosen]

def lines_to_french(lines):
    text = "\n".join(lines)
    if looks_french(text):
        return lines
    fr = to_french(text, tries=2)
    if not fr:
        return None
    out = [l.strip() for l in fr.split("\n") if l.strip()]
    return out or None

OTHER_HINT = re.compile(r"\b(der|die|das|und|nicht|ist|mit|auf|den|dem|ein|eine|noch|wird|hat|sich|von|zum|zur|im|fur|auch|bei|aus|nach|vor|sie|er|es|wir|nur|schon|uber|wurde|kann|soll|seit|gegen|beim|einen|einem|keine|the|and|with|has|was|for|that|his|their|they|have|been|will|would|after|from|this|which|who|but|not|are|were|it's|he|she|it|your|you|our|us|by|is|of|to|be|an|its|than|about|the|and|with|has|was|for|that|his|their|they|have|been|os|em|com|nao|uma|para|foi|pelo|pela|dos|das)\b")
def foreign_sent(snt):
    n = norm(snt).replace("ß", "ss").replace("ü", "u").replace("ö", "o").replace("ä", "a")
    o = len(OTHER_HINT.findall(n))
    return o >= 2 and o > len(FR_HINT.findall(n))

def fix_summary_lang(news, limit=40):
    """Resumes melanges (une phrase en allemand ou en anglais au milieu) : on traduit les phrases restees en langue etrangere."""
    done = 0
    for d in news:
        for key in ("summary",):
            txt = d.get(key)
            if not txt or done >= limit or TR["blocked"] or time_left() < 3 * 60:
                continue
            parts = re.split(r"(?<=[.!?»…])\s+", txt)
            bad = [i for i, x in enumerate(parts) if foreign_sent(x)]
            if not bad:
                continue
            done += 1
            try:
                for i in bad:
                    tr, src = translate(parts[i])
                    if tr and not (src or "").startswith("fr"):
                        parts[i] = tr
                    elif not tr:
                        parts[i] = ""
                    time.sleep(0.3)
                d[key] = " ".join(x for x in parts if x).strip()
            except Exception as e:
                print(f"  ! traduction resume melange: {e}", file=sys.stderr)
    print(f"resumes corriges (langue): {done}")

POL_JUNK = ["calendrier s'ouvrira", "consulter les autres equipes", "recevez des notifications", "activer les notifications",
            "par defaut sur cette equipe", "notifications sur les buts", "commentaire", "respect mutuel", "civisme", "censur", "favoris", "newsletter", "cookie", "publicite", "abonne",
            "cliquez", "inscri", "lire aussi", "a lire aussi", "getty", "keystone", "imago", "©", "copyright", "tous droits",
            "telechargez", "notre application", "suivez-nous", "partager", "whatsapp", "podcast", "en savoir plus",
            "voir aussi", "plus d'infos", "article reserve", "contenu sponsorise", "red.)", "(red", "ecrire un", "click here",
            "sign up", "subscribe", "verify your age", "verifier votre age", "votre age", "honnete reponse", "reponse honnete", "gambling", "pronostiqueur", "pronostic", "pourboire", "groupe de pari", "parier", "experts en hockey", "18+", "24+", "jeux d'argent", "vous souhaitez", "s'adressant a jamie carragher"]

def polish_summary(d, tw):
    """Resume propre : phrases completes, en francais, dans le sujet, sans bla-bla de site (4 phrases max)."""
    txt = re.sub(r"\s+", " ", d.get("summary") or "").strip()
    if not txt:
        return ""
    parts = [x.strip() for x in re.split(r"(?<=[.!?»…])\s+(?=[A-ZÀ-Ý«\"“0-9])", txt) if x.strip()]
    out = []
    for i, x in enumerate(parts):
        x = re.sub(r"^[A-ZÀ-Ý][A-Za-zÀ-ÿ' .-]{1,30}\s+[–-]\s+(?=[A-ZÀ-Ý])", "", x) if i == 0 else x  # « GENEVE – » , « Stuttgart – »
        nx = norm(x)
        if len(x) < 35 or not x[:1].isupper() and not x[:1] in "«\"“0123456789":
            continue
        if any(j in nx for j in POL_JUNK) or foreign_sent(x):
            continue
        if x.count("»") > x.count("«") or x.count("”") > x.count("“"):
            continue  # fin de citation sans son debut
        if not re.search(r"[.!?»…\"”)]$", x):
            if i == len(parts) - 1:
                continue  # phrase coupee a la fin
            x += "."
        if x.endswith("…") or x.endswith("..."):
            continue
        if title_key(x)[:60] == title_key(d.get("title", ""))[:60]:
            continue
        out.append(x)
    # on commence par une phrase qui parle du club ou du sujet du titre
    keys = (tw | entities(d.get("title", ""), set())) - GENERIC
    for _ in range(2):
        if len(out) > 2 and keys and not any(k in tokens(out[0]) for k in keys) and any(k in tokens(" ".join(out[1:])) for k in keys):
            out.pop(0)
    res, n = [], 0
    for x in out:
        if n + len(x) > 620 and res:
            break
        res.append(x)
        n += len(x) + 1
        if len(res) >= 4:
            break
    return " ".join(res)

VAGUE = re.compile(r"\b(ce|cet|cette|un|une|l'|le|la|son|sa|leur|notre|this|a|dieser|diese|ein|eine|um|uma|este|esta)\s*"
                   r"(?:[\w'’-]+\s+){0,3}?(joueur|joueuse|defenseur|attaquant|buteur|milieu|gardien|lateral|ailier|international|"
                   r"talent|joyau|pepite|crack|star|vedette|cadre|titulaire|recrue|cible|espoir|prodige|entraineur|coach|"
                   r"player|defender|striker|forward|midfielder|winger|keeper|goalkeeper|wonderkid|starlet|youngster|target|"
                   r"spieler|verteidiger|sturmer|stuermer|mittelfeldspieler|torhuter|talent|juwel|jogador|avancado|medio|defesa|"
                   r"hockeyeur|skieur|skieuse)\b")
NAME_PAIR = re.compile(r"\b([A-ZÀ-Ý][a-zà-ÿ'’]+(?:-[A-ZÀ-Ý][a-zà-ÿ]+)?)\s+((?:(?:de|da|van|von|dos|del|di|le)\s+)?[A-ZÀ-Ý][a-zà-ÿ'’]+(?:-[A-ZÀ-Ý][a-zà-ÿ]+)?)\b")
NOT_PERSON = set(norm(w) for w in """sabener strasse straße allianz arena premier league ligue champions bundesliga national league
 real madrid manchester united city crystal palace aston villa west ham borussia dortmund werder bremen eintracht frankfurt union berlin
 hull city fc sporting lisbonne porto braga suisse suede finlande allemagne angleterre portugal coupe monde europa conference
 saint gall val isere sky sport bild kicker selon comme apres avant mais pourtant ainsi lors depuis pendant""".split())

def name_in_title(d, tw):
    """« Un joyau de 17 ans bouscule le Bayern » -> « Matous Srb : un joyau de 17 ans bouscule le Bayern »."""
    title = d.get("title") or ""
    if d.get("named") or not VAGUE.search(norm(title)):
        return title
    for m in NAME_PAIR.finditer(title):  # le titre nomme deja quelqu'un
        if norm(m.group(1)) not in NOT_PERSON | FR_COMMON | STOP and norm(m.group(2).split()[-1]) not in NOT_PERSON | tw | GENERIC \
                and m.start() > 0:
            return title
    txt = d.get("summary") or ""
    first_sent = re.split(r"(?<=[.!?])\s", txt, 1)[0]
    best, score = None, 0
    for m in NAME_PAIR.finditer(txt):
        first, last = m.group(1), m.group(2)
        nf, nl = norm(first), norm(last.split()[-1])
        if nf in NOT_PERSON or nl in NOT_PERSON or nl in tw or nf in tw or nl in GENERIC or nf in STOP or nf in FR_COMMON or len(nl) < 3:
            continue
        if nf in ("le", "la", "les", "un", "une", "des", "du", "de", "l", "en", "au", "aux"):
            continue
        if re.search(r"(entraineur|coach|directeur|president|selon|d'apres)\s*$", norm(txt[max(0, m.start() - 30):m.start()])):
            continue  # l'entraineur ou la personne qui parle, pas le sujet
        if re.match(r"\s*,?\s*(rapporte|revele|affirme|indique|explique|a declare|a revele|a indique|journaliste|selon|de sky|de bild|du kicker)", norm(txt[m.end():m.end() + 25])):
            continue  # le journaliste
        n = len(re.findall(r"\b" + re.escape(last.split()[-1]) + r"\b", txt))
        if n < 2 and m.group(0) not in first_sent:
            continue
        if n > score:
            best, score = f"{first} {last}", n
    if not best or norm(best.split()[-1]) in norm(title):
        return title
    d["named"] = 1
    low = title[:1].lower() + title[1:] if re.match(r"^(Un|Une|Ce|Cet|Cette|Le|La|Les|L'|L’|Son|Sa|Deux|Trois)\b", title) else title
    return f"{best} : {low}"

# ---------- titres et resumes ecrits par Claude (si une cle API est configuree dans GitHub) ----------
AI_KEY = os.environ.get("ANTHROPIC_API_KEY", "").strip()
AI_MODEL = os.environ.get("AI_MODEL", "claude-haiku-5-5")
GEM_KEY = os.environ.get("GEMINI_API_KEY", "").strip()  # cle gratuite Google AI Studio
GEM_MODELS = [m for m in [os.environ.get("GEMINI_MODEL", "")] if m] + ["gemini-flash-latest", "gemini-2.5-flash",
                                                                      "gemini-flash-lite-latest", "gemini-2.5-flash-lite"]
AI_STATE = {"blocked": False}
QUOTA_OUT = set()
AI_PROMPT = """Tu es redacteur d'un fil d'actualite sportive en francais (Suisse romande), au style clair et sobre.
Club ou sujet suivi : {team}.
Voici un titre et des extraits d'un ou plusieurs articles (souvent en allemand, anglais ou portugais) :

DATE DU JOUR : {today}
MATCHS DE L'EQUIPE PREMIERE MASCULINE DE {team} (recents et a venir) : {games}

TITRE D'ORIGINE : {title}

EXTRAITS :
{texts}

Ecris en francais naturel, comme un journaliste francophone (jamais du mot a mot) :
- "titre" : 60 a 95 caracteres, reformule librement (pas la traduction mot a mot du titre d'origine), avec le fait precis (jamais un titre vague comme « actualite », « coulisses », « point sur », « les dernieres nouvelles »), informatif, qui dit qui et quoi (nomme le joueur ou l'entraineur concerne s'il est connu), sans putaclic, sans point final, sans nom de journal.
- "resume" : 2 a 4 phrases courtes et factuelles, uniquement avec ce que disent les extraits (n'invente rien), la plus importante en premier.
  S'il y a plusieurs journaux, ils parlent du meme sujet : rassemble toutes leurs infos utiles en un seul resume complet
  (chiffres, montants, durees de contrat, avis des journaux, ce qui est confirme et ce qui reste une rumeur), sans repetition.
- "garder" : false si l'info ne concerne pas l'equipe premiere MASCULINE actuelle de {team} (ancien joueur, joueur prete ailleurs, equipe feminine, joueuses, jeunes / equipe B / formation, autre sport) ou n'a aucun interet ; sinon true. Attention au foot et hockey feminin : beaucoup de clubs ont une equipe feminine qui joue aussi en Ligue des champions ou en championnat. Si l'article raconte un match de {team} contre un adversaire qui n'est PAS dans la liste des matchs de l'equipe masculine ci-dessous, c'est tres souvent l'equipe feminine ou les jeunes : garder false. Si l'article raconte un fait vieux de plus d'une
  semaine par rapport a la date du jour (vieille info republiee, ex. un entraineur limoge il y a un mois), garder false. Pour le ski alpin : seulement les skieurs pros
  (Coupe du monde, championnats du monde, JO, hommes et femmes) ; garder false pour le para-ski / handisport, la coupe
  d'Europe, les juniors et les courses amateurs. Les tifos et choregraphies des supporters de {team} sont interessants (garder true).
Garde les noms propres exactement comme dans les textes (ne traduis jamais un nom de joueur ou de club). Ecris les montants et dates en francais.
Reponds uniquement avec un objet JSON : {{"titre": "...", "resume": "...", "garder": true}}"""

class AIBusy(Exception):
    pass

def gemini_call(prompt):
    body = json.dumps({"contents": [{"parts": [{"text": prompt}]}],
                       "generationConfig": {"temperature": 0.3, "responseMimeType": "application/json"}}).encode()
    for model in list(GEM_MODELS):
        if model in QUOTA_OUT:
            continue
        try:
            raw = get(f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent", timeout=25,
                      data=body, headers={"x-goog-api-key": GEM_KEY, "content-type": "application/json"})
        except urllib.error.HTTPError as e:
            if e.code in (404, 400) and len(GEM_MODELS) > 1:
                GEM_MODELS.remove(model)  # modele pas disponible : on essaie le suivant
                continue
            if e.code == 429:
                QUOTA_OUT.add(model)  # quota du jour atteint pour ce modele : on essaie le suivant
                if len(QUOTA_OUT) >= len(GEM_MODELS):
                    raise AIBusy("quota Gemini atteint pour tous les modeles")
                continue
            if e.code in (500, 502, 503, 504) and len(GEM_MODELS) > 1:
                GEM_MODELS.append(GEM_MODELS.pop(GEM_MODELS.index(model)))  # modele surcharge : le suivant d'abord
                continue
            raise
        except (TimeoutError, OSError) as e:
            if len(GEM_MODELS) > 1:
                GEM_MODELS.append(GEM_MODELS.pop(GEM_MODELS.index(model)))
                continue
            raise
        out = json.loads(raw)
        txt = "".join(p.get("text", "") for c in out.get("candidates", [])[:1] for p in c.get("content", {}).get("parts", []))
        m = re.search(r"\{.*\}", txt, re.S)
        return json.loads(m.group(0)) if m else None
    return None

def ai_call(prompt):
    if not AI_KEY or AI_STATE.get("claude_off"):
        if not GEM_KEY:
            raise AIBusy("credit Claude epuise et pas de cle Gemini")
        AI_STATE["engine"] = "Gemini"
        return gemini_call(prompt)
    req = {"model": AI_MODEL, "max_tokens": 700,
           "system": "Tu reponds uniquement avec l'objet JSON demande, court, sans aucun texte avant ou apres, sans reflexion ecrite.",
           "messages": [{"role": "user", "content": prompt}]}
    if not AI_STATE.get("no_think_param"):
        req["thinking"] = {"type": "disabled"}  # pas de reflexion payante : on veut juste le JSON
    body = json.dumps(req).encode()
    try:
        raw = get("https://api.anthropic.com/v1/messages", timeout=40, data=body,
                  headers={"x-api-key": AI_KEY, "anthropic-version": "2023-06-01", "content-type": "application/json"})
    except urllib.error.HTTPError as e:
        try:
            msg = e.read().decode("utf-8", "replace")[:300]
        except Exception:
            msg = ""
        if e.code == 400 and "thinking" in msg and not AI_STATE.get("no_think_param"):
            AI_STATE["no_think_param"] = True  # parametre refuse par ce modele : on refait sans
            return ai_call(prompt)
        if e.code in (400, 401, 402, 403) and (e.code != 400 or re.search(r"credit|balance|billing", msg, re.I)):
            # plus de credit (ou cle refusee) : on continue avec Gemini gratuit jusqu'a la recharge
            AI_STATE["claude_off"] = f"HTTP {e.code}: {msg[:120]}"
            print(f"  ! Claude indisponible ({AI_STATE['claude_off']}) : on passe a Gemini", file=sys.stderr)
            return ai_call(prompt)
        raise
    AI_STATE["engine"] = "Claude"
    out = json.loads(raw)
    if not AI_STATE.get("logged"):
        AI_STATE["logged"] = True
        print(f"  IA: blocs {[b.get('type') for b in out.get('content', [])]}, fin {out.get('stop_reason')}, usage {out.get('usage')}")
    u = out.get("usage") or {}
    AI_STATE["in"] = AI_STATE.get("in", 0) + int(u.get("input_tokens") or 0)
    AI_STATE["out"] = AI_STATE.get("out", 0) + int(u.get("output_tokens") or 0)
    txt = "".join(b.get("text", "") for b in out.get("content", []) if b.get("type") == "text")
    txt = re.sub(r"```(?:json)?", "", txt)
    m = re.search(r"\{.*\}", txt, re.S)
    try:
        return json.loads(m.group(0)) if m else None
    except Exception:
        pass
    # reponse coupee ou texte autour : on reessaie avec le dernier bloc JSON complet
    for mm in reversed(list(re.finditer(r"\{[^{}]*\}", txt))):
        try:
            return json.loads(mm.group(0))
        except Exception:
            continue
    AI_STATE["bad"] = AI_STATE.get("bad", 0) + 1
    if AI_STATE["bad"] <= 2:
        print(f"  ! IA: reponse illisible (fin: {out.get('stop_reason')}): {txt[:160]!r}", file=sys.stderr)
    return None

GENERIC_T = re.compile(r"(actualit[ée]s?|coulisses|nouvelles|news|infos?|derni[eè]res? (nouvelles|infos)|point sur|tour d'horizon|"
                       r"ce qu'il faut savoir|le point|revue de presse|r[ée]sum[ée] de l'actualit[ée]|quotidien(ne)?)\b", re.I)
def vague_title(t):
    """« Actualite quotidienne et coulisses du VfB Stuttgart » : un titre qui ne dit rien de precis."""
    t = t or ""
    if re.fullmatch(r"\s*(ski alpin|hockey( sur glace)?|football|foot)\s*[-–:|]\s*[\w' -]{0,40}", t, re.I) and len(t.split()) <= 6:
        return True  # « Ski alpin - Coupe du monde » : rubrique, pas un titre
    return bool(GENERIC_T.search(t)) and not re.search(r"\d|[A-ZÀ-Ý][a-zà-ÿ]+\s+[A-ZÀ-Ý][a-zà-ÿ]+", re.sub(r"^\S+\s*", "", t).replace("VfB Stuttgart", "").replace("FC Bayern", "").replace("Lausanne HC", "").replace("Crystal Palace", "").replace("ZSC Lions", ""))

AI_CACHE = {}  # reponses de l'IA deja payees (data/ai_cache.json), gardees 10 jours

def ai_paid_turn():
    """L'IA payante ne tourne qu'un passage sur deux (heures paires, heure suisse) pour diviser le cout."""
    if os.environ.get("GITHUB_EVENT_NAME") == "workflow_dispatch":
        return True
    try:
        from zoneinfo import ZoneInfo
        return datetime.now(ZoneInfo("Europe/Zurich")).hour % 2 == 0
    except Exception:
        return True

AI_PAID = True

def load_ai_cache():
    global AI_CACHE
    AI_CACHE = load("ai_cache.json", {})
    lim = (datetime.now(timezone.utc) - timedelta(days=10)).strftime("%Y-%m-%d")
    AI_CACHE = {k: v for k, v in AI_CACHE.items() if isinstance(v, dict) and v.get("at", "") >= lim}

MEN_GAMES = None
def men_games(tid):
    """Liste courte des adversaires de l'equipe premiere masculine (pour reperer le foot / hockey feminin)."""
    global MEN_GAMES
    if MEN_GAMES is None:
        try:
            with open(os.path.join(DATA, "matches.json"), encoding="utf-8") as fh:
                MEN_GAMES = json.load(fh)
        except Exception:
            MEN_GAMES = {}
    m = MEN_GAMES.get(tid) or {}
    out = []
    for g in (m.get("results") or [])[:8] + (m.get("fixtures") or [])[:4]:
        if g.get("opp"):
            out.append(f"{str(g.get('date',''))[:10]} {g['opp']}" + (f" {g['score']}" if g.get("score") else ""))
    return " ; ".join(out) or "(inconnus)"

MATCH_WORDS = ["match nul", "nul ", "victoire", "defaite", "bat ", "battu", "s'impose", "qualifi", "elimine", "remporte",
               "s'incline", "contre ", "face a ", "gegen ", " vs ", "against ", "frente ao", "empate", "vence", "venceu", "perde", "sieg", "niederlage", "remis", "draw", "beat", "win over", "lose"]
def drop_other_team_matches(news, teams):
    """Securite sans IA : une news qui raconte un match (score) du club alors que l'equipe premiere masculine n'a joue
    aucun match avec ce score ces 5 derniers jours = equipe feminine, jeunes ou autre sport -> on retire."""
    try:
        with open(os.path.join(DATA, "matches.json"), encoding="utf-8") as fh:
            M = json.load(fh)
    except Exception:
        return news
    sport = {t["id"]: t.get("sport") for t in teams}
    out = []
    for d in news:
        tid = d.get("team")
        if sport.get(tid) not in ("foot", "hockey") or tid == "nl":
            out.append(d)
            continue
        txt = norm(" ".join(str(d.get(k) or "") for k in ("title", "orig")))  # le titre seulement (le resume cite d'autres matchs)
        scores = set(re.findall(r"(?<![\d/.])(\d{1,2})\s?[-:]\s?(\d{1,2})(?![\d/.])", re.sub(r"\b(19|20)\d\d[-/]\d\d\b", " ", txt)))
        if not scores or not any(w in txt for w in MATCH_WORDS):
            out.append(d)
            continue
        try:
            dd = datetime.fromisoformat(str(d.get("date", "")).replace("Z", "+00:00"))
        except Exception:
            out.append(d)
            continue
        m = M.get(tid) or {}
        games = list(m.get("results") or [])
        if m.get("last"):
            games.append(m["last"])
        ok = False
        for g in games:
            try:
                gd = datetime.fromisoformat(str(g.get("date", ""))[:10] + "T12:00:00+00:00")
            except Exception:
                continue
            if abs((dd - gd).days) > 5:
                continue
            sc = str(g.get("score") or "").split(" ")[0].split("-")
            if len(sc) == 2 and ((sc[0], sc[1]) in scores or (sc[1], sc[0]) in scores):
                ok = True
                break
        # un score qui ne correspond a aucun match recent de l'equipe masculine : on ne garde que si aucun match du
        # club n'est connu (donnees manquantes)
        if ok or not games:
            out.append(d)
        else:
            print(f"  - autre equipe (score inconnu) : {d.get('title','')[:80]}")
    return out

def ai_rewrite(news, cache, teams, limit=30):
    """Chaque news (nouvelle ou modifiee) : titre et resume rediges par Claude a partir des articles d'origine."""
    if not AI_KEY and not GEM_KEY:
        return news
    if not AI_KEY:
        limit = min(limit, 25)  # Gemini gratuit : ~25 news par passage, une toutes les 4 s
    names = {t["id"]: t["name"] for t in teams}
    done = errs = 0
    triage = []
    cutoff = (datetime.now(timezone.utc) - timedelta(hours=48)).strftime("%Y-%m-%dT%H:%M")
    for d in sorted(news, key=lambda x: x.get("date", ""), reverse=True):  # les plus recentes d'abord
        if d.get("date", "") < cutoff:
            break  # les news de plus de 2 jours ne sont plus reecrites (economie)
        if done >= limit or errs >= 6 or AI_STATE["blocked"] or time_left() < -5 * 60:  # l'IA a 5 min en plus du budget
            break
        parts = []
        for m in [d] + d.get("more", [])[:4]:
            src = cache.get(m.get("id") or m.get("url")) or []
            src = [x for x in src if x != OLD_MARK]
            if src:
                parts.append(f"[{m.get('source', 'journal')}] " + " ".join(src)[:1400])
            elif m.get("desc"):
                parts.append(f"[{m.get('source', 'journal')}] " + m["desc"][:600])
        if not parts and d.get("summary"):
            parts.append(d["summary"])
        if not parts:  # pas de texte lisible (journal payant) : l'IA juge au moins le titre (garder ou non, meilleur titre)
            parts.append(f"[{d.get('source', 'journal')}] (seulement le titre) {d.get('orig') or d['title']}")
        if not d.get("orig"):
            d["orig"] = d["title"]  # le titre du journal, avant reecriture (sert aussi de cle stable)
        # cle stable : le titre d'origine + les articles regroupes (pas le resume, que l'IA vient elle-meme de reecrire)
        # une seule fois par article ; si d'autres journaux sont regroupes avec, la cle change -> resume complete
        nm = len(d.get("more", []))
        bucket = 1 if nm == 0 else (2 if nm <= 2 else 4)  # resume refait au plus 3 fois (1, 2-3, 4+ journaux)
        key = hashlib.sha1((d.get("orig") or d.get("title") or "").encode()).hexdigest()[:12]
        if d.get("ai") == key and d.get("aiv") == 2 and int(d.get("aib", 1)) >= bucket and not vague_title(d["title"]):
            continue  # deja ecrit par l'IA (version actuelle) : on ne repaie pas
        c = AI_CACHE.get(key)
        if not c:  # la meme histoire a peut-etre ete reecrite avec un autre article en tete : on la retrouve
            for m in d.get("more", []):
                for tt in (m.get("orig"), m.get("title")):
                    if tt:
                        c = AI_CACHE.get(hashlib.sha1(tt.encode()).hexdigest()[:12])
                        if c:
                            break
                if c:
                    break
        important = d.get("cat") in ("transfert", "blessure", "match") or nm >= 1 or vague_title(d["title"])  # vrai fait, 2 journaux+, ou titre vague
        if c and int(c.get("b", 1)) < bucket and not c.get("drop"):
            c = None  # de nouveaux journaux se sont ajoutes : un resume plus complet vaut la peine
        if c and c.get("light") and important:
            c = None  # la petite news est devenue importante : resume complet
        if not c and not important:
            triage.append((d, key))  # mode economique : petite news -> simple tri en lot (garder ou non), pas de resume
            continue
        if c and c.get("light"):
            d["ai"], d["aiv"], d["aib"] = key, 2, 1
            continue
        if c:  # deja paye lors d'un passage precedent (la news a ete reconstruite) : on reprend la reponse gratuitement
            d["ai"], d["aiv"], d["aib"] = key, 2, max(bucket, int(c.get("b", 1)))
            if c.get("drop"):
                d["drop"] = 1
                continue
            if c.get("t"):
                d["title"] = c["t"]
            if c.get("s"):
                d["summary"] = c["s"]
                d.pop("noread", None)
                if c.get("m"):
                    d["mix"] = c["m"]
            continue
        try:
            r = ai_call(AI_PROMPT.format(team=names.get(d["team"], d["team"]), games=men_games(d["team"]), today=datetime.now(timezone.utc).strftime("%d.%m.%Y"), title=d.get("orig") or d["title"],
                                         texts="\n\n".join(parts)[:(2600 if len(parts) == 1 else 4000)]))
        except AIBusy as e:
            AI_STATE["blocked"] = True
            print(f"  ! IA: {e}", file=sys.stderr)
            break
        except Exception as e:
            errs += 1
            print(f"  ! IA: {e}", file=sys.stderr)
            continue
        if not r or not isinstance(r, dict):
            errs += 1
            continue  # reponse vide : on reessaiera au prochain passage
        done += 1
        d["ai"] = key
        d["aiv"] = 2
        AI_CACHE[key] = {"at": datetime.now(timezone.utc).strftime("%Y-%m-%d"), "b": bucket}
        for m in d.get("more", []):  # meme reponse pour tous les articles de l'histoire (si l'un d'eux passe en tete)
            for tt in (m.get("orig"), m.get("title")):
                if tt:
                    AI_CACHE[hashlib.sha1(tt.encode()).hexdigest()[:12]] = AI_CACHE[key]
        d["aib"] = bucket
        if r.get("garder") is False:
            d["drop"] = 1
            AI_CACHE[key]["drop"] = 1
            continue
        t, sm = str(r.get("titre") or "").strip(), str(r.get("resume") or "").strip()
        if vague_title(t):  # titre trop vague : on redemande une fois, avec un fait precis
            try:
                r2 = ai_call(AI_PROMPT.format(team=names.get(d["team"], d["team"]), games=men_games(d["team"]), today=datetime.now(timezone.utc).strftime("%d.%m.%Y"), title=d.get("orig") or d["title"],
                                              texts="\n\n".join(parts)[:(2600 if len(parts) == 1 else 4000)]) +
                             f"\nATTENTION : le titre « {t} » est trop vague. Donne un titre avec le fait precis le plus important "
                             "(qui, quoi : un nom de joueur, un score, un transfert, une blessure...).")
                if isinstance(r2, dict) and r2.get("titre") and not vague_title(r2["titre"]):
                    t = str(r2["titre"]).strip()
                    sm = str(r2.get("resume") or sm).strip()
                else:
                    d["drop"] = 1  # rien de precis a dire (blog, page d'actualites) : on retire la news
                    AI_CACHE[key]["drop"] = 1
                    continue
            except Exception:
                t = ""
            time.sleep(0.3 if AI_KEY else 4)
        if 25 <= len(t) <= 140:
            d.setdefault("orig", d["title"])
            d["title"] = t.rstrip(".")
            AI_CACHE[key]["t"] = d["title"]
        if len(sm) >= 60:
            d["summary"] = sm
            d.pop("noread", None)
            AI_CACHE[key]["s"] = sm
            if len(parts) > 1:
                d["mix"] = AI_CACHE[key]["m"] = len(parts)
        time.sleep(0.3 if AI_KEY else 4)
    light = triage_small(triage, names) if triage and not AI_STATE["blocked"] else 0
    print(f"IA ({'Claude' if AI_KEY else 'Gemini ' + (GEM_MODELS[0] if GEM_MODELS else '?')}): {done} news reecrites,"
          f" {light} petites news triees (jetons lus {AI_STATE.get('in', 0)}, ecrits {AI_STATE.get('out', 0)})")
    return [d for d in news if not d.get("drop")]

TRIAGE_PROMPT = """Date du jour : {today}. Voici de petites news de sport, numerotees, avec le club suivi entre crochets.
On ne garde que ce qui concerne l'equipe premiere MASCULINE actuelle du club (ou, pour le ski, les skieurs pros de Coupe
du monde, hommes et femmes). A retirer : equipe feminine ou jeunes, ancien joueur, autre sport, fait divers de la ville
(circulation, police, metro...), pages sans info (« dernieres actualites », « informations sur le jeu », statistiques),
vieilles infos republiees, para-ski, coupe d'Europe, juniors.
A GARDER : avant-matchs, comptes rendus, billets et ambiance des matchs, rumeurs et negociations de transfert, declarations
sur le club, tifos et supporters. En cas de doute, garder.

{items}

Reponds uniquement avec un objet JSON : {{"retirer": [numeros des news a retirer]}} ({{"retirer": []}} si tout est bon)."""

def triage_small(items, names):
    """Mode economique : les petites news (pas de transfert, blessure, match, une seule source) sont triees en un
    seul appel pour 40 (titres seulement), au lieu d'un resume chacune."""
    n = 0
    for k in range(0, len(items), 40):
        chunk = items[k:k + 40]
        lines = "\n".join(f"{i + 1}. [{names.get(d['team'], d['team'])}] {d.get('orig') or d['title']}"
                          for i, (d, _) in enumerate(chunk))
        try:
            r = ai_call(TRIAGE_PROMPT.format(today=datetime.now(timezone.utc).strftime("%d.%m.%Y"), items=lines))
        except AIBusy:
            AI_STATE["blocked"] = True
            break
        except Exception as e:
            print(f"  ! tri des petites news: {e}", file=sys.stderr)
            continue
        out = set()
        for x in (r or {}).get("retirer", []) if isinstance(r, dict) else []:
            try:
                out.add(int(x) - 1)
            except Exception:
                pass
        today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
        for i, (d, key) in enumerate(chunk):
            AI_CACHE[key] = {"at": today, "b": 1, "light": 1}
            d["ai"], d["aiv"], d["aib"] = key, 2, 1
            if i in out:
                AI_CACHE[key]["drop"] = 1
                d["drop"] = 1
                print(f"  - retire (tri IA): {d['title'][:80]}")
        n += len(chunk)
    return n

DEDUPE_PROMPT = """Voici des news recentes sur {team}, numerotees :

{items}

Trouve les news qui racontent LA MEME information (meme fait, meme match, meme transfert, meme blessure), meme si elles
sont ecrites differemment ou dans d'autres langues. Un meme evenement raconte sous des angles differents (un article
ajoute une reaction, un detail ou une consequence du MEME fait) = meme groupe : on veut une seule news par evenement.
Deux news sur le meme joueur mais sur des faits vraiment differents (ex. une blessure puis un transfert) ne sont PAS
la meme information. Reponds uniquement avec un objet JSON : {{"groupes": [[numeros des news identiques], ...]}}
(seulement les groupes d'au moins 2 news ; {{"groupes": []}} s'il n'y a aucun doublon)."""

def merge_into(head, b):
    c = {k: b[k] for k in ("id", "title", "source", "site", "url", "link", "date", "desc") if b.get(k)}
    head.setdefault("more", []).append(c)
    head["more"].extend(b.get("more", []))
    if not head.get("img") and b.get("img"):
        head["img"] = b["img"]
    b["drop"] = 1

def apply_saved_merges(news):
    """Les doublons deja trouves par l'IA restent regroupes a chaque passage (sans repayer)."""
    seen = load("dedupe.json", {})
    pairs = seen.get("pairs", {})
    lim = (datetime.now(timezone.utc) - timedelta(days=10)).strftime("%Y-%m-%d")
    pairs = {k: v for k, v in pairs.items() if isinstance(v, list) and v[1] >= lim}
    by_id = {d["id"]: d for d in news}
    n = 0
    for child, (head_id, _) in pairs.items():
        seen_ids = {child}
        while head_id in pairs and head_id not in seen_ids:  # chaine a -> b -> c (sans tourner en rond)
            seen_ids.add(head_id)
            head_id = pairs[head_id][0]
        if head_id == child:
            continue
        b, h = by_id.get(child), by_id.get(head_id)
        if b and h and b is not h and not b.get("drop") and not h.get("drop"):
            merge_into(h, b)
            n += 1
    seen["pairs"] = pairs
    save("dedupe.json", seen)
    if n:
        print(f"doublons deja connus regroupes: {n}")
    return [d for d in news if not d.get("drop")]

def ai_dedupe(news, teams):
    """Dernier filet contre les doublons : l'IA lit les titres de chaque club et regroupe ceux qui disent la meme chose."""
    seen = load("dedupe.json", {})
    now = datetime.now(timezone.utc)
    merged = 0
    for t in teams:
        if AI_STATE["blocked"] or time_left() < -4 * 60:
            break
        mine = []
        for d in news:
            try:
                dt = datetime.fromisoformat(d["date"].replace("Z", "+00:00"))
            except Exception:
                continue
            if d["team"] == t["id"] and not d.get("drop") and now - dt < timedelta(hours=72):
                mine.append(d)
        mine = mine[:25]
        if len(mine) < 2:
            continue
        key = hashlib.sha1("|".join(sorted(d["id"] for d in mine)).encode()).hexdigest()[:10]
        if seen.get(t["id"]) == key:  # rien de nouveau pour ce club depuis la derniere verification
            continue
        seen[t["id"] + ":at"] = now.isoformat()
        items = "\n".join(f"{k + 1}. {d['title']}" + (f" — {(d.get('summary') or '')[:70]}" if d.get("summary") else "")
                          for k, d in enumerate(mine))
        try:
            r = ai_call(DEDUPE_PROMPT.format(team=t["name"], items=items))
        except AIBusy:
            AI_STATE["blocked"] = True
            break
        except Exception as e:
            print(f"  ! doublons {t['id']}: {e}", file=sys.stderr)
            continue
        seen[t["id"]] = key
        for g in (r or {}).get("groupes", []) if isinstance(r, dict) else []:
            try:
                idx = sorted({int(x) - 1 for x in g if 0 < int(x) <= len(mine)})
            except Exception:
                continue
            grp = [mine[i] for i in idx if not mine[i].get("drop")]
            if len(grp) < 2:
                continue
            head = max(grp, key=lambda d: (bool(d.get("summary")), len(d.get("more", [])), bool(d.get("img"))))
            for b in grp:
                if b is head:
                    continue
                merge_into(head, b)
                seen.setdefault("pairs", {})[b["id"]] = [head["id"], now.strftime("%Y-%m-%d")]
                merged += 1
        time.sleep(0.3 if AI_KEY else 4)
    save("dedupe.json", seen)
    print(f"doublons regroupes par l'IA: {merged}")
    return [d for d in news if not d.get("drop")]

DIGEST_PROMPT = """Tu ecris pour un fan de {team} qui n'a que 10 secondes. Voici les news des dernieres 24 heures sur {team} :

{items}

Ecris en francais naturel un resume du jour de 2 ou 3 phrases courtes (maximum 300 caracteres au total), avec les faits
les plus importants d'abord (resultat, blessure, transfert officiel, grosse rumeur). Pas d'introduction, pas de formule
comme « Aujourd'hui » ou « En resume ». N'invente rien. Garde les noms propres exactement.
Reponds uniquement avec un objet JSON : {{"resume": "..."}}"""

def daily_digest(news, teams):
    """« Le resume du jour » de chaque club, redige par l'IA (une fois toutes les 3 h au plus, si les news ont change)."""
    dg = load("digest.json", {})
    now = datetime.now(timezone.utc)
    done = 0
    for t in teams:
        if AI_STATE["blocked"] or time_left() < -4 * 60:
            break
        mine = []
        for d in news:
            try:
                dt = datetime.fromisoformat(d["date"].replace("Z", "+00:00"))
            except Exception:
                continue
            if d["team"] == t["id"] and now - dt < timedelta(hours=24):
                mine.append(d)
        mine = mine[:10]
        if len(mine) < 2:
            dg.pop(t["id"], None)  # trop peu de news aujourd'hui : pas de resume
            continue
        key = hashlib.sha1("|".join(sorted(d["id"] for d in mine)).encode()).hexdigest()[:10]
        old = dg.get(t["id"]) or {}
        try:
            age = now - datetime.fromisoformat(old.get("at", "2000-01-01T00:00:00+00:00").replace("Z", "+00:00"))
        except Exception:
            age = timedelta(days=1)
        alive = {d["id"] for d in news}
        removed = any(x not in alive for x in old.get("ids", []))  # une news du resume a ete retiree : on le refait
        if old.get("key") == key or (old.get("text") and age < timedelta(hours=6) and not removed and old.get("ids")):
            continue
        items = "\n".join(f"- {d['title']}" + (f" : {(d.get('summary') or '')[:260]}" if d.get("summary") else "") for d in mine)
        try:
            r = ai_call(DIGEST_PROMPT.format(team=t["name"], items=items))
        except AIBusy as e:
            AI_STATE["blocked"] = True
            print(f"  ! resume du jour: {e}", file=sys.stderr)
            break
        except Exception as e:
            print(f"  ! resume du jour {t['id']}: {e}", file=sys.stderr)
            continue
        txt = str((r or {}).get("resume") or "").strip() if isinstance(r, dict) else ""
        if len(txt) > 40:
            dg[t["id"]] = {"text": txt[:420], "at": now.strftime("%Y-%m-%dT%H:%M:%SZ"), "key": key, "n": len(mine),
                           "ids": [d["id"] for d in mine]}
            done += 1
        time.sleep(0.3 if AI_KEY else 4)
    save("digest.json", dg)
    print(f"resumes du jour: {done}")

def fix_cut_title(cur, path):
    """'Inquietude a Benfica ... de Len…' + adresse '.../inquietude-a-benfica-...-de-lenglet' -> titre complet."""
    base = re.sub(r"\s*(…|\.\.\.)\s*$", "", cur).strip()
    words = base.split()
    if len(words) < 3:
        return None
    slug = urllib.parse.unquote(path.rstrip("/").split("/")[-1])
    slug = re.sub(r"\.(html?|php|aspx?)$", "", slug)
    sw = [w for w in re.split(r"[-_]+", norm(slug)) if w and not re.fullmatch(r"\d{4,}|[0-9a-f]{8,}", w)]
    nw = [re.sub(r"[^a-z0-9]", "", norm(w)) for w in words]
    k = len(nw) - 1  # le dernier mot est coupe
    sw2 = [re.sub(r"[^a-z0-9]", "", w) for w in sw]
    for i in range(0, max(1, len(sw2) - k)):
        if [w for w in sw2[i:i + k]] == [w for w in nw[:k] if w] and len(sw2) > i + k and sw2[i + k].startswith(nw[k]) and sw2[i + k] != nw[k]:
            rest = sw[i + k:]
            last = rest[0]
            tail = " ".join([words[-1] + last[len(nw[k]):]] + rest[1:])
            return " ".join(words[:-1] + [tail])
    return None

def summarize(news, cache, max_groups=60, sport_of=None, teams_by_id=None):
    """Pour chaque news : lit l'article (et ceux des autres journaux sur le meme sujet) et ecrit un resume de 5-6 phrases."""
    sport_of = sport_of or {}
    tb = teams_by_id or {}
    for d in news:  # controle rapide sans rien telecharger : adresse "modalidades", score de basket, rugby...
        t = tb.get(d["team"], {})
        path = urllib.parse.urlparse(d.get("link") or "").path.lower()
        both = norm((d.get("orig") or "") + " " + d["title"])
        if sport_of.get(d["team"]) == "foot":
            if any(w in path for w in OTHER_PATHS) or re.search(r"\ba 100\b|centaine", both) or has_kw(both, OTHER_SPORTS):
                d["drop"] = 1
        if any(w in path for w in t.get("path_exclude", []) + VIDEO_PATHS) or has_kw(both, bex(t)):
            d["drop"] = 1
        # titre qui ne parle pas du club (ex. tirage de la FA Cup) : on prend la phrase du resume qui parle du club
        strong = [norm(k) for k in t.get("kw", [])]
        weak = [norm(k) for k in t.get("weak", [])]
        own = [norm(o) for o in t.get("own", [])]
        from_club = d.get("feed_all") or any(o in norm(d.get("source", "") + " " + d.get("site", "")) for o in own)
        title_ok = has_kw(norm(d.get("title0") or d["title"]), strong + weak)
        if d.get("title0") and (title_ok or from_club):
            d["title"] = d.pop("title0")  # le titre d'origine parlait deja du club : on le remet
        if d.get("summary") and t and not title_ok and not from_club and t.get("sport") != "ski" and not d.get("title0"):
            for x in sentences(d["summary"]):
                if has_kw(norm(x), strong):
                    x = x.strip().rstrip(".")
                    if len(x) > 120:
                        cut = x.rfind(",", 50, 120)
                        x = x[:cut] if cut > 0 else x[:x.rfind(" ", 60, 118)] + "…"
                    d.setdefault("title0", d["title"])
                    d["title"] = x
                    break
        # titre coupe ("... de Len…") : on le complete avec l'adresse de l'article
        cur = d.get("orig") or d["title"]
        if re.search(r"(…|\.\.\.)\s*$", cur) and path:
            fixed = fix_cut_title(cur, path)
            if fixed:
                if d.get("orig"):
                    d["orig"] = fixed
                    fr = to_french(fixed, tries=1)
                    if fr:
                        d["title"] = clean_title(fr)
                else:
                    d["title"] = fixed
        # nettoie les resumes deja faits (phrases "connectez-vous", "fonctionnalite"...)
        if d.get("summary"):
            ss = sentences(d["summary"]) or [d["summary"]]
            keep = [x for x in ss if not any(j in norm(x) for j in FR_JUNK) and not looks_like_data(x)]
            if len(keep) < len(ss):
                d["summary"] = " ".join(keep)
                if len(d["summary"]) < 80:
                    d.pop("summary", None)
                    d.pop("sumsrc", None)
    # relit (25 par passage) les news deja en memoire, pour la date de l'article et le titre complet
    rechk = 0
    for d in news:
        if not d.get("dchk") and not d.get("drop") and d["id"] in cache and rechk < 25:
            if d.get("link") and "news.google.com" not in d["link"]:
                del cache[d["id"]]
                rechk += 1
            else:
                d["dchk"] = 1
    done = fetched = 0
    for d in news:
        if time_left() < 4 * 60 or done >= max_groups:
            break
        if d.get("drop"):
            continue
        srcs = [d] + [m for m in d.get("more", []) if m.get("url")][:4]
        # 1) lire les articles pas encore lus
        for m in srcs:
            key = m.get("id") or m.get("url")
            if key in cache or time_left() < 4 * 60:
                continue
            link = m.get("link")
            if not link or "news.google.com" in link:
                if (GN["blocked"] or GN["n"] >= GN_MAX) and not gn_cached(m["url"]):
                    continue
                try:
                    link = gnews_real_url(m["url"])
                except Exception as e:
                    print(f"  ! lien {key}: {e}", file=sys.stderr)
                    link = m["url"]
                if "news.google.com" in link:
                    continue
                m["link"] = link
                if m is d and not d.get("site"):
                    d["site"] = urllib.parse.urlparse(link).netloc.replace("www.", "")
            try:
                cache[key] = article_sentences(link)
            except Exception as e:
                cache[key] = []  # site ferme aux robots : on n'insiste pas
                print(f"  ! lecture {key}: {e}", file=sys.stderr)
            if not cache.get(key) and m.get("desc"):
                cache[key] = sentences(m["desc"]) or [m["desc"]]  # article ferme : on prend le chapeau du flux
            if (PAGE.get(link) or {}).get("img") and not d.get("img"):
                d["img"] = PAGE[link]["img"]  # photo de l'article (celle d'un autre journal si besoin)
            if m is d:
                d["dchk"] = 1
                full = (PAGE.get(link) or {}).get("title") or ""
                cur = d.get("orig") or d["title"]
                if re.search(r"(…|\.\.\.)\s*$", cur) and full and not re.search(r"(…|\.\.\.)\s*$", full):
                    full = clean_title(full)
                    if title_key(cur.rstrip(" .…"))[:15] == title_key(full)[:15]:  # c'est bien le meme titre, en entier
                        fr = to_french(full, tries=1)
                        if fr:
                            if fr != full:
                                d["orig"] = full
                            d["title"] = clean_title(fr)
            fetched += 1
            time.sleep(0.5)
        # 1b) club de foot : si l'article parle d'un autre sport (hockey, basket, volley...), on retire la news
        if cache.get(d["id"]) == [OLD_MARK]:
            d["drop"] = 1
            print(f"  - retire (vieil article): {d['title'][:70]}", file=sys.stderr)
            continue
        t = tb.get(d["team"], {})
        if cache.get(d["id"]):
            lead = norm(" ".join(cache[d["id"]])[:900])
            if has_kw(lead, bex(t)):
                d["drop"] = 1
                print(f"  - retire (autre equipe du club): {d['title'][:70]}", file=sys.stderr)
                continue
        # site officiel du club, titre sans le nom du club : on garde seulement si l'article a pu etre lu
        own = [norm(x) for x in t.get("own", [])]
        if own and d["id"] in cache and not cache[d["id"]] and any(o in norm(d.get("source", "") + " " + d.get("site", "")) for o in own) \
                and not team_match(norm((d.get("orig") or "") + " " + d["title"]), t):
            d["drop"] = 1
            continue
        if sport_of.get(d["team"]) == "foot" and (cache.get(d["id"]) or d.get("link")):
            lead = norm(" ".join(cache.get(d["id"]) or [])[:600])
            path = urllib.parse.urlparse(d.get("link") or "").path.lower()
            big = [int(a) for a, b in re.findall(r"\b(\d{2,3})\s*[-:]\s*(\d{2,3})\b", lead) if int(a) >= 40 and int(b) >= 40]
            if has_kw(lead, OTHER_SPORTS) or any(w in path for w in OTHER_PATHS) or big or re.search(r"\ba 100\b|centaine", norm(d.get("orig") or d["title"]) + " " + lead):
                d["drop"] = 1
                print(f"  - retire (autre sport): {d['title'][:70]}", file=sys.stderr)
                continue
        # 2) ecrire le resume avec tout ce qui a ete lu
        have = [m for m in srcs if cache.get(m.get("id") or m.get("url")) and cache.get(m.get("id") or m.get("url")) != [OLD_MARK]]
        ids = sorted(m.get("id") or m.get("url") for m in have)
        if not have and not d.get("summary") and srcs and all((m.get("id") or m.get("url")) in cache for m in srcs):
            d["noread"] = 1  # on garde, meme sans texte (un compte rendu de match aussi : l'IA le regroupe avec le resume ESPN)
            continue
        if not have or (d.get("sumsrc") == ids and d.get("sv") == 4):
            continue
        if TR["blocked"]:
            continue
        picked = pick_sentences([cache[m.get("id") or m.get("url")] for m in have], d.get("orig") or d["title"])
        if len(" ".join(picked)) < 120:
            d["sumsrc"], d["sv"] = ids, 4  # trop peu de texte : on garde ce qu'on avait
            continue
        fr = lines_to_french(picked)
        if not fr:
            continue  # traduction en pause : on reessaiera
        d["summary"] = " ".join(fr)
        d["mix"] = len(have)
        d["sumsrc"], d["sv"] = ids, 4
        for k in ("summary1", "sum_raw", "fr_ok"):
            d.pop(k, None)
        done += 1
    for d in news:
        for m in d.get("more", []):
            for k in ("summary", "tried"):
                m.pop(k, None)
    print(f"resumes: {fetched} articles lus, {done} resumes ecrits, {sum(1 for d in news if d.get('sv') == 4 and d.get('summary'))} au total")
    return news

def enrich(news, limit=70):
    # 1) corrige les resumes restes dans une autre langue
    fixed = 0
    for d in news:
        if fixed >= 25 or time_left() < 7 * 60:
            break
        raw = d.get("sum_raw") or (d.get("summary") if d.get("summary") and not d.get("fr_ok") and not looks_french(d["summary"]) else None)
        if raw and TR["blocked"]:
            break
        if raw:
            fixed += 1
            fr = to_french(raw)
            if fr == raw:
                d["fr_ok"] = 1  # deja en francais (ex. compositions d'equipes)
            if fr:
                d["summary"] = fr
                d.pop("sum_raw", None)
                d.pop("summary1", None)
            else:
                d.pop("summary", None)
                d["sum_raw"] = raw
        for m in d.get("more", []):
            if m.get("summary") and not looks_french(m["summary"]):
                fr = to_french(m["summary"], tries=1)
                if fr:
                    m["summary"] = fr
                else:
                    m.pop("summary", None)
    done = 0
    for d in news:
        if time_left() < 5 * 60:
            break
        if d.get("enr", 0) >= 2 or done >= limit:
            continue
        if not d.get("link") and (GN["blocked"] or GN["n"] >= GN_MAX) and not gn_cached(d["url"]):
            continue  # limite Google atteinte : on garde l'essai pour le prochain passage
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
                fr = to_french(s)
                if fr:
                    d["summary"] = fr
                    d["enr"] = 2
                else:
                    d["sum_raw"] = s  # traduction ratee : on reessaiera, rien d'etranger a l'ecran
        except Exception as e:
            print(f"  ! resume {d['id']}: {e}", file=sys.stderr)
        time.sleep(0.8)
    extra = 0
    for d in news:
        if time_left() < 3 * 60:
            break
        if any(m.get("url") for m in d.get("more", [])) and extra < 40:
            extra += mix_group(d, 40 - extra)
    print(f"resumes: {done} essais, {extra} autres sources, {sum(1 for d in news if d.get('mix'))} resumes melanges")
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
        "Portuguese Taca de Portugal": "Coupe du Portugal", "Swiss Challenge League": "Challenge League", "Swiss Cup": "Coupe de Suisse", "Champions Hockey League": "Champions Hockey League"}

# chaine TV en Suisse selon la competition (saison 2026/27)
TV_CH = {"Bundesliga": "beIN SPORTS", "Coupe d'Allemagne": "beIN SPORTS", "Premier League": "Canal+",
         "Ligue des champions": "Canal+", "Ligue Europa": "Canal+", "Ligue Conférence": "Canal+",
         "Liga Portugal": "Sport TV / BTV", "Coupe du Portugal": "Sport TV",
         "National League": "MySports", "Challenge League": "blue Sport", "Coupe de Suisse": "blue Sport / SRF"}

def last_of(e, tid):
    home = side(e, tid)
    hs, as_ = e.get("intHomeScore"), e.get("intAwayScore")
    if hs in (None, "") or as_ in (None, ""):
        return None
    a, b = (int(hs), int(as_)) if home else (int(as_), int(hs))
    return {"date": e.get("dateEvent"), "opp": e.get("strAwayTeam") if home else e.get("strHomeTeam"),
            "home": home, "score": f"{a}-{b}", "result": "V" if a > b else "D" if a < b else "N", "comp": comp(e)}

def comp(e):
    l = e.get("strLeague") or ""
    return COMP.get(l, l)

def side(e, tid):
    return str(e.get("idHomeTeam")) == str(tid)

# ---------- ski : programme officiel FIS (discipline, lieu et heure exacte de chaque course) ----------
FIS_DISC = {"downhill": "Descente", "super g": "Super-G", "giant slalom": "Géant", "slalom": "Slalom",
            "alpine combined": "Combiné", "team combined": "Combiné par équipe", "parallel": "Parallèle"}
FIS_PLACE = {"val gardena-groeden": "Val Gardena", "val gardena-groeden suedtirol": "Val Gardena", "st. moritz": "Saint-Moritz",
             "kitzbuehel": "Kitzbühel", "are": "Åre", "val d'isere": "Val d'Isère", "dachstein west / gosau": "Gosau",
             "copper mountain, co": "Copper Mountain", "jasna": "Jasná", "soelden": "Sölden", "garmisch-partenkirchen": "Garmisch",
             "cortina d'ampezzo": "Cortina", "madonna di campiglio": "Madonna di Campiglio", "kronplatz": "Kronplatz"}
MON = {m: i for i, m in enumerate(["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"], 1)}

FIS_PODIUM = {}

def fis_races():
    now = datetime.now(timezone.utc)
    season = now.year + 1 if now.month >= 7 else now.year
    cache = load("ski_fis.json", {})
    cal = get(f"https://www.fis-ski.com/DB/alpine-skiing/calendar-results.html?sectorcode=AL&seasoncode={season}"
              f"&categorycode=WC&seasonmonth=X-{season}", timeout=30).decode("utf-8", "replace")
    todo, cal_place = [], {}
    for eid, rest in re.findall(r'<div class="table-row[^"]*"[^>]*\bid="(\d+)"(.*?)(?=<div class="table-row|$)', cal, re.S):
        dates = re.findall(r"(\d{1,2})(?:-\d{1,2})? (\w{3}) (\d{4})", rest[:3000])
        if not dates:
            continue
        d, mo, y = dates[0]
        try:
            end = datetime(int(y), MON[mo.lower()], int(d), tzinfo=timezone.utc)
        except Exception:
            continue
        m2 = re.search(r"(\d{1,2})-(\d{1,2}) (\w{3}) (\d{4})", rest[:3000])
        if m2:
            end = datetime(int(m2.group(4)), MON[m2.group(3).lower()], int(m2.group(2)), tzinfo=timezone.utc)
        if now - timedelta(days=9) <= end <= now + timedelta(days=24):
            todo.append(eid)
            pm = re.search(r'class="bold clip[^"]*">\s*([^<]+?)\s*<', rest)
            if pm:
                cal_place[eid] = htmlmod.unescape(pm.group(1))
    fetched = 0
    for eid in todo:
        c = cache.get(eid) or {}
        last_day = max([r["date"] for r in c.get("races", [])] or [""])
        if last_day and last_day < (now - timedelta(days=1)).strftime("%Y-%m-%dT%H:%M:%SZ"):
            continue  # etape terminee : plus besoin de la relire
        if c.get("at", 0) > time.time() - 8 * 3600 or fetched >= 14:
            continue
        try:
            h = get(f"https://www.fis-ski.com/DB/general/event-details.html?sectorcode=AL&eventid={eid}&seasoncode={season}",
                    timeout=30).decode("utf-8", "replace")
            fetched += 1
            races = []
            ev_place = cal_place.get(eid) or (re.findall(r'justify-left gray">\s*([^<]+?\([A-Z]{3}\))\s*</div>', h) or [""])[0]
            for row in h.split('class="table-row reset-padding ')[1:]:
                iso = re.search(r'data-iso-date="([^"]+)"', row)
                disc = re.search(r'<div class="clip">\s*([^<]+?)\s*</div>', row)
                g = re.search(r"gender__item_([mwl])", row)  # l = dames
                place = re.search(r'justify-left gray">\s*([^<]+?\([A-Z]{3}\))\s*</div>', row)  # "Lieu (PAYS)", pas le TCM
                if not (iso and disc and g) or "training" in disc.group(1).lower() or ">TRA<" in row:
                    continue
                if re.search(r">\s*Cancelled\s*<", row):
                    continue
                dt = datetime.fromisoformat(iso.group(1)).astimezone(timezone.utc)
                pl = re.sub(r"\s*\([A-Z]{3}\)\s*$", "", (place.group(1) if place else ev_place).strip())
                pl = re.sub(r"\s+S(ü|ue)dtirol$", "", pl)
                pl = FIS_PLACE.get(pl.lower(), pl)
                nm = FIS_DISC.get(disc.group(1).lower(), disc.group(1))
                rid = re.search(r"raceid=(\d+)", row)
                races.append({"date": dt.strftime("%Y-%m-%dT%H:%M:%SZ"), "label": f"{nm} · {pl}" if pl else nm,
                              "who": "Hommes" if g.group(1) == "m" else "Femmes", "tv": "RTS 2", "rid": rid.group(1) if rid else ""})
            cache[eid] = {"at": time.time(), "races": races}
            time.sleep(3)
        except Exception as e:
            print(f"  ! ski FIS {eid}: {e}", file=sys.stderr)
    # podium de la derniere course de chaque sexe
    pods = cache.get("_podium", {})
    allr = [r for k in todo for r in (cache.get(k) or {}).get("races", [])]
    lim = (now - timedelta(hours=3)).strftime("%Y-%m-%dT%H:%M:%SZ")
    for who in ("Hommes", "Femmes"):
        past = sorted([r for r in allr if r["who"] == who and r["date"] < lim and r.get("rid")], key=lambda r: r["date"])
        if not past or (pods.get(who) or {}).get("rid") == past[-1]["rid"]:
            continue
        r = past[-1]
        try:
            t = get(f"https://www.fis-ski.com/DB/general/results.html?sectorcode=AL&raceid={r['rid']}", timeout=30).decode("utf-8", "replace")
            pod = []
            for card in t.split('class="podium-item')[1:4]:
                rk = re.search(r'result-card__rank">(\d)', card)
                nm = re.search(r'result-card__name">\s*([^<]+?)\s*<', card)
                tm = re.search(r'result-card__result">([^<]*)<', card)
                nat = re.search(r"flag-([A-Z]{3})", card)
                if rk and nm:
                    parts = htmlmod.unescape(nm.group(1)).split()
                    lastn = [x for x in parts if x.isupper() and len(x) > 1]
                    name = " ".join([x for x in parts if x not in lastn] + [x.capitalize() for x in lastn])
                    pod.append({"rank": int(rk.group(1)), "name": name, "nat": nat.group(1) if nat else "", "time": (tm.group(1) if tm else "").strip()})
            if pod:
                pods[who] = {"rid": r["rid"], "date": r["date"], "label": r["label"], "podium": sorted(pod, key=lambda x: x["rank"])}
        except Exception as e:
            print(f"  ! ski podium {who}: {e}", file=sys.stderr)
    cache = {k: v for k, v in cache.items() if k in todo}
    cache["_podium"] = pods
    save("ski_fis.json", cache)
    FIS_PODIUM.clear()
    FIS_PODIUM.update(pods)
    out, seen = [], set()
    for r in (r for k in todo for r in (cache.get(k) or {}).get("races", [])):
        if (r["date"], r["who"]) not in seen:
            seen.add((r["date"], r["who"]))
            out.append(r)
    return out

def update_matches(teams, old, ids):
    out = dict(old)
    cal = load("ski_calendar.json", [])  # calendrier Coupe du monde (a mettre a jour chaque saison)
    if cal:
        today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
        up = sorted((r for r in cal if r["date"] >= today), key=lambda r: r["date"])
        try:
            fis = fis_races()
        except Exception as e:
            print(f"  ! ski FIS calendrier: {e}", file=sys.stderr)
            fis = []
        if fis:  # courses officielles (avec l'heure), puis le calendrier pour la suite
            have = {(r["date"][:10], r["who"]) for r in fis}  # la FIS a le dernier mot (courses deplacees, heures)
            up = sorted([r for r in fis if r["date"][:10] >= today] + [r for r in up if (r["date"][:10], r["who"]) not in have],
                        key=lambda r: r["date"])
        out["ski"] = {"races": [dict(r, tv="RTS 2") for w in ("Hommes", "Femmes") for r in [x for x in up if x["who"] == w][:8]],
                      "podium": dict(FIS_PODIUM)}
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
            cands = []
            last = (tsdb("eventslast.php", id=tid).get("results") or [])  # (version gratuite : matchs a domicile seulement)
            if last:
                cands.append(last_of(last[0], tid))
            # le "prochain match" d'avant est peut-etre joue : on va chercher son score (domicile ou exterieur)
            prev = (old.get(t["id"]) or {}).get("next") or {}
            if prev.get("id") and prev.get("date", "9") < datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M"):
                try:
                    ev = (tsdb("lookupevent.php", id=prev["id"]).get("events") or [None])[0]
                    if ev:
                        cands.append(last_of(ev, tid))
                except Exception as e2:
                    print(f"  ! score {t['id']}: {e2}", file=sys.stderr)
            if (old.get(t["id"]) or {}).get("last"):
                cands.append(old[t["id"]]["last"])
            cands = [c for c in cands if c and c.get("date")]
            if cands:
                m["last"] = max(cands, key=lambda c: c["date"])
            nxt = (tsdb("eventsnext.php", id=tid).get("events") or [])
            dur = timedelta(minutes=165 if t["sport"] == "hockey" else 115)  # un match fini n'est plus "prochain"
            nxt = [e for e in nxt if (ev_time(e) or datetime.max.replace(tzinfo=timezone.utc)) > datetime.now(timezone.utc) - dur]
            if nxt:
                e = nxt[0]
                home = side(e, tid)
                dt = ev_time(e)
                m["next"] = {"date": dt.strftime("%Y-%m-%dT%H:%M:%SZ") if dt else e.get("dateEvent"),
                             "opp": e.get("strAwayTeam") if home else e.get("strHomeTeam"), "home": home,
                             "comp": comp(e), "id": e.get("idEvent")}
                if TV_CH.get(m["next"]["comp"]):
                    m["next"]["tv"] = TV_CH[m["next"]["comp"]]
            if m and t["id"] not in ESPN_IDS and t["id"] not in NL_IDS:
                # club sans autre source (Yverdon) : on garde l'historique des resultats d'un passage a l'autre
                hist = list((old.get(t["id"]) or {}).get("results") or [])
                news_res = [m["last"]] if m.get("last") else []
                try:
                    lg = (last[0] if last else {}).get("idLeague") or ""
                    if lg:
                        for e in (tsdb("eventspastleague.php", id=lg).get("events") or []):
                            if tid in (e.get("idHomeTeam"), e.get("idAwayTeam")) and e.get("intHomeScore") not in (None, ""):
                                news_res.append(last_of(e, tid))
                        fx = []
                        for e in (tsdb("eventsnextleague.php", id=lg).get("events") or []):
                            if tid in (e.get("idHomeTeam"), e.get("idAwayTeam")):
                                home = side(e, tid)
                                dt = ev_time(e)
                                f = {"date": dt.strftime("%Y-%m-%dT%H:%M:%SZ") if dt else e.get("dateEvent"),
                                     "opp": e.get("strAwayTeam") if home else e.get("strHomeTeam"), "home": home, "comp": comp(e)}
                                if TV_CH.get(f["comp"]):
                                    f["tv"] = TV_CH[f["comp"]]
                                fx.append(f)
                        if m.get("next") and not any(f["date"][:10] == m["next"]["date"][:10] for f in fx):
                            fx.insert(0, {k: m["next"][k] for k in ("date", "opp", "home", "comp", "tv") if k in m["next"]})
                        m["fixtures"] = sorted(fx, key=lambda f: f["date"])[:8]
                except Exception as e3:
                    print(f"  ! historique {t['id']}: {e3}", file=sys.stderr)
                for r in news_res:
                    if r and r.get("date") and not any(h.get("date", "")[:10] == r["date"][:10] for h in hist):
                        hist.append(r)
                hist.sort(key=lambda r: r["date"], reverse=True)
                m["results"] = hist[:12]
                m["form"] = [r.get("result") for r in reversed(hist[:5]) if r.get("result")]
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

# ---------- matchs de foot : ESPN donne aussi les matchs a l'exterieur et toutes les coupes ----------
ESPN_IDS = {"bayern": 132, "stuttgart": 134, "spurs": 367, "palace": 384, "benfica": 1929}
# "all" oublie parfois les matchs joues : on lit aussi chaque competition
ESPN_LG = {"bayern": ["ger.1", "ger.dfb_pokal", "uefa.champions"], "stuttgart": ["ger.1", "ger.dfb_pokal", "uefa.champions", "uefa.europa"],
           "spurs": ["eng.1", "eng.fa", "eng.league_cup", "uefa.champions", "uefa.europa"],
           "palace": ["eng.1", "eng.fa", "eng.league_cup", "uefa.europa", "uefa.europa.conf"],
           "benfica": ["por.1", "por.taca", "uefa.champions", "uefa.europa"]}
CODE_COMP = {"ger.1": "Bundesliga", "ger.dfb_pokal": "Coupe d'Allemagne", "eng.1": "Premier League", "eng.fa": "FA Cup",
             "eng.league_cup": "Coupe de la Ligue", "por.1": "Liga Portugal", "por.taca": "Coupe du Portugal",
             "uefa.champions": "Ligue des champions", "uefa.europa": "Ligue Europa", "uefa.europa.conf": "Ligue Conférence"}
ESPN_COMP = {"German Cup": "Coupe d'Allemagne", "Carabao Cup": "Coupe de la Ligue", "English Carabao Cup": "Coupe de la Ligue",
             "Portuguese Primeira Liga": "Liga Portugal", "Liga Portugal": "Liga Portugal", "Taca de Portugal": "Coupe du Portugal",
             "Portuguese League Cup": "Coupe de la Ligue (Portugal)", "English FA Cup": "FA Cup", "FA Cup": "FA Cup",
             "Club Friendly": "Amical", "German Bundesliga": "Bundesliga", "English Premier League": "Premier League"}

# beIN SPORTS (France) : quelle chaine exacte pour un match de Bundesliga
BEIN_CH = ["66265DD1-D2AA-4A89-9412-2455186E90ED", "1E886E98-3104-4D8E-A97F-734B23108E8A", "6DB008B8-66DA-423E-805D-616211D4B174",
           "EF7E0369-CFD9-4607-9238-EC483E6D58A3", "A4425E44-B004-4137-ACB4-458BA4D710F8", "BBD26D71-897D-4799-87A1-A87120130D48",
           "9B4708C5-F5F0-452A-8157-4661C30FAE6A", "76D2430C-8BCB-41BD-A1DE-FBA0D58C5E8A", "FB208953-1C70-4D1E-B918-103AB02AB181",
           "6F425028-14F0-4E38-B776-71A9DB3F3493"]
BEIN_MEMO = {}

def bein_channel(dt, opp, me="bayern"):
    """Chaine beIN du direct qui commence juste avant le coup d'envoi (Bundesliga, coupe d'Allemagne)."""
    key = dt.strftime("%Y-%m-%dT%H:%M")
    if key in BEIN_MEMO:
        return BEIN_MEMO[key]
    ch = "beIN SPORTS"
    try:
        a, b = (dt - timedelta(minutes=40)), (dt + timedelta(minutes=10))
        url = ("https://www.beinsports.com/api/opta/tv-event?searchKey=&limit=3000&startBefore=" + b.strftime("%Y-%m-%dT%H:%M:%S.000Z")
               + "&endAfter=" + a.strftime("%Y-%m-%dT%H:%M:%S.000Z") + "".join("&channelIds=" + c for c in BEIN_CH))
        rows = (json.loads(get(url, timeout=20).decode("utf-8")) or {}).get("rows") or []
        cands = []
        for r in rows:
            d = r.get("data") or {}
            txt = norm(json.dumps(d, ensure_ascii=False))
            if "bundesliga" not in txt and "coupe d'allemagne" not in txt and "dfb" not in txt:
                continue
            if "bundesliga 2" in txt or not any(x.get("name") == "Direct" for x in d.get("airingAttributes") or []):
                continue
            try:
                start = datetime.fromisoformat(d["airingDateTimeUTC"])
            except Exception:
                continue
            if a <= start <= b:
                hit = me in txt or norm(opp).split(" ")[-1] in txt
                cands.append((not hit, (d.get("airingChannel") or {}).get("name", "")))
        cands.sort()
        if cands and (len(cands) == 1 or not cands[0][0]):
            ch = cands[0][1] or ch
    except Exception as e:
        print(f"  ! beIN: {e}", file=sys.stderr)
    BEIN_MEMO[key] = ch
    return ch

HOCKEY_RECAP = {"lhc": "lausanne", "zsc": "zsc"}

def hockey_recaps(news, teams):
    """Apres chaque match du LHC et du ZSC : une news « resume du match » (buts par periode, buteurs et passeurs,
    tirs, gardiens, penalites), donnees officielles de la National League. L'IA la redige ensuite en francais."""
    names = {t["id"]: t["name"] for t in teams}
    have = {d["id"] for d in news}
    now = datetime.now(timezone.utc)
    try:
        games = json.loads(get("https://www.nationalleague.ch/api/games?lang=fr-CH", timeout=25).decode("utf-8"))
    except Exception as e:
        print(f"  ! resume hockey: {e}", file=sys.stderr)
        return news
    if isinstance(games, dict):
        games = games.get("games") or []
    added = 0
    for tid, key in HOCKEY_RECAP.items():
        if tid not in names:
            continue
        for g in games:
            if str(g.get("status", "")).lower() != "finished":
                continue
            if key not in norm(g.get("homeTeamName", "") + " " + g.get("awayTeamName", "")):
                continue
            try:
                dt = datetime.fromisoformat(g["date"]).astimezone(timezone.utc)
            except Exception:
                continue
            if not (timedelta(0) < now - dt < timedelta(hours=40)):
                continue
            rid = f"{tid}-recap-{g.get('gameId')}"
            if rid in have:
                continue
            try:
                j = json.loads(get(f"https://www.nationalleague.ch/api/games/{g['gameId']}?lang=fr-CH", timeout=25).decode("utf-8"))
            except Exception as e:
                print(f"  ! resume hockey {tid}: {e}", file=sys.stderr)
                continue
            hn, an = g.get("homeTeamName", ""), g.get("awayTeamName", "")
            r = j.get("result") or {}
            hs, as_ = g.get("homeTeamResult"), g.get("awayTeamResult")
            per = " ; ".join(f"{r.get('homeTeam' + x + 'Result', 0)}-{r.get('awayTeam' + x + 'Result', 0)}" for x in ("First", "Second", "Third"))
            extra = " (apres prolongation)" if g.get("isOvertime") else ""
            extra = " (aux tirs au but)" if g.get("isShootout") else extra
            goals = []
            for blk in j.get("actions") or []:
                for a in blk.get("actions") or []:
                    if a.get("action") != "goal":
                        continue
                    try:
                        sec = int(a.get("time") or 0)
                    except Exception:
                        sec = 0
                    who = f"{a.get('playerFirstName', '')} {a.get('playerLastName', '')}".strip()
                    ast = [f"{a.get(k + 'FirstName', '')} {a.get(k + 'LastName', '')}".strip() for k in ("assist1", "assist2")]
                    ast = [x for x in ast if x]
                    team = hn if a.get("homeTeam") else an
                    sit = str(a.get("situation") or "")
                    tag = " en supériorité" if "PP" in sit else (" en infériorité" if "SH" in sit else "") + (" cage vide" if "EN" in sit else "")
                    goals.append(f"{sec // 60}:{sec % 60:02d} {who} ({team}, {a.get('homeTeamResult')}-{a.get('awayTeamResult')}{tag}"
                                 + (f", passes {', '.join(ast)}" if ast else "") + ")")
            th, ta = j.get("teamStatsHome") or {}, j.get("teamStatsAway") or {}
            gk = []
            for side, tn in (("playerStatsHome", hn), ("playerStatsAway", an)):
                for pl in j.get(side) or []:
                    if pl.get("position") == "goalkeeper" and (pl.get("mip") or 0) > 0:
                        gk.append(f"{pl.get('name')} ({tn}) {pl.get('svs')} arrets sur {pl.get('sa')} tirs")
            desc = (f"Match termine : {hn} {hs}-{as_} {an}{extra} (National League). Periodes : {per}. "
                    + (f"Buts : {' ; '.join(goals)}. " if goals else "")
                    + (f"Tirs cadres : {hn} {th.get('sog')}, {an} {ta.get('sog')}. " if th.get("sog") is not None else "")
                    + (f"Gardiens : {' ; '.join(gk)}. " if gk else "")
                    + (f"Minutes de penalite : {hn} {th.get('pim')}, {an} {ta.get('pim')}." if th.get("pim") is not None else ""))
            news.append({"id": rid, "team": tid, "title": f"{hn} {hs}-{as_} {an} : le resume du match",
                         "source": "National League", "site": "nationalleague.ch",
                         "url": f"https://www.nationalleague.ch/fr/game/{g.get('gameId')}",
                         "date": (dt + timedelta(hours=3)).strftime("%Y-%m-%dT%H:%M:%SZ"), "added": int(time.time() * 1000),
                         "cat": "match", "lang": "fr", "desc": desc, "recap": 1})
            have.add(rid)
            added += 1
    if added:
        print(f"resumes de hockey ajoutes: {added}")
    return news

def write_calendar(teams):
    """data/matchs.ics : tous les matchs (et courses de ski) des clubs suivis, a s'abonner dans le calendrier."""
    M = load("matches.json", {})
    names = {t["id"]: t["name"] for t in teams}
    esc_ = lambda x: str(x).replace("\\", "\\\\").replace(",", "\\,").replace(";", "\\;").replace("\n", " ")
    now = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    ev = []
    def add(uid, start, hours, title, descr):
        a = start.strftime("%Y%m%dT%H%M%SZ")
        b = (start + timedelta(hours=hours)).strftime("%Y%m%dT%H%M%SZ")
        ev.append(f"BEGIN:VEVENT\r\nUID:{uid}@newssport\r\nDTSTAMP:{now}\r\nDTSTART:{a}\r\nDTEND:{b}\r\n"
                  f"SUMMARY:{esc_(title)}\r\nDESCRIPTION:{esc_(descr)}\r\nEND:VEVENT")
    seen = set()  # un meme match suivi par deux clubs (LHC - ZSC) n'apparait qu'une fois
    for tid, m in M.items():
        if tid not in names:
            continue
        if tid == "ski":
            for r in (m.get("races") or [])[:20]:
                try:
                    st = datetime.fromisoformat(str(r["date"]).replace("Z", "+00:00"))
                except Exception:
                    continue
                add(f"ski-{r.get('rid') or r['date']}", st, 2, f"⛷️ {r.get('label', 'Ski alpin')} ({r.get('who', '')})",
                    "Coupe du monde de ski alpin" + (f" · TV : {r['tv']}" if r.get("tv") else ""))
            continue
        for g in ([m.get("next")] if m.get("next") else []) + (m.get("fixtures") or []):
            if not g or not g.get("opp") or "T" not in str(g.get("date", "")):
                continue
            try:
                st = datetime.fromisoformat(str(g["date"]).replace("Z", "+00:00"))
            except Exception:
                continue
            other = next((o for o in names if o != tid and o not in ("nl", "ski") and any(
                w in norm(g["opp"]) for w in norm(names[o]).replace("fc ", "").split() if len(w) >= 5)), None)
            k = (st.strftime("%Y%m%d%H"), frozenset((tid, other)) if other else (tid, norm(g["opp"])))
            if k in seen:
                continue
            seen.add(k)
            me = names[tid]
            title = f"{me} – {g['opp']}" if g.get("home") else f"{g['opp']} – {me}"
            sport = next((t.get("sport") for t in teams if t["id"] == tid), "")
            if sport == "hockey":
                continue  # le hockey est deja dans le calendrier de l'utilisateur
            icon = "🏒" if sport == "hockey" else "⚽"
            add(f"{tid}-{st.strftime('%Y%m%d%H%M')}-{norm(g['opp']).replace(' ', '')}", st, 2.5 if sport == "hockey" else 2,
                f"{icon} {title}", (g.get("comp") or "") + (f" · TV : {g['tv']}" if g.get("tv") else ""))
    cal = ("BEGIN:VCALENDAR\r\nVERSION:2.0\r\nPRODID:-//News Sport//FR\r\nCALSCALE:GREGORIAN\r\nMETHOD:PUBLISH\r\n"
           "X-WR-CALNAME:News Sport – mes matchs\r\nX-WR-TIMEZONE:Europe/Zurich\r\nREFRESH-INTERVAL;VALUE=DURATION:PT6H\r\n"
           "X-PUBLISHED-TTL:PT6H\r\n" + "\r\n".join(ev) + ("\r\n" if ev else "") + "END:VCALENDAR\r\n")
    with open(os.path.join(DATA, "matchs.ics"), "w", encoding="utf-8", newline="") as fh:
        fh.write(cal)
    print(f"calendrier: {len(ev)} matchs")

def match_recaps(news, teams):
    """Apres chaque match de foot d'un club suivi : une news « resume du match » avec les buteurs, les cartons rouges
    et les stats (donnees ESPN, gratuites). L'IA la redige ensuite en bon francais comme les autres news."""
    names = {t["id"]: t["name"] for t in teams}
    have = {d["id"] for d in news}
    now = datetime.now(timezone.utc)
    added = 0
    for tid, eid in ESPN_IDS.items():
        if tid not in names:
            continue
        try:
            j = json.loads(get(f"https://site.api.espn.com/apis/site/v2/sports/soccer/all/teams/{eid}/schedule", timeout=20).decode("utf-8"))
        except Exception as e:
            print(f"  ! resume match {tid}: {e}", file=sys.stderr)
            continue
        for ev in j.get("events") or []:
            try:
                dt = datetime.fromisoformat(ev["date"].replace("Z", "+00:00"))
            except Exception:
                continue
            comp = (ev.get("competitions") or [{}])[0]
            st = ((comp.get("status") or ev.get("status") or {}).get("type") or {})
            if not st.get("completed") or not (timedelta(0) < now - dt < timedelta(hours=40)):
                continue
            rid = f"{tid}-recap-{ev['id']}"
            if rid in have or any(h.endswith(f"-recap-{ev['id']}") for h in have):
                continue  # deja fait (aussi pour Bayern - Stuttgart : un seul resume)
            try:
                sm = json.loads(get(f"https://site.api.espn.com/apis/site/v2/sports/soccer/all/summary?event={ev['id']}", timeout=20).decode("utf-8"))
            except Exception as e:
                print(f"  ! resume match {tid}: {e}", file=sys.stderr)
                continue
            cs = ((sm.get("header") or {}).get("competitions") or [{}])[0].get("competitors") or comp.get("competitors") or []
            home = next((c for c in cs if c.get("homeAway") == "home"), None)
            away = next((c for c in cs if c.get("homeAway") == "away"), None)
            if not home or not away:
                continue
            hn, an = home["team"].get("displayName", ""), away["team"].get("displayName", "")
            hs, as_ = str(home.get("score", "")), str(away.get("score", ""))
            league = ((sm.get("header") or {}).get("league") or {}).get("name") or ""
            goals, reds = [], []
            for k in sm.get("keyEvents") or []:
                ty = ((k.get("type") or {}).get("text") or "").lower()
                who = ", ".join(((p.get("athlete") or {}).get("displayName") or "") for p in (k.get("participants") or [])[:1])
                tm = (k.get("team") or {}).get("displayName", "")
                mn = (k.get("clock") or {}).get("displayValue", "")
                if "goal" in ty and who:
                    goals.append(f"{who} {mn} ({tm})" + (" (penalty)" if "penalty" in ty else "") + (" (contre son camp)" if "own" in ty else ""))
                elif "red" in ty and who:
                    reds.append(f"{who} {mn} ({tm})")
            stats = []
            for tb in (sm.get("boxscore") or {}).get("teams") or []:
                tn = (tb.get("team") or {}).get("displayName", "")
                sv = {x.get("name"): x.get("displayValue") for x in tb.get("statistics") or []}
                bits = [f"possession {sv['possessionPct']} %" if sv.get("possessionPct") else "",
                        f"{sv['totalShots']} tirs" if sv.get("totalShots") else "",
                        f"{sv['shotsOnTarget']} cadres" if sv.get("shotsOnTarget") else ""]
                bits = [b for b in bits if b]
                if bits:
                    stats.append(f"{tn} : " + ", ".join(bits))
            desc = (f"Match termine : {hn} {hs}-{as_} {an}" + (f" ({league})" if league else "") + ". "
                    + (f"Buts : {' ; '.join(goals)}. " if goals else "Aucun but. ")
                    + (f"Expulsions : {' ; '.join(reds)}. " if reds else "")
                    + (f"Statistiques : {' | '.join(stats)}." if stats else ""))
            news.append({"id": rid, "team": tid, "title": f"{hn} {hs}-{as_} {an} : le resume du match",
                         "source": "ESPN", "site": "espn.com", "url": f"https://www.espn.com/soccer/match/_/gameId/{ev['id']}",
                         "date": (dt + timedelta(hours=2)).strftime("%Y-%m-%dT%H:%M:%SZ"), "added": int(time.time() * 1000),
                         "cat": "match", "lang": "fr", "desc": desc, "recap": 1})
            have.add(rid)
            added += 1
    if added:
        print(f"resumes de match ajoutes: {added}")
    return news

def espn_matches(out):
    now = datetime.now(timezone.utc)
    for tid_, eid in ESPN_IDS.items():
        try:
            evs = []
            for lg_code in ["all"] + ESPN_LG.get(tid_, []):
                for extra in ("", "?fixture=true"):
                    try:
                        j = json.loads(get(f"https://site.api.espn.com/apis/site/v2/sports/soccer/{lg_code}/teams/{eid}/schedule{extra}", timeout=20).decode("utf-8"))
                    except Exception:
                        continue
                    for e in j.get("events") or []:
                        e.setdefault("_code", lg_code)
                        evs.append(e)
            seen, games = set(), []
            for e in evs:
                if e.get("id") in seen:
                    continue
                seen.add(e.get("id"))
                c = (e.get("competitions") or [{}])[0]
                me = next((x for x in c.get("competitors", []) if str(x.get("team", {}).get("id")) == str(eid)), None)
                op = next((x for x in c.get("competitors", []) if x is not me), None)
                if not me or not op:
                    continue
                try:
                    dt = datetime.fromisoformat(e["date"].replace("Z", "+00:00"))
                except Exception:
                    continue
                lg = (e.get("league") or {}).get("name") or (e.get("league") or {}).get("abbreviation") or CODE_COMP.get(e.get("_code"), "")
                lg = COMP.get(lg, ESPN_COMP.get(lg, lg))
                sc = lambda x: (x.get("score") or {}).get("displayValue") if isinstance(x.get("score"), dict) else x.get("score")
                games.append({"dt": dt, "home": me.get("homeAway") == "home", "opp": op.get("team", {}).get("displayName", ""),
                              "comp": lg, "done": ((c.get("status") or {}).get("type") or {}).get("completed"),
                              "a": sc(me), "b": sc(op)})
            games.sort(key=lambda g: g["dt"])
            if not games:
                continue
            m = dict(out.get(tid_) or {})
            past = [g for g in games if g["done"] and g["a"] not in (None, "") and g["comp"] != "Amical"]
            if past:
                g = past[-1]
                a, b = int(float(g["a"])), int(float(g["b"]))
                new = {"date": g["dt"].strftime("%Y-%m-%d"), "opp": g["opp"], "home": g["home"], "score": f"{a}-{b}",
                       "result": "V" if a > b else "D" if a < b else "N", "comp": g["comp"]}
                if not m.get("last") or new["date"] >= m["last"].get("date", ""):
                    m["last"] = new
            form = []  # forme : les 5 derniers resultats (le plus recent a droite)
            for g in past[-5:]:
                try:
                    a2, b2 = int(float(g["a"])), int(float(g["b"]))
                    form.append("V" if a2 > b2 else "D" if a2 < b2 else "N")
                except Exception:
                    pass
            if form:
                m["form"] = form
            res5 = []
            for g in past[-12:]:
                try:
                    a2, b2 = int(float(g["a"])), int(float(g["b"]))
                except Exception:
                    continue
                res5.append({"date": g["dt"].strftime("%Y-%m-%dT%H:%M:%SZ"), "opp": g["opp"], "home": g["home"], "comp": g["comp"],
                             "score": f"{a2}-{b2}", "result": "V" if a2 > b2 else "D" if a2 < b2 else "N"})
            m["results"] = res5[::-1]
            fut = [g for g in games if not g["done"] and g["dt"] > now - timedelta(minutes=115) and g["comp"] != "Amical"]
            m["fixtures"] = [{"date": g["dt"].strftime("%Y-%m-%dT%H:%M:%SZ"), "opp": g["opp"], "home": g["home"], "comp": g["comp"],
                              "tv": TV_CH.get(g["comp"], "")} for g in fut[:8]]
            if m.get("fixtures") and m.get("next") and m["fixtures"][0]["date"] == m["next"].get("date") and m["next"].get("tv"):
                m["fixtures"][0]["tv"] = m["next"]["tv"]
            if fut:
                g = fut[0]
                old_n = m.get("next") or {}
                n = {"date": g["dt"].strftime("%Y-%m-%dT%H:%M:%SZ"), "opp": g["opp"], "home": g["home"], "comp": g["comp"]}
                if TV_CH.get(n["comp"]) == "beIN SPORTS" and g["dt"] < now + timedelta(days=12):
                    n["tv"] = bein_channel(g["dt"], g["opp"], tid_)
                elif TV_CH.get(n["comp"]):
                    n["tv"] = TV_CH[n["comp"]]
                elif old_n.get("tv") and old_n.get("date", "")[:10] == n["date"][:10]:
                    n["tv"] = old_n["tv"]
                if old_n.get("date", "")[:10] == n["date"][:10] and old_n.get("id"):
                    n["id"] = old_n["id"]
                m["next"] = n
            out[tid_] = m
        except Exception as e:
            print(f"  ! matchs ESPN {tid_}: {e}", file=sys.stderr)
    return out

NL_IDS = {"lhc": "lausanne", "zsc": "zsc"}

def nl_matches(out):
    try:
        games = json.loads(get("https://www.nationalleague.ch/api/games?lang=fr-CH", timeout=25).decode("utf-8"))
    except Exception as e:
        print(f"  ! matchs National League: {e}", file=sys.stderr)
        return out
    if isinstance(games, dict):
        games = games.get("games") or []
    now = datetime.now(timezone.utc)
    for tid_, key in NL_IDS.items():
        mine = []
        for g in games:
            h, a = g.get("homeTeamName", ""), g.get("awayTeamName", "")
            home = key in norm(h)
            if not home and key not in norm(a):
                continue
            try:
                dt = datetime.fromisoformat(g["date"]).astimezone(timezone.utc)
            except Exception:
                continue
            mine.append({"dt": dt, "home": home, "opp": a if home else h, "st": g.get("status", ""),
                         "me": g.get("homeTeamResult") if home else g.get("awayTeamResult"),
                         "op": g.get("awayTeamResult") if home else g.get("homeTeamResult"),
                         "ot": bool(g.get("isOvertime")), "so": bool(g.get("isShootout")), "my": g.get("hasMySports")})
        if not mine:
            continue
        mine.sort(key=lambda x: x["dt"])
        m = dict(out.get(tid_) or {})
        past = [x for x in mine if x["st"] == "finished"]
        fut = [x for x in mine if x["st"] != "finished" and x["dt"] > now - timedelta(hours=3)]
        res = []
        for x in past[-5:]:
            a2, b2 = int(x["me"] or 0), int(x["op"] or 0)
            res.append({"date": x["dt"].strftime("%Y-%m-%dT%H:%M:%SZ"), "opp": x["opp"], "home": x["home"], "comp": "National League",
                        "score": f"{a2}-{b2}" + (" (t.a.b.)" if x["so"] else " (a.p.)" if x["ot"] else ""),
                        "result": "V" if a2 > b2 else "D"})
        if res:
            L = res[-1]
            m["last"] = {"date": L["date"][:10], "opp": L["opp"], "home": L["home"], "score": L["score"].split(" ")[0],
                         "result": L["result"], "comp": "National League"}
            m["form"] = [r["result"] for r in res]
            m["results"] = res[::-1]
        if fut:
            n = fut[0]
            m["next"] = {"date": n["dt"].strftime("%Y-%m-%dT%H:%M:%SZ"), "opp": n["opp"], "home": n["home"],
                         "comp": "National League", "tv": "MySports"}
            m["fixtures"] = [{"date": x["dt"].strftime("%Y-%m-%dT%H:%M:%SZ"), "opp": x["opp"], "home": x["home"],
                              "comp": "National League", "tv": "MySports"} for x in fut[:5]]
        out[tid_] = m
    return out

# ---------- classements (foot : ESPN ; hockey : site officiel de la National League) ----------
TABLES = [
    ("bundesliga", "Bundesliga", "foot", "ger.1", {"bayern": "bayern", "stuttgart": "stuttgart"}),
    ("premier", "Premier League", "foot", "eng.1", {"spurs": "tottenham", "palace": "crystal palace"}),
    ("liga_pt", "Liga Portugal", "foot", "por.1", {"benfica": "benfica"}),
    ("ucl", "Ligue des champions", "foot", "uefa.champions", None),
    ("uel", "Ligue Europa", "foot", "uefa.europa", None),
    ("uecl", "Ligue Conférence", "foot", "uefa.europa.conf", None),
]
EURO_CLUBS = {"bayern": "bayern", "stuttgart": "stuttgart", "spurs": "tottenham", "palace": "crystal palace", "benfica": "benfica"}

def wiki_table(page, clubs):
    """Classement d'une page Wikipedia (modele 'Sports table', style football)."""
    url = ("https://en.wikipedia.org/w/api.php?format=json&action=parse&prop=wikitext&redirects=1&page="
           + urllib.parse.quote(page))
    w = json.loads(get(url, timeout=20).decode("utf-8"))["parse"]["wikitext"]["*"]
    i = w.find("{{#invoke:Sports table")
    w = w[i:w.find("\n}}", i)] if i >= 0 else ""
    order = re.search(r"team_order\s*=\s*([^\n|]+)", w)
    codes = [c.strip() for c in order.group(1).split(",") if c.strip()] if order else []
    val = lambda k, c: int((re.search(r"\|\s*" + k + "_" + re.escape(c) + r"\s*=\s*(-?\d+)", w) or [0, 0])[1])
    rows = []
    for c in codes:
        nm = re.search(r"\|\s*name_" + re.escape(c) + r"\s*=\s*\[\[(?:[^\]|]*\|)?([^\]]+)\]\]", w)
        nm = nm.group(1).strip() if nm else c
        wn, dr, ls, gf, ga = (val(k, c) for k in ("win", "draw", "loss", "gf", "ga"))
        rows.append({"team": nm, "short": c, "gp": wn + dr + ls, "w": wn, "d": dr, "l": ls, "gd": gf - ga, "pts": 3 * wn + dr,
                     "logo": "", "club": next((cid for cid, k in clubs.items() if k in norm(nm)), "")})
    rows.sort(key=lambda r: (-r["pts"], -r["gd"]))
    for k, r in enumerate(rows, 1):
        r["rank"] = k
    return rows

def fis_standings(g):
    """Classement Coupe du monde FIS : general (ALL) et par discipline (DH, SG, GS, SL), 15 premiers."""
    now = datetime.now(timezone.utc)
    season = now.year + 1 if now.month >= 7 else now.year
    url = ("https://www.fis-ski.com/DB/alpine-skiing/cup-standings.html?sectorcode=AL&seasoncode=%d&cupcode=WC"
           "&disciplinecode=ALL&gendercode=%s&nationcode=" % (season, g))
    h = get(url, timeout=30).decode("utf-8", "replace")
    after = re.search(r'note_text">\s*([^<]+)<', h)
    disc = {}
    for blk in re.split(r'class="table-row\s+reset-padding"', h)[1:]:  # lignes en <a> ou en <div> (ex. la 1re)
        nm = re.search(r'align-xs-top">\s*(?:<a[^>]*>)?\s*([^<]+?)\s*<', blk)
        nat = re.search(r'country__name-short">(\w+)<', blk)
        if not nm:
            continue
        parts = htmlmod.unescape(nm.group(1)).split()
        last = [x for x in parts if x.isupper() and len(x) > 1]
        first = [x for x in parts if x not in last]
        name = " ".join(first + [x.capitalize() if "-" not in x else "-".join(y.capitalize() for y in x.split("-")) for x in last])
        for code, rk, pts in re.findall(r'hidden-sm-up justify-left">(\w+)</div>.*?justify-right(?: bold)?">([^<]*)</div>.*?justify-right(?: bold)?">([^<]*)</div>', blk, re.S):
            if rk.strip().isdigit() and pts.strip().isdigit():
                disc.setdefault(code, []).append({"rank": int(rk), "name": name, "nat": nat.group(1) if nat else "", "pts": int(pts)})
    for k in disc:
        disc[k] = sorted(disc[k], key=lambda r: r["rank"])[:15]
    a = after.group(1).strip() if after else ""
    m = re.search(r"(\d{2})-(\d{2})-(\d{4})\s*\((\d+)/(\d+)\)", a)
    info = f"Après {m.group(4)} courses sur {m.group(5)} (dernière le {m.group(1)}.{m.group(2)}.)" if m else ""
    return {"disc": disc, "info": info}

def update_tables(old):
    out = dict(old or {})
    now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    for key, name, sport, code, clubs in TABLES:
        clubs = clubs or EURO_CLUBS
        try:
            j = json.loads(get(f"https://site.api.espn.com/apis/v2/sports/soccer/{code}/standings", timeout=20).decode("utf-8"))
            ent = j["children"][0]["standings"]["entries"]
            rows = []
            for e in ent:
                st = {x.get("name"): x.get("value") for x in e.get("stats", [])}
                tn = e["team"].get("displayName") or e["team"].get("name", "")
                logo = ((e["team"].get("logos") or [{}])[0].get("href") or "")
                rows.append({"rank": int(st.get("rank") or 0), "team": tn, "short": e["team"].get("abbreviation", ""),
                             "gp": int(st.get("gamesPlayed") or 0), "w": int(st.get("wins") or 0), "d": int(st.get("ties") or 0),
                             "l": int(st.get("losses") or 0), "gd": int(st.get("pointDifferential") or 0), "pts": int(st.get("points") or 0),
                             "logo": logo if logo.startswith("https://") else "",
                             "club": next((cid for cid, k in clubs.items() if k in norm(tn)), "")})
            rows.sort(key=lambda r: r["rank"] or 99)
            if len(rows) >= 10 and (key not in ("ucl", "uel", "uecl") or any(r["club"] for r in rows)):
                out[key] = {"name": name, "sport": sport, "updated": now, "rows": rows}
            elif key in ("ucl", "uel", "uecl"):
                out.pop(key, None)  # aucun de mes clubs dans cette coupe d'Europe
        except Exception as e:
            print(f"  ! classement {name}: {e}", file=sys.stderr)
    # Challenge League (Yverdon) : tableau Wikipedia, mis a jour apres chaque journee
    try:
        t = wiki_table("2026–27 Swiss Challenge League", {"yverdon": "yverdon"})
        if len(t) >= 8:
            out["challenge"] = {"name": "Challenge League", "sport": "foot", "updated": now, "rows": t}
    except Exception as e:
        print(f"  ! classement Challenge League: {e}", file=sys.stderr)
    # ski : classements Coupe du monde (general et par discipline), hommes et femmes
    for g, nm in (("M", "Coupe du monde · Hommes"), ("W", "Coupe du monde · Femmes")):
        try:
            d = fis_standings(g)
            if d and d.get("disc", {}).get("ALL"):
                out["ski_" + g] = dict(d, name=nm, sport="ski", updated=now)
        except Exception as e:
            print(f"  ! classement ski {g}: {e}", file=sys.stderr)
    try:
        j = json.loads(get("https://www.nationalleague.ch/api/teams?lang=fr-CH", timeout=20).decode("utf-8"))
        rows = []
        for t in j:
            tn = t.get("name", "")
            n = norm(tn)
            tid = str(t.get("teamId") or "")
            rows.append({"rank": int(t.get("rank") or 0), "team": tn, "short": t.get("shortName", ""), "gp": int(t.get("gp") or 0),
                         "logo": f"https://www.nationalleague.ch/api/teams/{tid}/logo" if tid.isdigit() else "",
                         "pts": int(t.get("po") or 0), "gd": int(t.get("g") or 0) - int(t.get("ga") or 0),
                         "form": [x for x in (t.get("streak") or [])[:5] if isinstance(x, str)],
                         "club": "lhc" if "lausanne" in n else "zsc" if "zsc" in n else ""})
        rows.sort(key=lambda r: r["rank"] or 99)
        if len(rows) >= 10:
            out["nl"] = {"name": "National League", "sport": "hockey", "updated": now, "rows": rows}
    except Exception as e:
        print(f"  ! classement National League: {e}", file=sys.stderr)
    return out

# ---------- avis laisses sur le site (boutons sous chaque article -> "issues" GitHub) ----------
def gh_api(path, data=None, method=None):
    tok, repo = os.environ.get("GH_TOKEN"), os.environ.get("GH_REPO")
    if not tok or not repo:
        return None
    req = urllib.request.Request("https://api.github.com/repos/" + repo + path, method=method,
                                 data=json.dumps(data).encode() if data is not None else None,
                                 headers={"Authorization": "Bearer " + tok, "Accept": "application/vnd.github+json",
                                          "User-Agent": "mon-fil-sport", "Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=20) as r:
        return json.loads(r.read().decode() or "null")

def feedback():
    """[Retirer] -> l'article (et ses doublons) disparait pour de bon ; [Claude] -> note gardee pour Claude."""
    log = load("feedback.json", [])
    remove = set()
    try:
        issues = gh_api("/issues?state=open&per_page=100") or []
    except Exception as e:
        print(f"  ! avis: {e}", file=sys.stderr)
        return remove
    for it in issues:
        if it.get("pull_request"):
            continue
        title, body = it.get("title", ""), it.get("body") or ""
        f = dict(re.findall(r"^(id|club|source|titre|lien): ?(.*)$", body, flags=re.M))
        msg = (re.search(r"^Message : (.*?)(?:\n\nid:|\Z)", body, flags=re.S | re.M) or [None, ""])[1].strip()
        entry = {"n": it.get("number"), "date": it.get("created_at"), "id": f.get("id", ""), "club": f.get("club", ""),
                 "source": f.get("source", ""), "titre": f.get("titre", ""), "lien": f.get("lien", ""), "message": msg}
        if title.startswith("[Retirer]") and f.get("id"):
            remove.add(f["id"])
            entry["type"] = "retire"
            try:
                gh_api(f"/issues/{it['number']}/comments", {"body": "C'est fait : l'article est retiré du site. ✔"})
                gh_api(f"/issues/{it['number']}", {"state": "closed"}, "PATCH")
            except Exception as e:
                print(f"  ! avis fermeture: {e}", file=sys.stderr)
        elif title.startswith("[Claude]"):
            entry["type"] = "message"  # reste ouvert : Claude le lira et le fermera une fois traite
        else:
            continue
        if not any(x.get("n") == entry["n"] for x in log):
            log.append(entry)
    save("feedback.json", log[-300:])
    print(f"avis: {len(remove)} article(s) a retirer")
    return remove

def main():
    teams = load("teams.json", [])
    removed = feedback()
    if removed:  # l'article retire et tous ses doublons : on ne les reprend plus jamais
        old = load("news.json", [])
        ids = set(removed)
        for d in old:
            if d.get("id") in removed:
                ids.update(m.get("id") for m in d.get("more", []) if m.get("id"))
        save("checked.json", sorted(set(load("checked.json", [])) | ids)[-4000:])
        save("news.json", [d for d in old if d.get("id") not in ids])
    if os.environ.get("ONLY") != "matches":
        news = translate_news(update_news(teams, load("news.json", [])))
        news = translate_news(cluster(news, teams))
        cache = load("articles.json", {})
        news = summarize(news, cache, sport_of={t["id"]: t["sport"] for t in teams}, teams_by_id={t["id"]: t for t in teams})
        gone = [d["id"] for d in news if d.get("drop")]
        if gone:  # news retirees (vieil article, autre sport...) : on s'en souvient pour ne pas les reprendre
            save("checked.json", sorted(set(load("checked.json", [])) | set(gone))[-4000:])
        news = [d for d in news if not d.get("drop") and len(d.get("title", "").split()) >= 4]  # « Données » : titre vide
        for d in news:  # titres traduits avant qu'on connaisse le nom du joueur (Zaragoza -> Saragosse) : on corrige
            if d.get("orig") and not TR["blocked"]:
                try:
                    learn_names(d.get("summary", ""))  # le resume cite souvent le prenom + nom du joueur
                    d["title"] = fix_names(d["orig"], d["title"])
                except Exception as e:
                    print(f"  ! noms titre: {e}", file=sys.stderr)
        news = merge_by_summary(news, teams)
        fix_summary_lang(news, limit=80)
        twp = {t["id"]: {norm(w) for w in re.findall(r"\w+", " ".join([t["name"]] + t.get("kw", [])[:6])) if len(w) > 3} for t in teams}
        tmap_all = {t["id"]: t for t in teams}
        for d in news:
            if d.get("summary"):
                d["summary"] = polish_summary(d, twp.get(d["team"], set())) or None
            if d.get("title") and len(d["title"]) > 95 and re.search(r"[a-z]\. [A-ZÀ-Ý]", d["title"][:95]):
                d["title"] = re.split(r"(?<=[a-z])\. (?=[A-ZÀ-Ý])", d["title"], 1)[0]  # titre en 2 phrases : la 1re suffit
            if not d.get("summary") and d.get("desc") and not looks_like_data(d["desc"]):
                fr = to_french(re.sub(r"\s+", " ", d["desc"]).strip()[:500], tries=1)
                if fr and len(fr) > 80:
                    d["summary"] = polish_summary({"summary": fr, "title": d["title"]}, twp.get(d["team"], set())) or None
                    if not d["summary"]:
                        d.pop("summary")
            if not d.get("summary"):
                for m in d.get("more", []):  # le journal principal est ferme : le resume d'un autre journal
                    if m.get("summary") and not foreign_sent(m["summary"][:200]):
                        d["summary"] = polish_summary({"summary": m["summary"], "title": d["title"]}, twp.get(d["team"], set())) or None
                        if d["summary"]:
                            break
                        d.pop("summary")
            if d.get("summary"):
                d.pop("noread", None)
            try:
                d["title"] = name_in_title(d, twp.get(d["team"], set()))
            except Exception as e:
                print(f"  ! nom dans le titre: {e}", file=sys.stderr)
            if not d.get("summary"):
                d.pop("summary", None)
            tm = tmap_all.get(d["team"]) or {}
            if tm.get("sport") in ("foot", "hockey"):
                body = norm(" ".join([d.get("summary") or "", d.get("desc") or "", d.get("orig") or "", d["title"],
                                      d.get("link") or "", d.get("url") or ""]))
                if (has_kw(body, WOMEN) or any(w in body for w in ("/frauen", "/women", "/feminino", "/damen", "frauen-"))
                        or re.search(r"(?<![a-z0-9])(benfica|bayern|munchen|munich|tottenham|spurs|palace|stuttgart|vfb|yverdon|lausanne|zsc)\s+w(?:\s*[-:|]|\s*$|\s+vs)", body)
                        or "(w)" in body):
                    d["drop"] = 1  # equipe feminine (« Le Bayern prolonge avec Dallmann ») : pas l'equipe premiere
                    continue
            if has_kw(norm(d.get("title") or ""), [norm(x) for x in FLUFF]):
                d["drop"] = 1  # page sans info (« Informations sur le jeu », « Dernieres actualites ») apres traduction
                continue
            if d.get("title") and d["title"][:1].islower():
                d["title"] = d["title"][:1].upper() + d["title"][1:]
                if not d["summary"]:
                    d.pop("summary")
        for d in news:  # liens « la meme info ailleurs » : sans doublon, 8 au maximum
            seen, mm = {title_key(d["title"])[:60]}, []
            for m in sorted(d.get("more", []), key=lambda m: (not m.get("link"), not m.get("summary"))):
                k1, k2 = m.get("link") or m.get("url"), title_key(m.get("title", ""))[:60]
                if not m.get("title") or k1 in seen or k2 in seen:
                    continue
                seen.update([k1, k2])
                mm.append(m)
            if "more" in d:
                d["more"] = mm[:8]
        gone2 = [d["id"] for d in news if d.get("drop")]
        if gone2:
            save("checked.json", sorted(set(load("checked.json", [])) | set(gone2))[-4000:])
        news = [d for d in news if not d.get("drop")]
        n_img = 0  # photo des articles deja lus avant (une vingtaine par passage)
        for d in news:
            if n_img >= 25 or time_left() < 3 * 60:
                break
            if d.get("img") or d.get("imgtry"):
                continue
            for m in [d] + d.get("more", [])[:3]:
                lk = m.get("link")
                if not lk or "news.google.com" in lk:
                    continue
                n_img += 1
                try:
                    head = get(lk, timeout=8, limit=250_000).decode("utf-8", "replace").partition("</head>")[0]
                    im = page_info(head).get("img")
                    if im:
                        d["img"] = im
                        break
                except Exception:
                    pass
            d["imgtry"] = 1
        keep = {k for d in news for k in [d["id"]] + [m.get("id") or m.get("url") for m in d.get("more", [])]}
        save("articles.json", {k: v for k, v in cache.items() if k in keep})
        save("news.json", news)
    if os.environ.get("ONLY") != "news":
        ids = load("tsdb_ids.json", {})
        save("matches.json", nl_matches(espn_matches(update_matches(teams, load("matches.json", {}), ids))))
        save("tables.json", update_tables(load("tables.json", {})))
        save("tsdb_ids.json", ids)
        try:
            save("news.json", match_recaps(load("news.json", []), teams))
        except Exception as e:
            print(f"  ! resumes de match: {e}", file=sys.stderr)
        try:
            save("news.json", hockey_recaps(load("news.json", []), teams))
        except Exception as e:
            print(f"  ! resumes de hockey: {e}", file=sys.stderr)
        try:
            write_calendar(teams)
        except Exception as e:
            print(f"  ! calendrier: {e}", file=sys.stderr)
    if os.environ.get("ONLY") != "matches" and (AI_KEY or GEM_KEY):
        # a la fin (apres les matchs) : l'IA ecrit le resume du jour de chaque club, puis reecrit titres et resumes
        load_ai_cache()
        global AI_PAID
        AI_PAID = ai_paid_turn()
        print("IA : resume du jour ce passage" if AI_PAID else "IA : resume du jour au prochain passage")
        try:
            save("news.json", apply_saved_merges(load("news.json", [])))
        except Exception as e:
            print(f"  ! doublons connus: {e}", file=sys.stderr)
        save("news.json", ai_rewrite(load("news.json", []), load("articles.json", {}), teams))
        save("ai_cache.json", AI_CACHE)
        try:
            save("news.json", ai_dedupe(load("news.json", []), teams))
            # les news qui viennent d'etre regroupees : un seul resume complet avec les infos de tous les journaux
            save("news.json", ai_rewrite(load("news.json", []), load("articles.json", {}), teams))
            save("ai_cache.json", AI_CACHE)
        except StopIteration:
            pass
        except Exception as e:
            print(f"  ! doublons IA: {e}", file=sys.stderr)
        try:
            if AI_PAID:
                daily_digest(load("news.json", []), teams)
        except Exception as e:
            print(f"  ! resume du jour: {e}", file=sys.stderr)
    try:
        save("news.json", drop_other_team_matches(load("news.json", []), teams))
    except Exception as e:
        print(f"  ! controle des matchs: {e}", file=sys.stderr)
    save_caches()
    st = {"updatedAt": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")}
    # depense Claude estimee (prix Haiku 5.5 : 0,10 $ / million de mots-jetons lus, 0,50 $ ecrits)
    spend = load("ai_spend.json", {})
    if AI_STATE.get("in") or AI_STATE.get("out"):
        month = datetime.now(timezone.utc).strftime("%Y-%m")
        cost = AI_STATE.get("in", 0) / 1e6 * 0.10 + AI_STATE.get("out", 0) / 1e6 * 0.50
        spend[month] = round(spend.get(month, 0) + cost, 4)
        spend["total"] = round(spend.get("total", 0) + cost, 4)
        save("ai_spend.json", spend)
    if spend:
        st["spend"] = {"month": spend.get(datetime.now(timezone.utc).strftime("%Y-%m"), 0), "total": spend.get("total", 0),
                       "credit": spend.get("credit")}
    if AI_STATE.get("engine") or AI_STATE.get("claude_off"):
        st["ai"] = AI_STATE.get("engine") or ""
        st["claudeOff"] = bool(AI_STATE.get("claude_off"))
    else:
        old = load("status.json", {})
        if old.get("ai"):
            st["ai"], st["claudeOff"] = old["ai"], old.get("claudeOff", False)
    save("status.json", st)

if __name__ == "__main__":
    main()
