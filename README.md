# 🏴‍☠️ Free Hunter — free-tier hunter

Personal agent for **Hacksgiving 2026** (Fly.io): it watches public sources
of free tiers / betas / free credits, detects new ones, and produces a short
summary per find (title, what is free, deadline, source link). It runs
continuously on a **Fly.io Sprite** and exposes an HTTP status endpoint.

- 🥇 Prizes: 1st $2,500, 2nd $1,500, Weird Uncle $1,000
- 📅 Submission: before midnight PST, Sunday Nov 29, 2026
- 💰 Cost: **$0** — free AMD TokenLab inference, free public sources,
  Fly.io / Sprite free plan.

## How it works

1. **Watch loop** (`agent.py`, every 30 min by default): RSS/Atom
   (Hacker News, Lobsters, dev.to, Product Hunt), public GitHub Search API
   (recent "free tier" repos), and the `free-for-dev` catalogue
   (hash-tracked). Each item is scored on free-tier keywords (`free tier`,
   `free credits`, `no credit card`, `beta`, `giveaway`…). Persistent dedup
   (`data/seen.json`): a find is only reported once.
2. **Summary**: via **AMD TokenLab** (OpenAI-compatible API,
   `DeepSeek-V4.1-Flash` model, free) when the key is present, otherwise in
   **rules/regex mode** (extractive summary) — the agent works in both
   cases, including in a keyless demo.
3. **Enrichment (Sprites connector)**: when configured, each find is
   verified/enriched by a web search through the connector.
4. **HTTP status**: `/health` (state, mode, connector, sources),
   `/latest` (latest finds as JSON), `/` (readable HTML page).

## Sprites connector used: Tavily

**Tavily** is a real Sprites connector (announced by Fly.io in the
November 2026 connector batch — web search, page extraction, crawl). It is
used here to verify a find: confirm what is free, its limits and its
deadline, instead of trusting the title alone.

Wiring (in the Sprites dashboard: create the Tavily connector, then
authorize it for this Sprite):

```bash
# On the Sprite, the agent only reads the gateway URL.
# The Fly gateway injects the credentials: NO key appears
# in the code, the repo or the logs.
export SPRITES_TAVILY_URL="https://<your-sprites-gateway>/tavily"
export SPRITES_CONNECTOR_KIND="tavily"
```

Without a configured connector, the agent works normally (direct watch
+ summary) and `/health` shows `"connector": "not_configured"`.

**Generic extension point**: another web-search connector can be wired the
same way via `SPRITES_CONNECTOR_URL` (gateway URL) + `SPRITES_CONNECTOR_KIND`
(name) — the code only sends `{query, max_results}` as JSON and reads
`results[].content`. See `agent.py:enrich_via_connector`.

## Environment variables

| Variable | Required | Description |
|---|---|---|
| `AMD_TOKENLAB_API_KEY` | No (rules fallback) | Free AMD TokenLab key (30 days, no card). **Never in the code/repo.** |
| `AMD_TOKENLAB_BASE_URL` | No | Default `https://api.tokenlab.amd.com/v1` |
| `AMD_TOKENLAB_MODEL` | No | Default `DeepSeek-V4.1-Flash` |
| `SPRITES_TAVILY_URL` | No | Sprites Tavily connector gateway URL |
| `SPRITES_CONNECTOR_KIND` | No | Default `tavily` when `SPRITES_TAVILY_URL` is set |
| `PORT` | No | Default `8080` |
| `FREE_HUNTER_INTERVAL_MIN` | No | Default `30` |
| `FREE_HUNTER_DATA` | No | State directory (default `./data`) |

## Run locally

```bash
python3 agent.py --once        # a single watch pass, prints the finds
python3 agent.py --port 8080   # loop + HTTP server
curl localhost:8080/health
curl localhost:8080/latest
```

Python 3.10+ is enough. **Stdlib only, no dependencies** (see
`requirements.txt`).

## Deploy on a Sprite

```bash
bash deploy.sh   # creates the Sprite, copies the files, starts it in the background, checks /health
```

Command details in `deploy.sh` (CLI `sprite`: `sprite create`,
`sprite exec -s <name> -- <command>`, `sprite-env services` for the
persistent process). The TokenLab key is passed as a **service environment
variable**, never written to a file in the repo.

## Watched sources

See `sources.py` — every URL was verified (HTTP 200) on Nov 29, 2026
before inclusion. Discarded after verification: the `r/FreeStuff` Reddit
feed (404 that day).

## Security

- No secrets in the code, repo, logs or chat. The API key only travels via
  environment variable.
- The agent only makes public GET requests (no writes, no accounts created,
  no payments). GitHub Search API is used unauthenticated (60 req/h, plenty
  at 1 pass / 30 min).
- `.gitignore` covers `.env`, `data/` and `__pycache__/`.

## Files

| File | Role |
|---|---|
| `agent.py` | Watch loop + summaries (LLM/rules) + HTTP server |
| `sources.py` | List of verified public sources + keywords |
| `deploy.sh` | Sprite deployment via `sprite exec` |
| `requirements.txt` | No dependencies (stdlib only) |
| `.gitignore` | `.env`, `data/`, caches |
