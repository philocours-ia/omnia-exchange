# OMNIA EXCHANGE

**Portail public de consultation des marchés numériques, avec une identité malagasy.**

Identité visuelle : noir profond, rouge incandescent, braises et fumée. Devise d'affichage : ariary (MGA).

> **Périmètre actuel : comptes membres et consultation en lecture seule.** Les espaces Client et Administrateur sont sécurisés par Supabase Auth. Le convertisseur et les cours OMNIA achat/vente sont indicatifs ; aucun ordre réel, dépôt, retrait, paiement, portefeuille ou actif numérique n'est exécuté ou conservé par cette version. Les actualités restent des exemples éditoriaux.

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
- `GET /api/market/status` — état de configuration de CoinMarketCap pour le marché crypto mondial, sans exposer de clé.
- `GET /api/market` — références USDT/USDC en ariary via CoinMarketCap et le taux USD/MGA BFM; aucun catalogue mondial n'est désormais affiché sur l'accueil.
- `GET /api/binance/markets?quote_asset=USDT&limit=40` — paires actives Spot Binance classées par volume 24 h.
- `GET /api/binance/converter-assets` — actifs distincts des paires Binance USDT/USDC, derniers prix et icônes.
- `GET /api/binance/klines?symbol=BTCUSDT&interval=1h&limit=120` — chandeliers Spot OHLCV.
- `GET /api/binance/depth?symbol=BTCUSDT&limit=10` — instantané du carnet d'ordres.
- `GET /api/binance/trades?symbol=BTCUSDT&limit=20` — dernières transactions publiques.
- `GET /api/assets?page=1&per_page=100` — catalogue complet des actifs actifs CoinMarketCap, paginé et enrichi des cotations disponibles.
- `GET /api/assets?q=bitcoin` — recherche dans la carte complète des actifs CoinMarketCap.
- `GET /api/history/{coin_id}?date=YYYY-MM-DD` — instantané historique quotidien en lecture seule, fourni par CoinMarketCap.
- `GET /api/platform/profile` — fiche descriptive d'OMNIA (lecture seule).
- `GET /api/guide/status` — état d’OMNIA, du routage Gemini et des compétences CMC, sans secrets.
- `POST /api/guide/chat` — assistant unique OMNIA en streaming Gemini (FR/MG/EN), avec CoinMarketCap MCP et le contexte de cotations serveur.
- `GET /api/quotes/omnia-rates` — cours indicatifs OMNIA achat/vente en MGA pour les actifs disponibles sur Binance Spot USDT/USDC, avec actualisation des cotations toutes les 15 secondes.
- `GET /api/quotes/purchase-simulation?amount_usd=3&symbol=USDT` — montant total indicatif à prévoir en MGA et quantité théorique, en lecture seule.
- `GET /account`, `GET /client`, `GET /admin` — espaces membres sécurisés Client / Administrateur avec convertisseur.
- `GET /api/cmc-ai/coins/latest?slug=bitcoin&sources_limit=0` — insights CMC AI, si le forfait CMC Enterprise est activé.
- `GET /chat` — page dédiée d’OMNIA.
- `GET /docs` — documentation interactive de l'API.

## Comptes Client et Administrateur

L'authentification de l'espace membre utilise Supabase Auth et la table `public.profiles`. Toute inscription publique crée uniquement un profil `client`. Le rôle `admin` ne peut pas être choisi dans le formulaire et n'est pas modifiable par un membre depuis le navigateur.

Pour attribuer le premier accès administrateur, après inscription et confirmation de l'adresse e-mail, le propriétaire doit affecter le rôle `admin` au profil correspondant depuis l'espace Supabase sécurisé. Les lignes de profil sont protégées par RLS et un client ne peut modifier que son nom d'affichage. L'URL `https://omnia-exchange-topaz.vercel.app/account` doit être ajoutée aux URL de redirection autorisées dans Supabase Auth afin de finaliser les confirmations d'inscription.

Le convertisseur est disponible après connexion dans les deux espaces. L'achat d'une crypto avec MGA utilise le cours indicatif « OMNIA vend » ; la vente d'une crypto contre MGA utilise « OMNIA achète ». Les résultats sont des simulations et ne transmettent pas d'ordre.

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

## Factures de transaction (Resend)

Le module `backend/resend_mail.py` prépare l'envoi de factures PDF A4 par e-mail, après finalisation d'une opération. Le document contient le nom du client, le motif, le montant et sa devise, la référence de transaction, la date/heure de Madagascar, le numéro de facture et la signature textuelle OMNIA Exchange.

- `GET /api/notifications/email/status` — état de présence des variables Resend, sans exposer les secrets.
- `POST /api/notifications/invoice` — envoi serveur-à-serveur, protégé par `X-Omnia-Internal-Key`.
- Variables Vercel : `RESEND_API_KEY`, `RESEND_FROM_EMAIL` et `OMNIA_INTERNAL_API_KEY`.
- L'opération doit avoir le statut `completed`; une demande simplement approuvée ou en cours ne déclenche pas de facture.
- La réponse confirme l'acceptation par Resend, pas la livraison finale. Les webhooks de suivi ne sont pas encore intégrés.

**Limite actuelle :** l'application enregistre des demandes d'opérations, mais ne possède pas encore de grand livre ni de règlement exécuté. La route de facture est donc disponible côté serveur, sans être reliée à l'approbation manuelle actuelle. Resend sert ici aux e-mails et aux PDF ; il ne remplace pas un fournisseur SMS ou WhatsApp.

Voir [docs/RESEND_INVOICES.md](docs/RESEND_INVOICES.md) pour le contrat API et la configuration. Le format est un justificatif électronique de transaction ; sa validation comme facture fiscale officielle reste à faire selon les exigences applicables à Madagascar.

## WhatsApp Business et reçus Mobile Money (Telerivet)

Le numéro WhatsApp Business configuré dans Telerivet pour OMNIA EXCHANGE est **+261 38 55 283 49**. Le site expose un lien de contact direct via `https://wa.me/261385528349` dans la navigation, le bloc de contact et le pied de page.

Le statut du canal est consultable via `GET /api/notifications/whatsapp/status`. L'envoi serveur-à-serveur passe par `POST /api/notifications/whatsapp`, protégé par l'en-tête `X-Omnia-Internal-Key` (variable serveur `OMNIA_INTERNAL_API_KEY`). Le backend utilise l'identifiant de route Telerivet `TELERIVET_WHATSAPP_PHONE_ID` et l'API key `TELERIVET_API_KEY`; aucun secret n'est transmis au navigateur. Le message envoyé utilise le canal `chat` de Telerivet, rattaché à la route WhatsApp.

**Règle WhatsApp :** les messages libres sont limités à la fenêtre de service de 24 heures qui suit le dernier message du client. En dehors de cette fenêtre, un modèle WhatsApp approuvé par Meta est obligatoire. L'endpoint d'envoi ne contourne pas cette règle et ne gère pas encore les modèles transactionnels.

Le canal est bidirectionnel : le lien `wa.me` ouvre la conversation du visiteur, puis le webhook Telerivet transmet son message au guide Gemini OMNIA. La réponse est renvoyée au même numéro via la route WhatsApp Business Telerivet. Le traitement est stateless : OMNIA ne conserve pas d'historique de conversation. Le webhook WhatsApp est authentifié par un jeton dédié dans son URL (`TELERIVET_WHATSAPP_WEBHOOK_TOKEN`, **Sensitive** dans Vercel), car le connecteur Telerivet ne permet pas d'écrire le champ `secret` de ce service. Ce jeton n'est jamais renvoyé par l'API publique. Les réponses libres utilisent uniquement la fenêtre de service WhatsApp de 24 heures ; à défaut de réponse Gemini, le visiteur reçoit un message de repli.

Le webhook historique `POST /api/webhooks/telerivet/incoming-message` reste réservé aux messages authentifiés avec `TELERIVET_WEBHOOK_SECRET`, notamment aux reçus Mobile Money. Les reçus correctement authentifiés sont enregistrés dans `OMNIA PAY — Payment Receipts`, en statut `PENDING_REVIEW`, avec déduplication sur l'identifiant Telerivet. Aucun reçu seul ne confirme un paiement et aucune cryptomonnaie n'est créditée automatiquement. Le jeton WhatsApp ne peut jamais autoriser un événement provenant d'une autre route Telerivet.

Variables Vercel : `TELERIVET_API_KEY`, `TELERIVET_PROJECT_ID`, `TELERIVET_RECEIPTS_TABLE_ID`, `TELERIVET_WEBHOOK_SECRET`, `TELERIVET_WHATSAPP_WEBHOOK_TOKEN` (Sensitive) et `TELERIVET_WHATSAPP_PHONE_ID`. Le service Webhook WhatsApp Telerivet doit pointer vers `https://omnia-exchange-topaz.vercel.app/api/webhooks/telerivet/incoming-message/<jeton>`. Le traitement Gemini est limité en durée afin de respecter le délai du webhook.

## Données de marché

OMNIA EXCHANGE affiche désormais **Binance Spot comme source des prix des cryptomonnaies**. Le catalogue complet CoinMarketCap n'est plus affiché sur l'accueil. CoinMarketCap reste utilisé comme référence de valorisation des stablecoins USDT/USDC et pour les instantanés historiques.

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

## Marchés Spot Binance

Les marchés de négociation Spot sont séparés du classement mondial CoinMarketCap.

- Binance est la source des paires Spot, des prix de dernière transaction, des variations 24 h, des plus hauts/bas, des volumes, des chandeliers, des instantanés du carnet d'ordres et des dernières transactions.
- Les données publiques Binance sont consultées sans clé API via `https://data-api.binance.vision`; le navigateur reçoit les mises à jour temps réel via `wss://data-stream.binance.vision`.
- Le tableau met en avant les paires actives triées par volume coté, avec sélection de l'actif de cotation (USDT, USDC, BTC ou EUR).
- Le graphique utilise les chandeliers Binance Spot. Le flux WebSocket met à jour les tickers des paires affichées et le dernier chandelier.
- Le carnet d'ordres et la liste des dernières transactions sont des instantanés REST lors du changement de paire; ils ne constituent pas un carnet local synchronisé en continu.
- Endpoints internes : `GET /api/binance/markets`, `GET /api/binance/klines`, `GET /api/binance/depth`, `GET /api/binance/trades`.

Les flux Binance sont strictement consultatifs. Aucun endpoint de compte, signature, ordre, dépôt, retrait ou portefeuille n'est exposé. Les cours Binance décrivent les paires Binance et ne doivent pas être présentés comme des prix mondiaux ou comme les prix exécutables d'OMNIA.

### Icônes de cryptomonnaies

Les actifs Binance Spot affichent les icônes de [spothq/cryptocurrency-icons](https://github.com/spothq/cryptocurrency-icons), licence CC0-1.0. Pour les symboles non présents dans le jeu d'icônes, OMNIA affiche un identifiant visuel de remplacement.

## Sources de référence des cours de change

- **Binance Spot** fournit les derniers prix utilisés par le tableau des marchés et le convertisseur. Pour un actif coté en USDT ou USDC, le calcul MGA multiplie le dernier prix Binance par la valeur MGA du stablecoin de cotation.
- **CoinMarketCap** fournit la référence USD de USDT/USDC; elle est convertie en MGA avec le taux USD/MGA BFM daté. CoinMarketCap n'est plus affiché comme catalogue de prix sur l'accueil.
- **Banky Foiben'i Madagasikara (BFM)** est la source officielle du taux de référence malagasy. OMNIA interroge actuellement ce taux via Frankfurter avec le fournisseur BFM, et conserve le taux de référence daté dans les réponses.
- **Google Finance** peut être consulté comme comparateur public USD/MGA : [USD/MGA sur Google Finance](https://www.google.com/finance/quote/USD-MGA?hl=fr). Ce n'est pas l'autorité officielle malagasy et Google précise qu'il ne garantit pas l'exactitude des conversions. Nous ouvrons sa page de consultation sans scraper ni redistribuer ses données.
- Le taux de change hebdomadaire de la Douane malagasy peut être consulté séparément sur [le portail officiel des Douanes](https://www.douanes.gov.mg/cours-de-change/). Il est calculé sur la base des taux transmis par la Banque centrale durant la semaine précédente; il n'est pas nécessairement identique au cours instantané de Google Finance.

## Assistant unique OMNIA — Gemini et CoinMarketCap

OMNIA regroupe désormais l'accueil, l'aide sur la plateforme et l'analyse des marchés dans une seule conversation servie par `POST /api/guide/chat`. Il n'y a plus de route conversationnelle Julio séparée.

Les modèles Gemini sont sélectionnés selon la difficulté estimée :
- Question simple : `GEMINI_MODEL_SIMPLE` (par défaut `gemini-3.5-flash-lite`).
- Question standard : `GEMINI_MODEL`.
- Analyse complexe : `GEMINI_MODEL_COMPLEX` (par défaut `gemini-3.8-flash`).
Les autres modèles configurés restent utilisés en secours lorsqu'un fournisseur refuse ou interrompt une réponse. Les noms de modèles doivent être compatibles avec la clé Google configurée.

Les huit familles de compétences CMC intégrées aux instructions d'OMNIA sont `cmc-mcp`, `market-report`, `crypto-research`, `cmc-x402`, `cmc-api-crypto`, `cmc-api-dex`, `cmc-api-exchange` et `cmc-api-market`. L'accès effectif aux outils dépend des droits du compte CMC et de la disponibilité du MCP.

### Données et analyse CMC AI

- Les cours, métriques et le catalogue publics restent fournis par CoinMarketCap REST.
- CoinMarketCap MCP est configuré côté serveur pour les analyses de conversation.
- `GET /api/cmc-ai/coins/latest?slug=bitcoin&sources_limit=0` expose les insights CMC AI par actif. `sources_limit` accepte 0 à 100 ; le champ `citation_line` se fonde sur `sources_count` et `sources_truncated`, jamais uniquement sur la longueur de `sources[]`.
- Selon la documentation CMC actuelle, les endpoints CMC AI par actif sont réservés au forfait Enterprise. Le serveur renvoie un état explicite de restriction si le forfait déclaré n'est pas Enterprise ; aucun texte AI n'est inventé.
- Pour les probabilités de marchés de prédiction, OMNIA renvoie vers https://coinmarketcap.com/prediction-markets/ et ne transforme pas un sentiment ou un insight éditorial en probabilité.

### Cours et simulation de vente

OMNIA récupère le taux USD/MGA de référence par Frankfurter, en demandant BFM en priorité. Le taux est daté et peut différer d'un cours bancaire instantané. Les données crypto sont fournies par CoinMarketCap.

Google Finance peut être ouvert comme site de référence externe. OMNIA ne scrape pas, ne copie pas et ne redistribue pas automatiquement ses données : les conditions de Google Finance interdisent notamment leur retraitement ou leur redistribution commerciale sans accord écrit préalable.

`GET /api/quotes/purchase-simulation?amount_usd=3&symbol=USDT` calcule un devis indicatif côté serveur. La réponse expose uniquement le montant total à prévoir en MGA, le budget saisi et, lorsque le cours CMC est disponible, la quantité théorique de l'actif sélectionné. Les composantes internes de tarification ne sont pas ventilées.

La simulation d'achat est également intégrée à OMNIA Guide et ne nécessite donc pas de calculateur autonome sur la page d'accueil. Elle ne crée aucun ordre, ne réserve aucun stock, ne recueille aucune preuve de paiement et ne déclenche aucun transfert.

### Limites transactionnelles actuelles

OMNIA reste un portail de consultation en lecture seule. Les comptes clients, achats/ventes exécutables, paiements Mvola, vérification de reçus côté client, retraits crypto, portefeuilles, soldes détenus, transactions pending, notifications de solde et rapports hebdomadaires ne sont pas activés. La fiche OMNIA les signale comme indisponibles plutôt que d'afficher de faux soldes ou de fausses transactions.

Le guide ne collecte pas de numéros Mvola, de noms de titulaires ou de preuves de paiement dans le chat et ne donne aucune instruction de transfert. Les analyses de marché sont générales et pédagogiques ; elles ne sont pas des recommandations financières personnalisées.

### Variables d'environnement

| Variable | Rôle | Défaut |
|---|---|---|
| `GEMINI_API_KEY` | Clé Google Gemini, côté serveur. | aucune |
| `GEMINI_MODEL` | Modèle standard Gemini. | obligatoire |
| `GEMINI_MODEL_SIMPLE` | Modèle privilégié pour les demandes simples. | `gemini-3.5-flash-lite` |
| `GEMINI_MODEL_COMPLEX` | Modèle privilégié pour les analyses complexes. | `gemini-3.8-flash` |
| `GEMINI_FALLBACK_MODELS` | Modèles de secours séparés par des virgules. | modèles de secours du projet |
| `CMC_API_KEY` | Clé CoinMarketCap, utilisée côté serveur REST et MCP. | aucune |
| `CMC_API_PLAN` | Plan CMC réel ; conditionne notamment l'accès à l'historique et à CMC AI. | `basic` |
| `CMC_API_HOST` | Hôte REST HTTPS CoinMarketCap. | `https://pro-api.coinmarketcap.com` |
| `CMC_MCP_URL` | Endpoint MCP CoinMarketCap. | `https://mcp.coinmarketcap.com/mcp` |

## Ouvrir le prototype sans Python

Pour consulter le frontend en local :
1. Télécharger le dépôt avec **Code → Download ZIP**.
2. Décompresser le dossier.
3. Ouvrir `frontend/index.html`.

La navigation et la présentation sont visibles hors connexion, mais les cotations et la simulation de vente requièrent le backend hébergé. Les appels directs aux fournisseurs depuis `file://` dépendent des règles CORS et des limites des sources ; le mode démo reste disponible en cas d'échec.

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
- Aucun secret API n'est placé dans le frontend. La clé CoinMarketCap reste dans la variable serveur Sensitive `CMC_API_KEY`.
- Aucune clé privée, pièce d'identité ou donnée biométrique ne doit être enregistrée dans ce prototype.
- Avant tout service financier réel, il faudra examiner le cadre légal malgache et faire auditer les composants concernés par des professionnels compétents.


## Préproduction — liaison avec OMNIA Guide Core

La branche Git `preproduction` consomme OMNIA Guide Core via `POST /api/v1/context`, depuis le backend uniquement. Le Core transmet le profil OMNIA EXCHANGE, les connaissances produit locales et les procédures au statut `ready` dont les déclencheurs correspondent à la question. Les skills `review` ou `draft` ne sont jamais chargées.

Variables Vercel à portée **Preview / branche preproduction** :
- `OMNIA_CORE_ROUTING_ENABLED=true`
- `OMNIA_CORE_RUNTIME_URL` : URL stable du déploiement Vercel Core de préproduction.
- `OMNIA_CORE_RUNTIME_API_KEY` : Bearer secret serveur-à-serveur.
- `OMNIA_CORE_DEPLOYMENT_BYPASS_SECRET` : secret de bypass de la protection Vercel du Core.

Le contexte Core est injecté dans le prompt système de Gemini, sans transmettre la clé CMC, la clé Gemini ou les données FX au Core. Les appels CMC et FX, le streaming et le contenu de l'interface restent gérés par Exchange. Le Core ne fait qu'apporter ses instructions validées; il n'exécute aucun outil métier ni opération financière. Les compétences de trading ajoutées récemment restent en `review` jusqu'à validation.

La production conserve le chemin historique tant que ses variables Production ne sont pas activées séparément.


## Espace membre — carnets et demandes

L'espace Client distingue désormais deux carnets personnels :
- **Mes plateformes externes** : liens HTTPS vers des services comme Litepick ou Binance. OMNIA n'enregistre aucun mot de passe, identifiant, cookie ni clé API et ne se connecte pas à ces comptes.
- **Mes adresses de réception crypto** : adresses blockchain publiques, enregistrées par actif et par réseau. Elles peuvent être sélectionnées pour une demande d'achat.

Les adhérents dont le statut est activé par l'Administrateur peuvent transmettre une demande d'achat ou de vente. Les demandes sont examinées et suivies par l'Administrateur ; leur création ou leur approbation n'est pas une exécution de transaction, un paiement, un transfert ou une livraison d'actifs.

## Garde réelle des crypto-actifs

La garde de crypto-actifs par OMNIA reste **désactivée**. Aucun portefeuille de garde, aucune clé privée, aucune adresse de dépôt OMNIA et aucun solde détenu ne sont configurés. Les membres ne doivent envoyer aucun actif à OMNIA.

Avant toute ouverture, il faudra choisir et auditer une architecture de conservation (prestataire de garde spécialisé, MPC/HSM ou multisignature), la gouvernance des clés, le grand livre de soldes à double entrée, la surveillance et la réconciliation on-chain des dépôts/retraits, les contrôles de conformité et les procédures de gestion des incidents. Le cadre malgache applicable aux prestataires de services sur actifs virtuels et l'autorité de supervision compétente devront être validés avec un conseil juridique avant lancement.


## Diagnostic Resend Remote MCP

Le serveur MCP distant est hébergé par Resend à `https://mcp.resend.com/mcp`; il n'est pas déployé par OMNIA. Exchange ajoute une sonde Preview protégée qui authentifie une clé dédiée puis utilise le protocole MCP stateless `2026-07-28` pour appeler uniquement `tools/list`, sans exécuter les outils Resend. Configurer `RESEND_MCP_API_KEY` comme variable **Sensitive** dans Vercel Preview, puis consulter `GET /api/notifications/resend-mcp/status` et appeler `POST /api/notifications/resend-mcp/probe` avec `X-Omnia-Internal-Key`. Voir [docs/RESEND_MCP.md](docs/RESEND_MCP.md). La sonde ne connecte pas encore les outils Resend à OMNIA Guide.
