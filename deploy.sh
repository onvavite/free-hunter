#!/usr/bin/env bash
# Free Hunter — déploiement sur un Sprite Fly.io (Hacksgiving 2026).
# NE PAS exécuter sans accès Sprite (sprite login + org Fly.io).
# La clé AMD TokenLab est passée en variable d'environnement au lancement :
# elle ne doit JAMAIS être écrite dans un fichier du repo ni dans ce script.
#
# Prérequis locaux : CLI `sprite` (curl https://sprites.dev/install.sh | bash)
#                    + `sprite login` fait + connecteur Tavily créé au dashboard.
# Usage :
#   AMD_TOKENLAB_API_KEY="..." SPRITES_TAVILY_URL="https://<passerelle>/tavily" bash deploy.sh
#   (ou sans ces variables : l'agent démarre en mode règles, sans connecteur)
set -euo pipefail

SPRITE="${SPRITE_NAME:-free-hunter}"
REMOTE_DIR="/home/sprite/free-hunter"

# 1. Créer le Sprite (idempotent : échoue proprement s'il existe déjà)
sprite create "$SPRITE" --skip-console || echo "Sprite $SPRITE existe déjà, on continue."

# 2. Copier les fichiers (sprite exec --file src:dest, flag documenté)
for f in agent.py sources.py README.md requirements.txt; do
  sprite exec -s "$SPRITE" --file "./$f:$REMOTE_DIR/$f" -- mkdir -p "$REMOTE_DIR"
done

# 3. Lancer l'agent en service persistant (redémarre après réveil du Sprite).
#    Voie recommandée : `sprite-env services create` (--cmd / --args documentés).
#    Les variables d'environnement sont passées via `sprite exec --env`
#    (flag documenté de la CLI) au moment de la création du service.
#    Si `sprite-env services create` ne reprend pas ces variables sur CE Sprite,
#    vérifier sur place : `sprite exec -s $SPRITE -- sprite-env services create --help`
#    puis adapter — ne jamais écrire la clé dans un fichier du repo.
ENV_FLAGS=()
[ -n "${AMD_TOKENLAB_API_KEY:-}" ] && ENV_FLAGS+=(--env "AMD_TOKENLAB_API_KEY=${AMD_TOKENLAB_API_KEY}")
[ -n "${SPRITES_TAVILY_URL:-}" ] && ENV_FLAGS+=(--env "SPRITES_TAVILY_URL=${SPRITES_TAVILY_URL}" --env "SPRITES_CONNECTOR_KIND=tavily")
[ -n "${SPRITES_GITHUB_URL:-}" ] && ENV_FLAGS+=(--env "SPRITES_GITHUB_URL=${SPRITES_GITHUB_URL}" --env "SPRITES_CONNECTOR_KIND=github")
if sprite exec -s "$SPRITE" "${ENV_FLAGS[@]}" -- sprite-env services create free-hunter \
     --cmd python3 --args "-u $REMOTE_DIR/agent.py --port 8080"; then
  echo "Service free-hunter créé."
else
  echo "Création du service en échec — repli : lancement en arrière-plan via nohup."
  sprite exec -s "$SPRITE" "${ENV_FLAGS[@]}" -- bash -c \
    "cd $REMOTE_DIR && nohup python3 -u agent.py --port 8080 > free-hunter.log 2>&1 &"
fi

# 4. Vérification : attendre le démarrage puis interroger /health
sleep 5
sprite exec -s "$SPRITE" -- curl -s http://localhost:8080/health
echo
echo "Déployé. Dernières trouvailles :"
sprite exec -s "$SPRITE" -- curl -s http://localhost:8080/latest | head -c 2000
echo
