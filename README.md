# OMNIA EXCHANGE

**Portail public de consultation des marchés numériques, avec une identité malagasy.**

Identité visuelle : noir profond, rouge incandescent, braises et fumée. Devise d'affichage : ariary (MGA).

> **Périmètre actuel : consultation en lecture seule.** Cette version ne crée pas de comptes, ne passe aucun ordre, ne prend pas de dépôts ou retraits et ne conserve aucun actif numérique. Les prix affichés sont des références informatives, jamais des cotations exécutables. Les actualités restent des exemples éditoriaux.

## FastAPI sur Vercel

Le backend Python est déployé dans le runtime Python de Vercel. Le projet exporte l'application ASGI avec l'entrée personnalisée suivante :

~~~toml
[tool.vercel]
entrypoint = "backend.main:app"
~~~

La configuration est stockée dans `pyproject.toml`. Vercel exécute FastAPI côté serveur : **les visiteurs et l'ordinateur utilisé pour consulter le site n'ont pas besoin d'installer Python**.

Routes disponibles :
- `GET /` — page d'accueil.
- `GET /api/health` — état de l'API.
- `GET /api/coinmarketcap/status` — état du fournisseur REST (CoinMarketCap prioritaire, CoinMarketCap en repli technique), sans exposer de clé.
- `GET /api/market` — aperçu des six actifs mis en avant, servis par CoinMarketCap et convertis en MGA (repli CoinMarketCap).
- `GET /api/assets?page=1&per_page=100` — catalogue paginé des monnaies actives (CoinMarketCap, repli CoinMarketCap), cours inclus lorsqu'ils sont disponibles.
- `GET /api/assets?q=bitcoin` — recherche d'actifs par nom, symbole ou identifiant (CoinMarketCap, repli CoinMarketCap).
- `GET /api/history/{coin_id}?date=YYYY-MM-DD` — instantané historique quotidien en lecture seule (accepte aussi `DD-MM-YYYY`), CoinMarketCap puis repli CoinMarketCap.
- `GET /api/platform/profile` — fiche descriptive d'OMNIA (lecture seule).
- `GET /api/assistant/status` — état de configuration de l'assistant et du MCP CoinMarketCap, sans exposer de secrets.
- `POST /api/assistant/chat` — conversation Google Gemini Interactions API avec CoinMarketCap MCP comme unique source MCP de données crypto.
- `GET /api/guide/status` — état du guide visiteur, sans exposer de secrets.
- `POST /api/guide/chat` — guide visiteur Gemini en streaming (FR/MG/EN), sans outil de marché.
- `GET /chat` — page dédiée du guide visiteur.
- `GET /api/news` — contenus éditoriaux d'exemple.
- `GET /docs` — documentation interactive de l'API.

## SMS et vérification du téléphone (Infobip)

Le module `backend/infobip.py` utilise l'API Infobip côté serveur. Les clés ne sont jamais renvoyées au navigateur.

- `GET /api/notifications/status` — état de configuration sans exposer les secrets.
- `POST /api/security/otp/send` — envoie un code Infobip 2FA à un numéro au format international, par exemple `+26134XXXXXXX`.
- `POST /api/security/otp/verify` — vérifie le code via le `pin_id` et le PIN fournis par Infobip.
- `POST /api/notifications/sms` — envoi SMS serveur-à-serveur, protégé par l'en-tête `X-Omnia-Internal-Key`.
- `POST /api/notifications/transaction` — envoi d'un message prédéfini pour un événement de paiement/commande, également protégé par la clé interne.

L'application Infobip 2FA utilise un PIN numérique à 6 chiffres, une durée de vie de 5 minutes, cinq tentatives maximum et un plafond fournisseur de cinq envois par numéro et par jour. Infobip gère le PIN : OMNIA ne le génère pas et ne le conserve pas. Une demande acceptée par l'API SMS n'est pas une preuve de livraison au téléphone.

**Limite actuelle importante :** le formulaire du site permet de vérifier un numéro, mais cette vérification ne crée pas de compte et n'ouvre pas de session. La base membres, les commandes, les dépôts/retraits et le grand livre financier n'existent pas encore dans ce prototype. Les notifications transactionnelles sont donc des points d'intégration serveur sécurisés, pas une preuve qu'une transaction financière est exécutée.

L'expéditeur `InfoSMS` est le sender de test prévu pour la configuration initiale. Pour l'envoi réel aux clients à Madagascar, l'expéditeur doit être approuvé par Infobip et le compte doit avoir le canal SMS actif ainsi que les crédits nécessaires.

Variables Vercel :
- `INFOBIP_API_KEY` et `INFOBIP_BASE_URL`
- `INFOBIP_2FA_APPLICATION_ID` et `INFOBIP_2FA_MESSAGE_ID`
- `INFOBIP_SMS_SENDER`
- `OMNIA_INTERNAL_API_KEY` (secret distinct, serveur-à-serveur uniquement)

## WhatsApp Business et reçus Mobile Money (Telerivet)

Le numéro WhatsApp Business configuré dans Telerivet pour OMNIA EXCHANGE est **+261 38 55 283 49**. Le site expose un lien de contact direct via `https://wa.me/261385528349` dans la navigation, le bloc de contact et le pied de page.

Le statut du canal est consultable via `GET /api/notifications/whatsapp/status`. L'envoi serveur-à-serveur passe par `POST /api/notifications/whatsapp`, protégé par l'en-tête `X-Omnia-Internal-Key` (variable serveur `OMNIA_INTERNAL_API_KEY`). Le backend utilise l'identifiant de route Telerivet `TELERIVET_WHATSAPP_PHONE_ID` et l'API key `TELERIVET_API_KEY`; aucun secret n'est transmis au navigateur. Le message envoyé utilise le canal `chat` de Telerivet, rattaché à la route WhatsApp.

**Règle WhatsApp :** les messages libres sont limités à la fenêtre de service de 24 heures qui suit le dernier message du client. En dehors de cette fenêtre, un modèle WhatsApp approuvé par Meta est obligatoire. L'endpoint d'envoi ne contourne pas cette règle et ne gère pas encore les modèles transactionnels.

Le canal est bidirectionnel : le lien `wa.me` ouvre la conversation du visiteur, puis le webhook Telerivet transmet son message au guide Gemini OMNIA. La réponse est renvoyée au même numéro via la route WhatsApp Business Telerivet. Le traitement est stateless : OMNIA ne conserve pas d'historique de conversation. Le webhook WhatsApp est authentifié par un jeton dédié dans son URL (`TELERIVET_WHATSAPP_WEBHOOK_TOKEN`, **Sensitive** dans Vercel), car le connecteur Telerivet ne permet pas d'écrire le champ `secret` de ce service. Ce jeton n'est jamais renvoyé par l'API publique. Les réponses libres utilisent uniquement la fenêtre de service WhatsApp de 24 heures ; à défaut de réponse Gemini, le visiteur reçoit un message de repli.

Le webhook historique `POST /api/webhooks/telerivet/incoming-message` reste réservé aux messages authentifiés avec `TELERIVET_WEBHOOK_SECRET`, notamment aux reçus Mobile Money. Les reçus correctement authentifiés sont enregistrés dans `OMNIA PAY — Payment Receipts`, en statut `PENDING_REVIEW`, avec déduplication sur l'identifiant Telerivet. Aucun reçu seul ne confirme un paiement et aucune cryptomonnaie n'est créditée automatiquement. Le jeton WhatsApp ne peut jamais autoriser un événement provenant d'une autre route Telerivet.

Variables Vercel : `TELERIVET_API_KEY`, `TELERIVET_PROJECT_ID`, `TELERIVET_RECEIPTS_TABLE_ID`, `TELERIVET_WEBHOOK_SECRET`, `TELERIVET_WHATSAPP_WEBHOOK_TOKEN` (Sensitive) et `TELERIVET_WHATSAPP_PHONE_ID`. Le service Webhook WhatsApp Telerivet doit pointer vers `https://omnia-exchange-topaz.vercel.app/api/webhooks/telerivet/incoming-message/<jeton>`. Le traitement Gemini est limité en durée afin de respecter le délai du webhook.

## Données de marché

OMNIA EXCHANGE utilise **CoinMarketCap comme source crypto unique** pour les cotations, le catalogue, la recherche et les données historiques. Aucun repli vers CoinMarketCap, FinancialData ou une autre source crypto n'est autorisé. Si CMC est indisponible, l'API signale l'indisponibilité au lieu de réutiliser ou d'inventer des cours.

Routes publiques :
- `GET /api/market` — principaux actifs classés par marché, cotations CoinMarketCap.
- `GET /api/market/status` — état de configuration CMC sans exposer la clé.
- `GET /api/assets?page=1&per_page=100` — catalogue actif CMC, paginé.
- `GET /api/assets?q=bitcoin` — recherche dans le catalogue actif CMC.
- `GET /api/history/series/bitcoin?days=7` — série historique quotidienne réelle pour les graphiques.
- `GET /api/history/bitcoin?date=YYYY-MM-DD` — instantané quotidien historique.

### Catalogue

Le catalogue est fondé sur la carte complète des cryptomonnaies actives publiée par CoinMarketCap. Les actifs disposant d'un classement récent sont présentés en premier selon les listings CMC classés par capitalisation ; les autres actifs actifs sont ensuite accessibles par pagination et recherche. Les métriques absentes restent vides. Un actif sans cotation ne reçoit jamais de prix fictif.

### Devises

Les données crypto restent en USD à la source. Les équivalents en ariary utilisent le taux USD/MGA daté de BFM lorsque disponible, avec Frankfurter comme solution de secours **pour le taux de change seulement**. Frankfurter n'est jamais utilisé comme source de prix crypto.

### Configuration serveur

- `CMC_API_KEY` : clé API CoinMarketCap, Sensitive dans Vercel.
- `CMC_API_HOST` : hôte API HTTPS, par défaut `https://pro-api.coinmarketcap.com`.
- `CMC_API_PLAN` : nom du forfait CMC utilisé pour appliquer les limites historiques.
- `CMC_MCP_URL` : serveur MCP CMC utilisé par l'assistant.
- `GEMINI_API_KEY` et `GEMINI_MODEL` : moteur conversationnel, uniquement côté serveur.

La clé CMC n'est jamais exposée au navigateur. Après toute modification des variables Vercel, un nouveau déploiement est nécessaire.

### Historique et graphiques

Les graphiques utilisent la série réelle `/v3/cryptocurrency/quotes/historical` de CoinMarketCap (points quotidiens pour la vue de sept jours). La fiche historique par date utilise le même fournisseur. La disponibilité et la profondeur de l'historique dépendent du forfait CMC configuré ; en cas de refus du fournisseur, l'interface indique l'indisponibilité et n'affiche pas de courbe simulée.

### Fiche propre à OMNIA EXCHANGE

OMNIA est actuellement un portail informatif en lecture seule : il ne passe aucun ordre, ne détient aucun actif et n'a pas de paires de négociation propres. Les cours et volumes visibles sont des données mondiales CoinMarketCap, pas l'activité commerciale d'OMNIA.

## Assistant conversationnel Google Gemini

L'assistant est servi par FastAPI sur `POST /api/assistant/chat` et utilise l'API Interactions de Google Gemini en streaming (Server-Sent Events). Le modèle est configurable via `GEMINI_MODEL`; la clé `GEMINI_API_KEY` reste côté serveur uniquement.

**CoinMarketCap MCP est l'unique serveur MCP de données crypto déclaré à Gemini.** L'endpoint officiel est `https://mcp.coinmarketcap.com/mcp`, avec l'en-tête `X-CMC-MCP-API-KEY`. Le backend ajoute ce serveur uniquement lorsque `CMC_API_KEY` est renseignée. Aucun serveur MCP CoinMarketCap n'est déclaré.

L'assistant suit des workflows CMC structurés :
- **Marché global** : métriques globales, dérivés, tendances narratives et événements macro disponibles.
- **Analyse d'un actif** : résolution préalable de l'identité via la recherche CMC, puis cotations, informations, métriques de détenteurs, analyse technique et actualités selon la demande.
- **Explication d'un mouvement** : comparaison avec le marché global, le secteur, les actualités datées et les données disponibles ; les limites et données manquantes sont signalées.
- **Recherche documentaire** : consultation des contenus publiés par le projet crypto lorsqu'ils sont disponibles dans CMC.

Le catalogue précis d'outils dépend de la version du serveur CMC et des droits du compte. L'assistant ne suppose jamais qu'une métrique non retournée existe. L'API publique OMNIA peut encore utiliser CoinMarketCap REST comme repli de disponibilité, mais ce repli n'est pas exposé à l'assistant et ne remplace pas CMC dans ses analyses.

Variables Vercel :
- `GEMINI_API_KEY` — clé Gemini, type Sensitive, côté serveur.
- `GEMINI_MODEL` — identifiant du modèle Gemini autorisé pour la clé.
- `CMC_API_KEY` — clé CoinMarketCap, type Sensitive ; active les appels REST et CoinMarketCap MCP.
- `CMC_API_HOST` — hôte REST HTTPS CoinMarketCap.
- `CMC_API_PLAN` — profondeur historique correspondant au forfait réellement souscrit.
- `CMC_MCP_URL` — endpoint MCP CoinMarketCap (valeur par défaut ci-dessus).

Les appels Gemini utilisent `store: false`. L'historique récent est renvoyé comme contexte éphémère depuis le navigateur ; recharger la page efface cet historique local. Les réponses restent informatives : aucun ordre, dépôt, retrait, transfert ou service de garde n'est exposé.

Référentiel d'implémentation : [docs/CMC_AGENT_CONTEXT.md](docs/CMC_AGENT_CONTEXT.md). La documentation officielle CMC reste la référence pour les outils, les quotas, la couverture et les droits du forfait.

## Guide visiteur (chatbot)

Le guide visiteur est distinct de l'assistant de marché : il explique les objectifs, le fonctionnement, les sections et les limites d'OMNIA EXCHANGE. Il n'utilise aucun outil MCP, ne fournit pas de cotation en direct et ne remplace pas l'assistant de marché.

- `GET /api/guide/status` — état de configuration du guide, sans secret.
- `POST /api/guide/chat` — réponse Gemini en streaming SSE (`delta`, `done`, `error`). Message limité à 800 caractères, historique à 6 messages, 400 jetons de sortie.
- `GET /chat` — page dédiée. La bulle est injectée par `frontend/guide-widget.js` sur les pages qui chargent ce script (`frontend/index.html` et `frontend/chat.html`).

Le modèle détecte automatiquement le français, le malagasy ou l'anglais et répond dans la langue du visiteur. Les faits utilisés par le prompt sont centralisés dans `backend/guide_knowledge.py` ; les consignes interdisent d'inventer, de révéler un secret et de donner un conseil financier.

### Variables d'environnement

| Variable | Rôle | Défaut |
|---|---|---|
| `GEMINI_API_KEY` | Obligatoire pour activer le guide. Variable **Sensitive** côté serveur. | aucune |
| `GEMINI_MODEL` | Identifiant du modèle Gemini du guide visiteur, autorisé pour votre clé. Obligatoire : aucun modèle par défaut n'est supposé. | aucune |

Aucune clé n'est présente dans le dépôt ni dans `frontend/`. `.env` est ignoré par Git ; `.env.example` ne contient que des emplacements vides. Si `GEMINI_API_KEY` ou `GEMINI_MODEL` manque, `POST /api/guide/chat` renvoie **503 `GUIDE_NOT_CONFIGURED`** avec le nom de la variable à renseigner.

### Lancement local

~~~bash
cp .env.example .env
# renseigner GEMINI_API_KEY et GEMINI_MODEL dans .env, sans jamais les commiter
python -m venv .venv
source .venv/bin/activate        # Windows : .venv\Scripts\Activate.ps1
pip install -r requirements.txt
uvicorn backend.main:app --reload
~~~

Ouvrir `http://127.0.0.1:8000/` (bulle) et `http://127.0.0.1:8000/chat` (page dédiée). Sans clé, `/api/guide/status` renvoie `available: false` et `POST /api/guide/chat` renvoie `503` avec le code `GUIDE_NOT_CONFIGURED` : c'est le chemin d'erreur attendu.

### Déploiement Vercel

Ajouter `GEMINI_API_KEY` dans Vercel → Project → Settings → Environment Variables, en **Sensitive**, pour Preview et Production, puis redéployer. La configuration Vercel reste l'entrée `[tool.vercel]` de `pyproject.toml` ; il n'y a pas de `vercel.json` ni de build frontend séparé. Les fichiers statiques sont servis par FastAPI.

Le garde-fou intégré est volontairement simple : 8 requêtes par minute et par instance, 800 caractères par message, 6 messages d'historique et 400 jetons de sortie. Comme Vercel peut faire évoluer plusieurs instances, une limite globale doit être ajoutée au niveau du pare-feu/WAF pour une exposition publique importante.

## Ouvrir le prototype sans Python

Pour consulter le frontend en local :
1. Télécharger le dépôt avec **Code → Download ZIP**.
2. Décompresser le dossier.
3. Ouvrir `frontend/index.html`.

La navigation, le tableau, les graphiques et le convertisseur fonctionnent en mode démo. Les appels directs aux fournisseurs depuis `file://` dépendent des règles CORS et des limites des sources ; le mode démo reste disponible en cas d'échec.

## Développement local du backend (facultatif)

Pour exécuter FastAPI sur un ordinateur de développement avec Python 3.12 :

~~~bash
python -m venv .venv
~~~

Windows PowerShell :
~~~powershell
.venv\Scripts\Activate.ps1
~~~

macOS / Linux :
~~~bash
source .venv/bin/activate
~~~

Installer et démarrer :
~~~bash
pip install -r requirements.txt
uvicorn backend.main:app --reload
~~~

Puis ouvrir http://127.0.0.1:8000.

## Technologies

- HTML5 : structure de l'interface.
- CSS3 : design responsive, animations et effets de braise.
- JavaScript : interactions, graphiques, convertisseur et adaptateur des cours.
- Python / FastAPI : API serveur de lecture seule.
- httpx : appels asynchrones aux fournisseurs publics.

## Sécurité et limites

- Aucune fonction d'achat, vente, ordre, dépôt, retrait, wallet ou garde d'actifs n'est exposée.
- Aucun secret API n'est placé dans le frontend. Les clés CoinMarketCap restent dans des variables serveur Sensitive (`CMC_API_KEY`, `COINGECKO_PRO_API_KEY` ou `COINGECKO_DEMO_API_KEY`).
- Aucune clé privée, pièce d'identité ou donnée biométrique ne doit être enregistrée dans ce prototype.
- Avant tout service financier réel, il faudra examiner le cadre légal malgache et faire auditer les composants concernés par des professionnels compétents.
