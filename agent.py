#!/usr/bin/env python3
"""
Free Hunter — agent « chasseur de gratuit » pour Hacksgiving 2026 (Fly.io Sprites).

Surveille des sources publiques de free tiers / bêtas / crédits gratuits,
détecte les nouveautés et produit un résumé court par trouvaille :
titre, ce qui est gratuit, deadline si connue, lien source.

Fonctionnement
-------------
* Boucle de veille (intervalle via FREE_HUNTER_INTERVAL_MIN, défaut 30 min)
  + serveur HTTP de statut :  /health  /latest  /
* Inférence gratuite : API OpenAI-compatible AMD TokenLab
  (base https://api.tokenlab.amd.com/v1, modèle DeepSeek-V4.1-Flash).
  La clé est lue UNIQUEMENT depuis la variable d'environnement
  AMD_TOKENLAB_API_KEY — jamais dans le code, jamais dans les logs.
  Sans clé : mode règles/regex (résumé extractif), l'agent fonctionne
  quand même en démo.
* Connecteur Sprites : Tavily (recherche web / extraction, connecteur réel
  Fly.io Sprites — changelog Fly.io, batch nov. 2026) ou GitHub (recherche
  de dépôts via la passerelle). L'agent appelle l'URL de passerelle du
  connecteur via SPRITES_TAVILY_URL ou SPRITES_GITHUB_URL ; c'est la
  passerelle Fly qui injecte les identifiants — aucune clé dans le code.
  Sans connecteur configuré, l'enrichissement est ignoré et /health
  l'indique ("connector": "not_configured"). Point d'extension générique :
  SPRITES_CONNECTOR_URL + SPRITES_CONNECTOR_KIND (voir README).

Stack : Python 3 stdlib uniquement (urllib, http.server, xml, json).
Aucune dépendance payante, aucun service externe payant. Coût : 0 $.

Usage :
    python3 agent.py              # boucle + serveur HTTP sur $PORT (défaut 8080)
    python3 agent.py --once       # un seul passage de veille, puis quitte
    python3 agent.py --port 8080  # port HTTP explicite
"""

import hashlib
import html
import json
import os
import re
import sys
import threading
import time
import urllib.error
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from sources import FREE_KEYWORDS, SOURCES

VERSION = "1.0.0"
USER_AGENT = "FreeHunter/1.0 (Hacksgiving 2026; +https://fly.io/hacksgiving/)"
FETCH_TIMEOUT = 20

# --- configuration par variables d'environnement ---------------------------
PORT = int(os.environ.get("PORT", "8080"))
INTERVAL_MIN = float(os.environ.get("FREE_HUNTER_INTERVAL_MIN", "30"))
MIN_SCORE = int(os.environ.get("FREE_HUNTER_MIN_SCORE", "2"))  # 2 = un terme fort ou deux faibles
DATA_DIR = os.environ.get("FREE_HUNTER_DATA", os.path.join(os.path.dirname(os.path.abspath(__file__)), "data"))
TOKENLAB_BASE = os.environ.get("AMD_TOKENLAB_BASE_URL", "https://api.tokenlab.amd.com/v1")
TOKENLAB_MODEL = os.environ.get("AMD_TOKENLAB_MODEL", "DeepSeek-V4.1-Flash")
# Connecteur Sprites (Tavily par défaut ; passerelle Fly injecte les identifiants).
TAVILY_URL = os.environ.get("SPRITES_TAVILY_URL", "")
# Connecteur Sprites GitHub (recherche de dépôts via la passerelle Fly).
GITHUB_URL = os.environ.get("SPRITES_GITHUB_URL", "")
CONNECTOR_KIND = os.environ.get(
    "SPRITES_CONNECTOR_KIND",
    "tavily" if TAVILY_URL else ("github" if GITHUB_URL else ""))

os.makedirs(DATA_DIR, exist_ok=True)
SEEN_FILE = os.path.join(DATA_DIR, "seen.json")
LATEST_FILE = os.path.join(DATA_DIR, "latest.json")

state = {
    "started_at": datetime.now(timezone.utc).isoformat(),
    "last_check": None,
    "last_error": None,
    "sources_ok": {},
    "findings": [],       # trouvailles de la session, plus récentes d'abord
    "llm_mode": "rules",  # "tokenlab" si la clé est présente, sinon "rules"
    "connector": "not_configured",
}


# --- utilitaires ------------------------------------------------------------
def log(msg):
    print(f"[{datetime.now(timezone.utc).isoformat()}] {msg}", flush=True)


def load_seen():
    try:
        with open(SEEN_FILE, encoding="utf-8") as f:
            return set(json.load(f))
    except (FileNotFoundError, json.JSONDecodeError):
        return set()


def save_seen(seen):
    with open(SEEN_FILE, "w", encoding="utf-8") as f:
        json.dump(sorted(seen), f)


def http_get(url):
    """GET public, sans authentification. Renvoie (status, bytes) ou lève."""
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=FETCH_TIMEOUT) as resp:
        return resp.status, resp.read()


def score_text(text):
    """Score de 'gratuité' : somme des poids des mots-clés trouvés."""
    low = text.lower()
    score = 0
    matched = []
    for kw, weight in FREE_KEYWORDS:
        if kw in low:
            score += weight
            matched.append(kw)
    return score, matched


def clean(text):
    text = html.unescape(re.sub(r"<[^>]+>", " ", text or ""))
    return re.sub(r"\s+", " ", text).strip()


# --- parsers de sources -----------------------------------------------------
def parse_rss(data):
    """RSS ou Atom -> liste de {title, link, summary}."""
    items = []
    root = ET.fromstring(data)
    for entry in root.iter():
        tag = entry.tag.split("}")[-1]
        if tag not in ("item", "entry"):
            continue
        title, link, summary = "", "", ""
        for child in entry:
            ctag = child.tag.split("}")[-1]
            if ctag == "title":
                title = clean(child.text)
            elif ctag == "link":
                link = child.get("href") or clean(child.text)
            elif ctag in ("description", "summary", "content"):
                if not summary:
                    summary = clean(child.text)
        if title and link:
            items.append({"title": title, "link": link, "summary": summary})
    return items


def parse_github_search(data):
    items = []
    for repo in json.loads(data).get("items", []):
        items.append({
            "title": repo.get("full_name", ""),
            "link": repo.get("html_url", ""),
            "summary": clean(repo.get("description") or ""),
        })
    return items


def fetch_source(source):
    """Récupère une source, renvoie (items, note). Les erreurs sont renvoyées, pas levées."""
    status, raw = http_get(source["url"])
    if status != 200:
        raise RuntimeError(f"HTTP {status}")
    kind = source["kind"]
    if kind == "rss":
        return parse_rss(raw), f"{len(raw)} o"
    if kind == "json":
        return parse_github_search(raw), f"{len(raw)} o"
    if kind == "text":
        # Catalogue : on ne signale que le hash (détection de changement).
        # 1er passage : on enregistre le hash silencieusement (pas de trouvaille).
        # Passages suivants : trouvaille seulement si le hash a changé.
        digest = hashlib.sha256(raw).hexdigest()[:12]
        hash_file = os.path.join(DATA_DIR, "catalog_hashes.json")
        try:
            with open(hash_file, encoding="utf-8") as f:
                hashes = json.load(f)
        except (FileNotFoundError, json.JSONDecodeError):
            hashes = {}
        previous = hashes.get(source["name"])
        hashes[source["name"]] = digest
        with open(hash_file, "w", encoding="utf-8") as f:
            json.dump(hashes, f)
        if previous is None or previous == digest:
            return [], f"sha256:{digest} (inchangé)"
        return [{"title": f"{source['name']} — catalogue mis à jour",
                 "link": source["url"],
                 "summary": "Le catalogue de référence des free tiers a changé "
                            f"(hash {previous} -> {digest}) : nouvelles offres à vérifier."}], f"sha256:{digest} (changé)"
    raise ValueError(f"kind inconnu : {kind}")


# --- résumé -----------------------------------------------------------------
def summarize_rules(item, matched):
    """Résumé extractif sans LLM : titre + ce qui est gratuit + lien."""
    summary = item["summary"]
    excerpt = (summary[:220] + "…") if len(summary) > 220 else summary
    parts = [f"**{item['title']}**"]
    if matched:
        parts.append(f"Gratuit détecté : {', '.join(sorted(set(matched)))}.")
    if excerpt:
        parts.append(excerpt)
    parts.append(f"Source : {item['link']}")
    return " ".join(parts)


def summarize_llm(item, matched):
    """Résumé via AMD TokenLab (OpenAI-compatible). Clé lue depuis l'env uniquement."""
    api_key = os.environ.get("AMD_TOKENLAB_API_KEY", "")
    if not api_key:
        return None
    payload = json.dumps({
        "model": TOKENLAB_MODEL,
        "messages": [
            {"role": "system", "content": (
                "Tu résumes une offre gratuite en 3 lignes maximum, en français : "
                "1) titre, 2) ce qui est gratuit et ses limites, 3) deadline si elle "
                "apparaît, sinon 'pas de deadline indiquée'. N'invente rien : si une "
                "info est absente, dis-le.")},
            {"role": "user", "content": (
                f"Titre : {item['title']}\nTexte : {item['summary'][:1500]}\n"
                f"Mots-clés détectés : {', '.join(matched)}\nLien : {item['link']}")},
        ],
        "max_tokens": 220,
        "temperature": 0.2,
    }).encode("utf-8")
    req = urllib.request.Request(
        f"{TOKENLAB_BASE}/chat/completions",
        data=payload,
        headers={"Authorization": "Bearer " + api_key,  # noqa: S106 — clé d'env, jamais en dur
                 "Content-Type": "application/json"},
        method="POST")
    # 60 s + 1 retry : le premier appel TokenLab peut être lent (doc connecteur).
    for attempt in (1, 2):
        try:
            with urllib.request.urlopen(req, timeout=60) as resp:
                body = json.loads(resp.read())
            text = body["choices"][0]["message"]["content"].strip()
            return text + f"\nSource : {item['link']}"
        except Exception as exc:  # noqa: BLE001 — repli règles ci-dessous
            log(f"TokenLab tentative {attempt}/2 en échec : {type(exc).__name__}")
            time.sleep(2)
    return None


def summarize(item, matched):
    """LLM si clé présente, sinon règles. Ne renvoie jamais rien d'inventé."""
    if os.environ.get("AMD_TOKENLAB_API_KEY"):
        state["llm_mode"] = "tokenlab"
        text = summarize_llm(item, matched)
        if text:
            return text, "tokenlab"
        log("Repli règles : TokenLab indisponible pour cet item.")
    state["llm_mode"] = "rules"
    return summarize_rules(item, matched), "rules"


# --- enrichissement via connecteur Sprites (optionnel) ----------------------
def enrich_via_connector(finding):
    """
    Enrichissement optionnel via un connecteur Sprites.
    Tavily : recherche web du titre pour confirmer la deadline / les limites.
    GitHub : recherche de dépôts liés au titre (premier résultat, description).
    L'URL est celle de la passerelle Fly : la passerelle injecte les
    identifiants, l'agent n'envoie et ne stocke AUCUNE clé.
    Sans connecteur configuré : no-op, l'agent reste pleinement fonctionnel.
    """
    if TAVILY_URL:
        try:
            payload = json.dumps({
                "query": finding["title"] + " free tier",
                "max_results": 3,
            }).encode("utf-8")
            req = urllib.request.Request(
                TAVILY_URL, data=payload,
                headers={"Content-Type": "application/json"}, method="POST")
            with urllib.request.urlopen(req, timeout=20) as resp:
                data = json.loads(resp.read())
            results = data.get("results", data if isinstance(data, list) else [])
            if results:
                top = results[0]
                return clean(top.get("content", top.get("snippet", "")))[:300]
        except Exception as exc:  # noqa: BLE001 — enrichissement non bloquant
            log(f"Enrichissement connecteur ignoré : {type(exc).__name__}")
            return None
    if GITHUB_URL:
        try:
            from urllib.parse import quote_plus
            url = (GITHUB_URL.rstrip("/") + "/search/repositories?q="
                   + quote_plus(finding["title"] + " free")
                   + "&per_page=3&sort=stars&order=desc")
            req = urllib.request.Request(
                url, headers={"Accept": "application/vnd.github+json"})
            with urllib.request.urlopen(req, timeout=20) as resp:
                data = json.loads(resp.read())
            items = data.get("items", [])
            if items:
                top = items[0]
                desc = clean(top.get("description") or "")[:240]
                return f"{top.get('full_name', '')} — {desc} ({top.get('html_url', '')})"
        except Exception as exc:  # noqa: BLE001 — enrichissement non bloquant
            log(f"Enrichissement connecteur ignoré : {type(exc).__name__}")
    return None


# --- passage de veille ------------------------------------------------------
def check_once():
    seen = load_seen()
    new_findings = []
    sources_ok = {}
    for source in SOURCES:
        try:
            items, note = fetch_source(source)
            sources_ok[source["name"]] = {"status": "ok", "items": len(items), "note": note}
            for item in items:
                score, matched = score_text(item["title"] + " " + item["summary"])
                if score < MIN_SCORE:
                    continue
                key = hashlib.sha256(item["link"].encode()).hexdigest()[:16]
                if key in seen:
                    continue
                seen.add(key)
                summary, mode = summarize(item, matched)
                finding = {
                    "title": item["title"],
                    "link": item["link"],
                    "score": score,
                    "keywords": sorted(set(matched)),
                    "summary": summary,
                    "summary_mode": mode,
                    "source": source["name"],
                    "found_at": datetime.now(timezone.utc).isoformat(),
                }
                enrichment = enrich_via_connector(finding)
                if enrichment:
                    finding["enrichment"] = enrichment
                    finding["enriched_via"] = CONNECTOR_KIND or "sprites-connector"
                new_findings.append(finding)
                log(f"Nouveau : [{score}] {item['title']} ({source['name']}, {mode})")
        except Exception as exc:  # noqa: BLE001 — une source en panne ne tue pas la boucle
            sources_ok[source["name"]] = {"status": "error", "error": f"{type(exc).__name__}: {exc}"}
            log(f"Source {source['name']} en échec : {type(exc).__name__}: {exc}")
    save_seen(seen)
    state["sources_ok"] = sources_ok
    state["last_check"] = datetime.now(timezone.utc).isoformat()
    state["connector"] = CONNECTOR_KIND if (TAVILY_URL or GITHUB_URL) else "not_configured"
    if new_findings:
        state["findings"] = new_findings + state["findings"]
        state["findings"] = state["findings"][:100]
        with open(LATEST_FILE, "w", encoding="utf-8") as f:
            json.dump(state["findings"], f, ensure_ascii=False, indent=2)
    log(f"Passage terminé : {len(new_findings)} nouveauté(s), "
        f"{sum(1 for s in sources_ok.values() if s['status'] == 'ok')}/{len(SOURCES)} sources OK.")
    return new_findings


def watch_loop():
    while True:
        try:
            check_once()
        except Exception as exc:  # noqa: BLE001 — la boucle ne doit jamais mourir
            state["last_error"] = f"{type(exc).__name__}: {exc}"
            log(f"Erreur boucle : {exc}")
        time.sleep(INTERVAL_MIN * 60)


# --- serveur HTTP de statut --------------------------------------------------
class Handler(BaseHTTPRequestHandler):
    def _json(self, obj, code=200):
        body = json.dumps(obj, ensure_ascii=False, indent=2).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):  # noqa: N802
        if self.path in ("/health", "/healthz"):
            self._json({
                "status": "ok",
                "agent": "free-hunter",
                "version": VERSION,
                "mode": state["llm_mode"],
                "connector": state["connector"],
                "started_at": state["started_at"],
                "last_check": state["last_check"],
                "last_error": state["last_error"],
                "sources_ok": state["sources_ok"],
                "findings_count": len(state["findings"]),
            })
        elif self.path == "/latest":
            self._json({"findings": state["findings"][:20], "count": len(state["findings"])})
        elif self.path == "/":
            rows = "".join(
                f"<li><a href='{html.escape(f['link'])}'>{html.escape(f['title'])}</a> "
                f"— {html.escape(f['source'])} (score {f['score']}, {html.escape(f['summary_mode'])})<br>"
                f"<small>{html.escape(f['summary'])}</small></li>"
                for f in state["findings"][:20]
            )
            page = ("<html><head><meta charset='utf-8'><title>Free Hunter</title></head><body>"
                    "<h1>🏴‍☠️ Free Hunter — chasseur de gratuit</h1>"
                    f"<p>Mode : {html.escape(state['llm_mode'])} · Connecteur : "
                    f"{html.escape(state['connector'])} · Dernier passage : "
                    f"{html.escape(str(state['last_check']))}</p>"
                    f"<ul>{rows or '<li>Aucune trouvaille pour le moment.</li>'}</ul>"
                    "<p><a href='/health'>/health</a> · <a href='/latest'>/latest</a></p>"
                    "</body></html>").encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(page)))
            self.end_headers()
            self.wfile.write(page)
        else:
            self._json({"error": "not found"}, code=404)

    def log_message(self, *args):  # silence les logs HTTP bruyants
        pass


def main():
    once = "--once" in sys.argv
    port = PORT
    for i, arg in enumerate(sys.argv):
        if arg == "--port" and i + 1 < len(sys.argv):
            port = int(sys.argv[i + 1])
    if not os.environ.get("AMD_TOKENLAB_API_KEY"):
        log("AMD_TOKENLAB_API_KEY absente -> mode règles (sans LLM). "
            "Définir la clé en variable d'environnement pour activer DeepSeek-V4.1-Flash.")
    else:
        state["llm_mode"] = "tokenlab"
        log("AMD_TOKENLAB_API_KEY présente -> mode TokenLab (DeepSeek-V4.1-Flash).")
    if TAVILY_URL:
        log(f"Connecteur Sprites configuré : {CONNECTOR_KIND} (URL passerelle, sans clé en code).")
    elif GITHUB_URL:
        log(f"Connecteur Sprites configuré : {CONNECTOR_KIND} (URL passerelle, sans clé en code).")
    else:
        log("Aucun connecteur Sprites configuré (ni SPRITES_TAVILY_URL ni "
            "SPRITES_GITHUB_URL) -> veille directe sur les sources publiques, "
            "enrichissement désactivé.")
    if once:
        check_once()
        print(json.dumps({"findings": state["findings"][:5]}, ensure_ascii=False, indent=2))
        return
    threading.Thread(target=watch_loop, daemon=True).start()
    server = ThreadingHTTPServer(("0.0.0.0", port), Handler)
    log(f"Free Hunter {VERSION} en écoute sur :{port} — /health /latest /")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        log("Arrêt demandé, bye.")


if __name__ == "__main__":
    main()
