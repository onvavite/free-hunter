# Free Hunter — sources publiques de gratuit (toutes vérifiées HTTP 200 le 29 nov. 2026)
#
# Règle : aucune URL inventée. Chaque entrée ci-dessous a été vérifiée
# (curl -L, code 200) avant d'être incluse. Une source qui tombe en 404
# est simplement ignorée au runtime (voir agent.py) et signalée dans /health.
#
# kinds :
#   "rss"  -> flux RSS / Atom (Hacker News, Lobsters, dev.to, Product Hunt)
#   "json" -> API publique JSON sans clé (GitHub Search API, rate-limit 60 req/h sans auth)
#   "text" -> page/catalogue texte, suivi par hash (free-for-dev README)

SOURCES = [
    {
        "name": "Hacker News",
        "url": "https://news.ycombinator.com/rss",
        "kind": "rss",
        "description": "Front page HN — bêtas, lancements gratuits, Show HN.",
    },
    {
        "name": "Lobsters",
        "url": "https://lobste.rs/rss",
        "kind": "rss",
        "description": "Communauté tech — outils gratuits, self-hosted, bêtas.",
    },
    {
        "name": "dev.to",
        "url": "https://dev.to/feed",
        "kind": "rss",
        "description": "Articles dev — free tiers, outils gratuits, tutoriels.",
    },
    {
        "name": "Product Hunt",
        "url": "https://www.producthunt.com/feed",
        "kind": "rss",
        "description": "Lancements du jour — beaucoup de produits freemium / free tier.",
    },
    {
        "name": "GitHub Search (free tier)",
        "url": (
            "https://api.github.com/search/repositories"
            "?q=free+tier+created:%3E2026-11-20&sort=updated&order=desc&per_page=10"
        ),
        "kind": "json",
        "description": "Repos GitHub récents mentionnant 'free tier' (API publique, sans clé).",
    },
    {
        "name": "free-for.dev catalogue",
        "url": "https://raw.githubusercontent.com/ripienaar/free-for-dev/master/README.md",
        "kind": "text",
        "description": "Catalogue de référence des free tiers (suivi par hash : une entrée "
        "nouvelle = un changement à signaler, pas une alerte quotidienne).",
    },
]

# Mots-clés de détection du gratuit (titre + description, insensible à la casse).
# Un item est retenu si son score >= 2 (cf. FREE_HUNTER_MIN_SCORE dans agent.py).
# Les termes forts valent 2.
FREE_KEYWORDS = [
    # forts (2 pts)
    ("free tier", 2),
    ("free credits", 2),
    ("free trial", 2),
    ("no credit card", 2),
    ("free for developers", 2),
    ("free forever", 2),
    ("$0", 2),
    ("0$", 2),
    ("giveaway", 2),
    # moyens (1 pt)
    ("free", 1),
    ("gratuit", 1),
    ("beta", 1),
    ("bêta", 1),
    ("freemium", 1),
    ("open beta", 1),
    ("early access", 1),
    ("credits", 1),
    ("trial", 1),
    ("discount", 1),
    ("promo", 1),
    ("self-hosted", 1),
    ("self hosted", 1),
]

# Sources écartées après vérification (pour mémoire, ne pas ré-ajouter sans re-vérifier) :
# - https://www.reddit.com/r/FreeStuff/.rss -> 404 le 29 nov. 2026
