#!/usr/bin/env python3
"""Petit script rapide (toutes les 5 minutes) :
1. notifications du matin, midi, apres-midi et soir (8h, 12h, 16h, 20h heure suisse) via ntfy.sh (gratuit) ;
2. scores en direct du hockey (National League) pendant les matchs du LHC et du ZSC.
Aucune IA ici : ca ne coute rien."""
import json, os, sys, urllib.request
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
D = lambda f: os.path.join(ROOT, "data", f)
TZ = ZoneInfo("Europe/Zurich")
SITE = "https://owenfreerider-stack.github.io/monfilsport/"
SLOTS = [8, 18]  # 2 points par jour, seulement les news importantes
SHORT = {"bayern": "Bayern", "spurs": "Tottenham", "benfica": "Benfica", "yverdon": "Yverdon", "lhc": "LHC",
         "nl": "Hockey suisse", "ski": "Ski", "zsc": "ZSC", "stuttgart": "Stuttgart", "palace": "Palace"}
CAT_W = {"transfert": 0, "blessure": 1, "match": 2, "club": 3, "tifo": 3, "coulisses": 4}
UA = "Mozilla/5.0 (NewsSport)"


def load(f, dflt):
    try:
        with open(D(f), encoding="utf-8") as fh:
            return json.load(fh)
    except Exception:
        return dflt


def save(f, obj):
    with open(D(f), "w", encoding="utf-8") as fh:
        json.dump(obj, fh, ensure_ascii=False, indent=1)


def get(url, timeout=20):
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()


# ---------- 1. notifications ----------
WOMEN_W = ["frauen", "damen", "spielerin", "women", "womens", "wsl", "feminin", "feminine", "feminino", "feminina", "joueuse",
           "jogadoras", "uwcl", "lionesses", "liga bpi", "d1 arkema"]


def womenish(n):
    """Securite en plus : jamais de foot / hockey feminin dans les notifications."""
    import unicodedata
    txt = " ".join(str(n.get(k) or "") for k in ("title", "orig", "summary", "url"))
    txt = unicodedata.normalize("NFKD", txt).encode("ascii", "ignore").decode().lower()
    return any(w in txt for w in WOMEN_W)


def notify():
    st = load("notif.json", {})
    topic = st.get("topic")
    if not topic:
        return False
    now = datetime.now(TZ)
    today = now.strftime("%Y-%m-%d")
    due = [h for h in SLOTS if now.hour >= h and now.hour < h + 2]  # on rattrape un retard de GitHub, max 2h
    sent = st.get("sent", {}).get(today, [])
    slot = next((h for h in reversed(due) if h not in sent), None)
    if slot is None:
        return False
    news = load("news.json", [])
    since = st.get("last") or int((now - timedelta(hours=4)).timestamp() * 1000)
    if slot == 8:  # le matin : tout ce qui est arrive depuis la veille au soir
        since = min(since, int((now - timedelta(hours=12)).timestamp() * 1000))
    def pub_ms(n):  # date de publication de l'article (pas la date ou on l'a trouve)
        try:
            return int(datetime.fromisoformat(str(n.get("date", "")).replace("Z", "+00:00")).timestamp() * 1000)
        except Exception:
            return 0
    # seulement les news du jour : publiees depuis le dernier point (et jamais plus vieilles que 14h)
    floor = int((now - timedelta(hours=14)).timestamp() * 1000)
    fresh = [n for n in news if isinstance(n, dict) and n.get("title") and (n.get("added") or 0) > since
             and pub_ms(n) > max(floor, since - 3 * 3600 * 1000) and not womenish(n)]
    def important(n):
        if len(n.get("summary") or "") < 60:
            return False  # seulement des news deja resumees par l'IA
        nsrc = max(int(n.get("mix") or 1), 1 + len(n.get("more") or []))  # nombre de journaux qui en parlent
        cat, rum = n.get("cat"), bool(n.get("rumeur"))
        if nsrc >= 3:
            return True  # beaucoup de journaux en parlent : c'est important
        if cat in ("blessure", "match") and nsrc >= 2:
            return True
        return cat == "transfert" and not rum  # transfert officiel (signature, prolongation, depart)
    fresh = [n for n in fresh if important(n)]
    fresh.sort(key=lambda n: (-max(int(n.get("mix") or 1), 1 + len(n.get("more") or [])),
                              CAT_W.get(n.get("cat"), 5), -(n.get("added") or 0)))
    pick, per = [], {}
    for n in fresh:
        t = n.get("team", "")
        if per.get(t, 0) >= 1:
            continue
        per[t] = per.get(t, 0) + 1
        pick.append(n)
        if len(pick) >= 3:
            break
    st.setdefault("sent", {})[today] = sent + [slot]
    st["sent"] = {k: v for k, v in st["sent"].items() if k >= (now - timedelta(days=3)).strftime("%Y-%m-%d")}
    if not pick:  # rien de neuf : pas de notification inutile
        save("notif.json", st)
        print(f"notif {slot}h : rien de neuf")
        return True
    names = {"8": "L'essentiel du matin", "18": "L'essentiel du soir"}
    lines = [f"• {SHORT.get(n.get('team'), '')} : {n['title']}" for n in pick]
    body = {"topic": topic, "title": f"News Sport · {names[str(slot)]}", "message": "\n".join(lines),
            "tags": ["newspaper"], "priority": 3}
    try:
        # une notification par news : chacune s'affiche en entier (l'iPhone coupe les longues notifications)
        okp = 0
        for k, n in enumerate(pick):
            okp += send_push(f"{SHORT.get(n.get('team'), 'News Sport')} · {names[str(slot)]}", n["title"],
                             url="./#notif=" + n["id"], badge=len(pick), tag="ns-" + n["id"])
        if okp == 0:  # pas (encore) de notif dans l'appli : ntfy
            req = urllib.request.Request("https://ntfy.sh/", data=json.dumps(body).encode("utf-8"),
                                         headers={"Content-Type": "application/json", "User-Agent": UA})
            urllib.request.urlopen(req, timeout=20).read()
        st["last"] = int(now.timestamp() * 1000)
        print(f"notif {slot}h envoyee ({len(pick)} news)")
    except Exception as e:
        print(f"! notif: {e}", file=sys.stderr)
        st["sent"][today] = sent  # on reessaiera au prochain passage
    save("notif.json", st)
    return True


# ---------- 2. hockey en direct ----------
NL_IDS = {"lhc": "lausanne", "zsc": "zsc"}


def norm(s):
    import unicodedata
    s = unicodedata.normalize("NFKD", str(s or "")).encode("ascii", "ignore").decode().lower()
    return " ".join(s.replace("-", " ").split())


def hockey_live():
    matches = load("matches.json", {})
    now = datetime.now(timezone.utc)
    want = []
    for tid in NL_IDS:
        n = (matches.get(tid) or {}).get("next") or {}
        try:
            dt = datetime.fromisoformat(str(n.get("date", "")).replace("Z", "+00:00"))
        except Exception:
            continue
        if dt.tzinfo and dt - timedelta(minutes=10) <= now <= dt + timedelta(hours=3, minutes=30):
            want.append(tid)
    old = load("live.json", {})
    if not want:
        if old:  # on vide apres le match
            save("live.json", {})
            return True
        return False
    try:
        games = json.loads(get("https://www.nationalleague.ch/api/games?lang=fr-CH", timeout=25).decode("utf-8"))
    except Exception as e:
        print(f"! hockey live: {e}", file=sys.stderr)
        return False
    if isinstance(games, dict):
        games = games.get("games") or []
    out = {}
    for tid in want:
        key = NL_IDS[tid]
        best = None
        for g in games:
            h, a = g.get("homeTeamName", ""), g.get("awayTeamName", "")
            if key not in norm(h) and key not in norm(a):
                continue
            try:
                dt = datetime.fromisoformat(g["date"]).astimezone(timezone.utc)
            except Exception:
                continue
            if abs((dt - now).total_seconds()) < 5 * 3600 and (best is None or abs(dt - now) < abs(best[0] - now)):
                best = (dt, g)
        if not best:
            continue
        dt, g = best
        stt = str(g.get("status", "")).lower()
        done = stt == "finished"
        started = done or dt <= now
        out[tid] = {"home": g.get("homeTeamName", ""), "away": g.get("awayTeamName", ""),
                    "h": g.get("homeTeamResult"), "a": g.get("awayTeamResult"),
                    "state": "post" if done else ("in" if started else "pre"), "status": g.get("status", ""),
                    "ot": bool(g.get("isOvertime")), "so": bool(g.get("isShootout")),
                    "date": dt.strftime("%Y-%m-%dT%H:%M:%SZ"), "at": now.strftime("%Y-%m-%dT%H:%M:%SZ")}
    cmp_old = {k: {kk: vv for kk, vv in v.items() if kk != "at"} for k, v in old.items()}
    cmp_new = {k: {kk: vv for kk, vv in v.items() if kk != "at"} for k, v in out.items()}
    if cmp_old != cmp_new:
        save("live.json", out)
        print("hockey live:", json.dumps(cmp_new, ensure_ascii=False))
        return True
    return False


# ---------- notifications dans l'appli (Web Push, gratuit) ----------
def collect_subs():
    """L'appli depose son inscription sur ntfy (gardee 12h) ; on la range dans data/push.json."""
    topic = load("notif.json", {}).get("topic")
    if not topic:
        return []
    db = load("push.json", {"subs": []})
    known = {x.get("endpoint") for x in db["subs"]}
    new = []
    try:
        raw = get(f"https://ntfy.sh/{topic}-sub/json?poll=1&since=12h", timeout=20).decode("utf-8")
    except Exception as e:
        print(f"! inscriptions: {e}", file=sys.stderr)
        return []
    lines = [x for x in raw.splitlines() if x.strip()]
    print(f"inscriptions recues sur ntfy (12h) : {len(lines)}")
    for line in lines:
        try:
            ev = json.loads(line)
            sub = json.loads(ev.get("message") or "")
        except Exception:
            continue
        ep = sub.get("endpoint") if isinstance(sub, dict) else None
        keys = sub.get("keys") if isinstance(sub, dict) else None
        if not ep or not str(ep).startswith("https://") or not isinstance(keys, dict) or ep in known:
            continue
        known.add(ep)
        new.append({"endpoint": ep, "keys": {"p256dh": keys.get("p256dh", ""), "auth": keys.get("auth", "")}})
    if new:
        db["subs"] = db["subs"] + new
        save("push.json", db)
        print(f"{len(new)} nouvelle(s) inscription(s)")
    return new


def publish_pubkey():
    """Calcule la cle publique a partir de la cle secrete et la met dans data/vapid_pub.json pour l'appli."""
    key = os.environ.get("VAPID_PRIVATE", "").strip()
    if not key:
        return
    try:
        import base64
        from py_vapid import Vapid
        from cryptography.hazmat.primitives import serialization
        v = Vapid.from_string(key)
        raw = v.public_key.public_bytes(serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint)
        pub = base64.urlsafe_b64encode(raw).rstrip(b"=").decode()
        if load("vapid_pub.json", {}).get("key") != pub:
            save("vapid_pub.json", {"key": pub})
            print("cle publique enregistree")
    except Exception as e:
        print(f"! cle publique: {e}", file=sys.stderr)


def send_push(title, body, subs=None, url="./", badge=0, tag="ns"):
    key = os.environ.get("VAPID_PRIVATE", "").strip()
    db = load("push.json", {"subs": []})
    subs = db["subs"] if subs is None else subs
    if not key or not subs:
        return 0
    try:
        from pywebpush import webpush, WebPushException
    except Exception as e:
        print(f"! pywebpush: {e}", file=sys.stderr)
        return 0
    ok, dead = 0, set()
    data = json.dumps({"title": title, "body": body, "url": url, "badge": badge, "tag": tag}, ensure_ascii=False)
    for sub in subs:
        try:
            webpush(sub, data, vapid_private_key=key, ttl=6 * 3600,
                    vapid_claims={"sub": "mailto:actions@users.noreply.github.com"})
            ok += 1
        except WebPushException as e:
            code = getattr(getattr(e, "response", None), "status_code", 0)
            print(f"! push {code}: {str(e)[:160]}", file=sys.stderr)
            if code in (404, 410):
                dead.add(sub.get("endpoint"))
        except Exception as e:
            print(f"! push: {e}", file=sys.stderr)
    if dead:
        db["subs"] = [x for x in db["subs"] if x.get("endpoint") not in dead]
        save("push.json", db)
    print(f"push : {ok} envoye(s)")
    return ok


def test_notif():
    topic = load("notif.json", {}).get("topic")
    body = {"topic": topic, "title": "News Sport · Test", "tags": ["newspaper"],
            "message": "Ça marche ! Tu recevras le point des news à 8h, 12h, 16h et 20h."}
    if send_push(body["title"], body["message"]) == 0:
        req = urllib.request.Request("https://ntfy.sh/", data=json.dumps(body).encode("utf-8"),
                                     headers={"Content-Type": "application/json", "User-Agent": UA})
        urllib.request.urlopen(req, timeout=20).read()
    print("notif test envoyee")


if __name__ == "__main__":
    publish_pubkey()
    try:
        fresh_subs = collect_subs()
        if fresh_subs:  # bienvenue : une notif d'essai pour le nouveau telephone
            send_push("News Sport", "Notifications activées ✓ Le point des news arrive à 8h, 12h, 16h et 20h.", fresh_subs)
    except Exception as e:
        print(f"! push: {e}", file=sys.stderr)
    if os.environ.get("NOTIF_TEST"):
        test_notif()
    for f in (notify, hockey_live):
        try:
            f()
        except Exception as e:
            print(f"! {f.__name__}: {e}", file=sys.stderr)
