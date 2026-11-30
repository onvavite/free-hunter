# 🏴‍☠️ Free Hunter — chasseur de gratuit

Agent personnel pour **Hacksgiving 2026** (Fly.io) : il surveille des sources
publiques de free tiers / bêtas / crédits gratuits, détecte les nouveautés et
produit un résumé court par trouvaille (titre, ce qui est gratuit, deadline,
lien source). Il tourne en continu sur un **Sprite Fly.io** et expose un
endpoint HTTP de statut.

- 🥇 Prix visés : 1er 2 500 $, 2e 1 500 $, Weird Uncle 1 000 $
- 📅 Soumission : avant minuit PST, dimanche 29 nov. 2026
- 💰 Coût : **0 $** — inférence gratuite AMD TokenLab, sources publiques
  gratuites, plan gratuit Fly.io / Sprite.

## Comment ça marche

1. **Veille** (`agent.py`, boucle toutes les 30 min par défaut) : RSS/Atom
   (Hacker News, Lobsters, dev.to, Product Hunt), API publique GitHub Search
   (repos récents « free tier ») et catalogue `free-for-dev` (suivi par hash).
   Chaque item est scoré par mots-clés du gratuit (`free tier`, `free credits`,
   `no credit card`, `beta`, `giveaway`…). Déduplication persistante
   (`data/seen.json`) : une trouvaille n'est signalée qu'une fois.
2. **Résumé** : via **AMD TokenLab** (API OpenAI-compatible,
   modèle `DeepSeek-V4.1-Flash`, gratuit) si la clé est présente, sinon en
   **mode règles/regex** (résumé extractif) — l'agent fonctionne dans les
   deux cas, y compris en démo sans clé.
3. **Enrichissement (connecteur Sprites)** : si configuré, chaque trouvaille
   est vérifiée/enrichie par une recherche web via le connecteur.
4. **Statut HTTP** : `/health` (état, mode, connecteur, sources),
   `/latest` (dernières trouvailles en JSON), `/` (page HTML lisible).

## Connecteur Sprites utilisé : Tavily

**Tavily** est un connecteur Sprites réel (annoncé par Fly.io dans le batch
de connecteurs de novembre 2026 — recherche web, extraction de pages,
crawl). Il sert ici à vérifier une trouvaille : confirmer ce qui est
gratuit, ses limites et sa deadline, au lieu de se fier au seul titre.

Branchement (dans le dashboard Sprites : créer le connecteur Tavily, puis
l'autoriser pour ce Sprite) :

```bash
# Sur le Sprite, l'agent lit uniquement l'URL de la passerelle.
# C'est la passerelle Fly qui injecte les identifiants : AUCUNE clé
# n'apparaît dans le code, le repo ou les logs.
export SPRITES_TAVILY_URL="https://<votre-passerelle-sprites>/tavily"
export SPRITES_CONNECTOR_KIND="tavily"
```

Sans connecteur configuré, l'agent fonctionne normalement (veille directe
+ résumé) et `/health` affiche `"connector": "not_configured"`.

**Point d'extension générique** : un autre connecteur de recherche web peut
être branché de la même façon via `SPRITES_CONNECTOR_URL` (URL de passerelle)
+ `SPRITES_CONNECTOR_KIND` (nom) — le code n'envoie que `{query, max_results}`
en JSON et lit `results[].content`. Voir `agent.py:enrich_via_connector`.

## Variables d'environnement

| Variable | Obligatoire | Description |
|---|---|---|
| `AMD_TOKENLAB_API_KEY` | Non (repli règles) | Clé gratuite AMD TokenLab (30 j, sans carte). **Jamais dans le code/le repo.** |
| `AMD_TOKENLAB_BASE_URL` | Non | Défaut `https://api.tokenlab.amd.com/v1` |
| `AMD_TOKENLAB_MODEL` | Non | Défaut `DeepSeek-V4.1-Flash` |
| `SPRITES_TAVILY_URL` | Non | URL passerelle du connecteur Sprites Tavily |
| `SPRITES_CONNECTOR_KIND` | Non | Défaut `tavily` si `SPRITES_TAVILY_URL` est défini |
| `PORT` | Non | Défaut `8080` |
| `FREE_HUNTER_INTERVAL_MIN` | Non | Défaut `30` |
| `FREE_HUNTER_DATA` | Non | Dossier d'état (défaut `./data`) |

## Lancer en local

```bash
python3 agent.py --once        # un seul passage de veille, affiche les trouvailles
python3 agent.py --port 8080   # boucle + serveur HTTP
curl localhost:8080/health
curl localhost:8080/latest
```

Python 3.10+ suffit. **Stdlib uniquement, aucune dépendance** (voir
`requirements.txt`).

## Déployer sur un Sprite

```bash
bash deploy.sh   # crée le Sprite, copie les fichiers, lance en arrière-plan, vérifie /health
```

Détail des commandes dans `deploy.sh` (CLI `sprite` : `sprite create`,
`sprite exec -s <nom> -- <commande>`, `sprite-env services` pour le
processus persistant). La clé TokenLab est passée **en variable
d'environnement du service**, jamais écrite dans un fichier du repo.

## Sources surveillées

Voir `sources.py` — chaque URL a été vérifiée (HTTP 200) le 29 nov. 2026
avant inclusion. Écartées après vérification : le flux Reddit
`r/FreeStuff` (404 ce jour-là).

## Sécurité

- Aucun secret dans le code, le repo, les logs ou le chat. La clé API ne
  transite que par variable d'environnement.
- L'agent ne fait que des GET publics (aucune écriture, aucun compte créé,
  aucun paiement). L'API GitHub Search est utilisée sans authentification
  (60 req/h, largement suffisante à 1 passage / 30 min).
- `.gitignore` couvre `.env`, `data/` et `__pycache__/`.

## Fichiers

| Fichier | Rôle |
|---|---|
| `agent.py` | Boucle de veille + résumés (LLM/règles) + serveur HTTP |
| `sources.py` | Liste des sources publiques vérifiées + mots-clés |
| `deploy.sh` | Déploiement sur Sprite via `sprite exec` |
| `requirements.txt` | Aucune dépendance (stdlib uniquement) |
| `.gitignore` | `.env`, `data/`, caches |
