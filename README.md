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
- `GET /api/coingecko/status` — fournisseur de marché actif (CoinMarketCap ou CoinGecko), mode, forfait et profondeur historique, sans exposer de clé.
- `GET /api/market` — aperçu des six actifs mis en avant, servis par CoinMarketCap et convertis en MGA (repli CoinGecko).
- `GET /api/assets?page=1&per_page=100` — catalogue paginé des monnaies actives (CoinMarketCap, repli CoinGecko), cours inclus lorsqu'ils sont disponibles.
- `GET /api/assets?q=bitcoin` — recherche d'actifs par nom, symbole ou identifiant (CoinMarketCap, repli CoinGecko).
- `GET /api/history/{coin_id}?date=YYYY-MM-DD` — instantané historique quotidien en lecture seule (accepte aussi `DD-MM-YYYY`), CoinMarketCap puis repli CoinGecko.
- `GET /api/platform/profile` — fiche descriptive d'OMNIA (lecture seule).
- `GET /api/onchain/eth/weth` — instantané public du prix on-chain WETH sur Ethereum via DefiLlama, repli CoinGecko/GeckoTerminal, converti en MGA si le taux de référence est disponible.
- `GET /api/assistant/status` — état de configuration de l'assistant et du MCP CoinMarketCap, sans exposer de secrets.
- `POST /api/assistant/chat` — conversation Google Gemini Interactions API avec les serveurs MCP CoinMarketCap et CoinGecko.
- `GET /api/guide/status` — état du guide visiteur, sans exposer de secrets.
- `POST /api/guide/chat` — guide visiteur Gemini en streaming (FR/MG/EN), sans outil de marché.
- `GET /chat` — page dédiée du guide visiteur.
- `GET /api/news` — contenus éditoriaux d'exemple.
- `GET /docs` — documentation interactive de l'API.

## Données de marché

FastAPI interroge un fournisseur principal, **CoinMarketCap**, puis bascule automatiquement vers **CoinGecko** si CoinMarketCap refuse la clé, atteint son quota ou reste indisponible. Quatre sources publiques sont utilisées en lecture seule :

1. **CoinMarketCap Pro API** (`CMC_API_KEY`) : cours, variations, volumes, capitalisations, catalogue et historique quotidien.
2. **CoinGecko** : repli automatique pour les mêmes flux REST. Sans clé CoinMarketCap, CoinGecko reste l'unique fournisseur et le comportement précédent est conservé.
3. **DefiLlama** : prix on-chain WETH sans clé, avec repli CoinGecko/GeckoTerminal.
4. **Frankfurter** : taux de référence USD/MGA, en demandant en priorité le fournisseur BFM (Banky Foiben'i Madagasikara). Si le couple ou la source BFM est momentanément indisponible, l'API utilise le taux agrégé Frankfurter et signale le fournisseur effectivement employé.

La conversion d'affichage est : prix crypto USD × taux de référence USD/MGA = équivalence indicative en MGA. Ce résultat n'est ni un taux de change exécutable ni une offre d'achat ou de vente. CoinMarketCap ne fournit pas de conversion MGA : elle est toujours calculée à partir de Frankfurter.

Le backend met l'aperçu et les pages du catalogue en cache environ 90 secondes, les recherches environ 5 minutes et le taux USD/MGA environ 6 heures par instance. Côté CoinMarketCap, les listes paginées sont mises en cache 60 secondes et la table des identifiants 6 heures. Le cache Vercel/CDN complète ces caches. Les sources peuvent évoluer, limiter ou refuser les requêtes ; dans ce cas, l'API tente le repli CoinGecko puis, en dernier recours, renvoie une erreur de disponibilité que l'interface signale clairement.

## Fournisseur principal : CoinMarketCap Pro API

Le module `backend/cmc.py` centralise la configuration, les appels REST, la normalisation et le cache. Il reste **inactif tant que `CMC_API_KEY` est vide** : aucune requête CoinMarketCap n'est alors envoyée et toutes les routes conservent le chemin CoinGecko existant.

| Variable | Rôle | Défaut |
|---|---|---|
| `CMC_API_KEY` | Clé Pro CoinMarketCap, **Sensitive**, côté serveur uniquement. | aucune (module inactif) |
| `CMC_API_HOST` | Hôte de l'API ; doit être en HTTPS. | `https://pro-api.coinmarketcap.com` |
| `CMC_API_PLAN` | Forfait utilisé pour la profondeur historique. | `basic` |
| `CMC_MCP_URL` | Serveur MCP distant de l'assistant, utilisé seulement si la clé est présente. | `https://mcp.coinmarketcap.com/mcp` |

L'authentification passe par l'en-tête `X-CMC_PRO_API_KEY`, jamais par l'URL. Toutes les réponses REST sont normalisées : une cotation absente reste vide, aucune valeur n'est inventée, et la conversion MGA reste vide si le taux Frankfurter est indisponible.

| Route | Endpoint CoinMarketCap | Repli |
|---|---|---|
| `/api/market` | `GET /v3/cryptocurrency/quotes/latest` (IDs stables des six actifs) | CoinGecko `/coins/markets` |
| `/api/assets` (catalogue) | `GET /v3/cryptocurrency/listings/latest`, tri par capitalisation, plafond de 5 000 actifs | CoinGecko `/coins/list` + `/coins/markets` |
| `/api/assets?q=` | `GET /v1/cryptocurrency/map` en cache, puis `quotes/latest` pour les résultats | Recherche CoinGecko |
| `/api/history/{id}` | `GET /v3/cryptocurrency/quotes/historical`, intervalle `daily` | CoinGecko `/coins/{id}/history` |

Profondeur historique CoinMarketCap : **Basic 365 jours**, Builder 3 ans, Startup/Growth/Professional/Enterprise 5 ans. Une date au-delà de la fenêtre du forfait n'est pas envoyée à CoinMarketCap : la route bascule vers CoinGecko, qui applique sa propre limite (365 jours en Demo/public). Une date postérieure à hier en UTC est refusée avant tout appel.

`GET /api/coingecko/status` conserve son nom pour compatibilité mais décrit désormais le fournisseur actif : `provider`, `mode`, `plan`, `api_host`, `authentication_header`, `fallback_provider`, `history_limit_days`, `provider_order`, ainsi que des blocs `coinmarketcap` et `coingecko`. Aucune clé n'y est exposée.

## Authentification CoinGecko Demo et Pro (fournisseur de repli)

OMNIA sélectionne automatiquement le bon hôte et le bon en-tête en fonction de la variable configurée. Si les deux clés sont présentes, **Pro est prioritaire**.

| Plan | Variable Vercel Sensitive | API root | En-tête |
|---|---|---|---|
| Pro (abonnement payant) | `COINGECKO_PRO_API_KEY` | `https://pro-api.coingecko.com/api/v3` | `x-cg-pro-api-key` |
| Demo | `COINGECKO_DEMO_API_KEY` | `https://api.coingecko.com/api/v3` | `x-cg-demo-api-key` |

Pour configurer Pro : Vercel → Project → Settings → Environment Variables → ajouter `COINGECKO_PRO_API_KEY` comme variable **Sensitive** pour Preview et Production, puis redéployer. La clé Pro doit être générée dans le Developer Dashboard CoinGecko avec un forfait API payant. Une clé Demo ne peut pas être convertie en clé Pro en changeant simplement son nom : la clé, le domaine et l'en-tête doivent correspondre au type d'abonnement.

Les flux REST OMNIA de repli — marché, catalogue, historique et prix On-chain WETH — utilisent le même résolveur sécurisé et basculent ensemble vers Pro lorsque `COINGECKO_PRO_API_KEY` est présente. Sans clé Pro, la configuration Demo actuelle continue de fonctionner. Le endpoint `/api/coingecko/status` indique le fournisseur actif, le plan et le domaine, jamais la valeur de la clé.

**Sécurité :** utiliser l'en-tête recommandé, jamais le paramètre de clé dans l'URL. Ne jamais publier de clé dans le chat, les captures d'écran, le frontend, les journaux, GitHub ou les fichiers de configuration versionnés. Après une modification d'une variable Vercel, lancer un nouveau déploiement.

### Historique CoinGecko (API publique / Demo et Pro)

La section « Explorer le passé » utilise l’endpoint public `https://api.coingecko.com/api/v3/coins/{id}/history`. CoinGecko attend une date au format `DD-MM-YYYY` (ex. `02-12-2026`) et `localization=false` afin d’alléger la réponse. Le backend OMNIA reçoit la date du navigateur en ISO `YYYY-MM-DD`, puis la convertit au format attendu par CoinGecko.

Le fournisseur renvoie un instantané à **00:00 UTC** comprenant notamment l’identifiant, le nom, le symbole, les images, le prix, la capitalisation et le volume 24 h. Les valeurs peuvent être révisées pendant deux jours après la date concernée. Le dernier jour UTC complet devient disponible après **00:50 UTC le lendemain** ; le sélecteur de date limite donc la recherche à hier en UTC. Depuis le 28 août 2026, les objets `community_data` et `developer_data` ne sont plus renvoyés.

Une clé CoinGecko Demo est recommandée pour l’API publique. Dans Vercel → Project → Settings → Environment Variables, configurer `COINGECKO_DEMO_API_KEY`. Si aucune clé n’est présente, le backend tente l’appel public sans clé, sous réserve des règles et quotas de CoinGecko. La clé reste exclusivement côté serveur. D’après le guide CoinGecko mis à jour en avril 2026, le forfait Demo permet de consulter l’historique jusqu’à 365 jours en arrière ; les forfaits supérieurs donnent accès à une profondeur historique plus importante.

La conversion en MGA utilise le taux USD/MGA historique correspondant à la date demandée, lorsqu’il est disponible. Sinon, les valeurs en USD restent visibles sans conversion artificielle au taux du jour.



### Prix on-chain WETH sur Ethereum (DefiLlama, repli CoinGecko)

La rubrique « On-chain » interroge d’abord **DefiLlama**, sans clé :
`GET https://coins.llama.fi/prices/current/ethereum:0xc02aaa39b223fe8d0a0e5c4f27ead9083c756cc2`.
La réponse fournit un prix USD, un horodatage et un indice de confiance. DefiLlama ne fournit ni capitalisation ni volume pour ce jeton : ces champs restent vides, sans valeur inventée.

Si DefiLlama ne répond pas ou ne renvoie pas de prix exploitable, le backend utilise l’endpoint CoinGecko / GeckoTerminal :
`GET https://api.coingecko.com/api/v3/onchain/simple/networks/eth/token_price/{addresses}`.

OMNIA demande l’adresse du contrat Wrapped Ether sur Ethereum :
`0xc02aaa39b223fe8d0a0e5c4f27ead9083c756cc2`.
**WETH est Wrapped Ether (jeton ERC-20), et non l’actif natif ETH** ; l’interface le nomme explicitement pour éviter de confondre les deux.

Le repli CoinGecko fonctionne avec Demo ou Pro. Le résolveur sélectionne le domaine et l'en-tête adaptés : `api.coingecko.com` + `x-cg-demo-api-key` en Demo, ou `pro-api.coingecko.com` + `x-cg-pro-api-key` en Pro. Une clé Pro est prioritaire si elle est configurée. Sans aucune clé CoinGecko, DefiLlama suffit à afficher le prix ; si les deux sources échouent, la route renvoie une indisponibilité explicite.

Le backend demande les indicateurs facultatifs suivants :
- `include_market_cap=true` : capitalisation vérifiée si disponible ;
- `include_24hr_vol=true` : volume sur 24 heures ;
- `include_24hr_price_change=true` : variation de prix sur 24 heures ;
- `include_total_reserve_in_usd=true` : réserves agrégées des pools en USD ;
- `mcap_fdv_fallback=false` : ne remplace pas une capitalisation absente par la valorisation entièrement diluée (FDV).

La réponse comprend aussi le dernier cours USD et, lorsqu’il est fourni, l’horodatage de la dernière transaction. Les valeurs en MGA sont calculées uniquement si un taux USD/MGA de Frankfurter est disponible ; sinon les données restent visibles en USD.

CoinGecko/GeckoTerminal sélectionne automatiquement le pool jugé le plus pertinent pour le prix à partir de la liquidité et de l’activité. Le pool retenu peut évoluer. Une adresse qui n’est pas reconnue par GeckoTerminal peut être omise de la réponse. La capitalisation peut être absente si elle n’est pas vérifiée. Le backend OMNIA met la réponse en cache 10 secondes afin de maîtriser les appels Demo. Ces données sont des repères informatifs, pas des prix d’exécution.

**Configuration :** `COINGECKO_DEMO_API_KEY` ou `COINGECKO_PRO_API_KEY` est stockée comme variable Sensitive côté serveur Vercel pour Preview et Production. Le résolveur n'expose jamais leur valeur au navigateur. DefiLlama ne nécessite aucune clé.

### Fiche propre à OMNIA EXCHANGE

La section « OMNIA » utilise `GET /api/platform/profile` et décrit notre produit tel qu’il existe aujourd’hui : un portail malgache d’information et de consultation des marchés numériques, en lecture seule. Le pays est Madagascar et la devise de référence de l’interface est le MGA (ariary).

Les chiffres propres à une bourse de négociation ne sont pas inventés : OMNIA n’est pas présentée comme une plateforme de trading opérationnelle, ne passe aucun ordre, ne détient aucun actif et ne possède actuellement aucune paire de négociation. Son Trust Score CoinGecko et son rang sont donc indiqués « non évalués / non répertoriés », et son volume de transactions propre n’est pas applicable.

L'aperçu supérieur conserve six actifs mis en avant (BTC, ETH, USDT, SOL, BNB et ADA). Le tableau principal utilise le répertoire des monnaies actives du fournisseur courant : CoinMarketCap `listings/latest` (et la table `map` pour la recherche) lorsque `CMC_API_KEY` est présente, sinon CoinGecko `/coins/list` et `/coins/markets`. `per_page` est limité à 250 ; OMNIA demande 100 lignes par défaut. Le répertoire des identifiants est rafraîchi toutes les six heures en mémoire serveur. Le paramètre `q` interroge le catalogue du fournisseur courant pour retrouver un actif qui n'est pas sur la page courante. Le convertisseur et le sélecteur d'instantané historique se synchronisent avec la page ou les résultats de recherche courants. Les nouvelles monnaies apparaissent après leur inscription dans la liste officielle, sans ajout manuel dans le code. Une monnaie sans cours reste visible avec des valeurs « — », jamais avec un prix inventé. La couverture correspond aux monnaies actives référencées par le fournisseur courant; elle ne garantit pas chaque contrat ou pool DEX non référencé. Les volumes sont ceux des marchés mondiaux agrégés par le fournisseur, pas des transactions effectuées sur OMNIA.

L’ancien prototype affichait une fiche Binance dans cette zone. Elle a été remplacée afin d’éviter de confondre les caractéristiques d’un exchange tiers avec celles d’OMNIA. L’endpoint CoinGecko `/exchanges/{id}` pourra servir ultérieurement à une rubrique distincte consacrée à l’analyse comparative des plateformes, clairement séparée de notre fiche institutionnelle.

### Variables de clés CoinGecko

- `COINGECKO_PRO_API_KEY` : facultative, clé issue d'un forfait API CoinGecko payant. Prioritaire lorsqu'elle est configurée.
- `COINGECKO_DEMO_API_KEY` : clé du forfait Demo, utilisée en l'absence de clé Pro.

Ces deux variables doivent être de type Sensitive et être ajoutées uniquement côté serveur Vercel. Le nom de la variable ne change pas le type de clé : une clé Demo ne fonctionne pas avec le domaine Pro. La clé doit rester dans les variables d'environnement côté serveur. **Ne jamais la mettre dans `frontend/`, dans GitHub, dans le HTML ou dans JavaScript.** Redéployer après avoir ajouté ou modifié la variable.

Sources :
- CoinMarketCap API : https://coinmarketcap.com/api/documentation/v1/
- CoinGecko API : https://www.coingecko.com/en/api
- DefiLlama Coins API : https://coins.llama.fi/
- Frankfurter API : https://frankfurter.dev/
- Fournisseur BFM dans Frankfurter : https://frankfurter.dev/providers/


## Assistant conversationnel Google Gemini

L'assistant est servi par FastAPI sur `POST /api/assistant/chat` et utilise l'API Interactions de Google Gemini en streaming (Server-Sent Events). Le modèle par défaut est `gemini-3.8-flash`, configurable via `GEMINI_MODEL`. La clé créée dans Google AI Studio est lue uniquement côté serveur depuis `GEMINI_API_KEY` ; elle ne doit jamais apparaître dans le frontend, les journaux ou le dépôt GitHub.

Les serveurs MCP distants suivants sont déclarés :
- **CoinMarketCap MCP** : `https://mcp.coinmarketcap.com/mcp`, ajouté en priorité uniquement lorsque `CMC_API_KEY` est configurée. La clé est transmise par l'en-tête `X-CMC-MCP-API-KEY` ; le schéma `mcp_server` de l'API Interactions Gemini accepte explicitement un objet `headers`, donc aucun connecteur local n'est nécessaire.
- CoinGecko Docs MCP : `https://docs.coingecko.com/mcp` pour rechercher des références techniques, et non des prix en direct.
- CoinGecko API MCP public : `https://mcp.api.coingecko.com/mcp` pour consulter les données de marché et on-chain, conservé en complément ou en repli. Cette bêta publique peut appliquer des quotas partagés.

Sans `CMC_API_KEY`, le serveur CoinMarketCap n'est pas déclaré et l'assistant conserve exactement les outils CoinGecko existants. L'API Interactions de Gemini prend en charge les serveurs MCP distants. OMNIA ne déclare aucun outil d'exécution d'ordre, de dépôt, de retrait ou de transfert. L'assistant reste informatif et pédagogique : il ne recommande pas d'acheter, de vendre ou de conserver un actif et ne prédit pas les prix. `GET /api/assistant/status` indique le fournisseur de marché principal et l'état du MCP CoinMarketCap, jamais la clé.

### Source complémentaire optionnelle : FinancialData.Net

Le dépôt `fdnpy` expose des méthodes Python pour les symboles crypto, les informations d'actifs, les cotations, les historiques journaliers et les prix à la minute. OMNIA n'installe pas ce SDK synchrone : le connecteur passe par le serveur MCP officiel FinancialData.Net.

L'ajout est désactivé par défaut et exige deux variables Vercel **Sensitive** :
- `FINANCIALDATA_MCP_URL` — URL fournie par FinancialData.Net sous la forme `https://financialdata.net/mcp?key=...`. La clé du fournisseur reste dans cette variable serveur; ne jamais la placer dans le frontend ou dans GitHub.
- `FINANCIALDATA_PUBLIC_DISPLAY_ALLOWED=true` — garde-fou à activer uniquement après confirmation par le responsable du compte que le contrat applicable autorise l'affichage externe et la redistribution des données sur OMNIA.

Le serveur MCP FinancialData.Net est annoncé comme réservé aux abonnements Professional et Enterprise. La page tarifaire actuelle distingue aussi l'usage commercial interne de l'usage externe et de la redistribution : l'Enterprise est le plan qui mentionne explicitement « External Commercial Use » et « Data Display & Redistribution ». Vérifier les conditions contractuelles et les droits applicables avant toute activation. Sources : https://www.financialdata.net/mcp-server et https://www.financialdata.net/pricing.

**Flux de données :** lorsqu'il est activé, l'URL MCP complète est transmise à Google Gemini dans la configuration de l'outil afin que Google puisse joindre le serveur distant. N'activer cette intégration que si le responsable du compte autorise ce partage et a vérifié les conditions du fournisseur. Le statut de l'assistant n'expose jamais l'URL ni la clé.

Variables Vercel :
- `GEMINI_API_KEY` — obligatoire, type Sensitive, Production et Preview.
- `GEMINI_MODEL` — facultative, par défaut `gemini-3.8-flash`.
- `CMC_API_KEY` — facultative, type Sensitive ; active le MCP CoinMarketCap et le fournisseur de marché prioritaire.
- `CMC_MCP_URL` — facultative, URL du serveur MCP CoinMarketCap.
- `COINGECKO_DOCS_MCP_URL` — facultative, URL Docs MCP.
- `COINGECKO_API_MCP_URL` — facultative, URL API MCP.
- `FINANCIALDATA_MCP_URL` et `FINANCIALDATA_PUBLIC_DISPLAY_ALLOWED` — facultatives, sous réserve des droits d'affichage.

Les appels Interactions utilisent `store: false` : les interactions ne sont pas conservées pour récupération ultérieure par OMNIA. Les derniers messages restent dans la mémoire de la page et sont renvoyés comme contexte textuel à chaque requête. Recharger la page efface cet historique local. Le backend limite la taille des messages et applique un contrôle de fréquence best-effort par instance ; ce dernier ne remplace pas une limite globale au niveau du pare-feu/edge pour une exposition publique importante.

Référentiel de développement : [docs/COINGECKO_AGENT_CONTEXT.md](docs/COINGECKO_AGENT_CONTEXT.md). Il complète le [CoinGecko Agent SKILL](https://github.com/coingecko/skills) et les documents officiels, sans les remplacer.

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
- Aucun secret API n'est placé dans le frontend. Les clés CoinMarketCap et CoinGecko restent dans des variables serveur Sensitive (`CMC_API_KEY`, `COINGECKO_PRO_API_KEY` ou `COINGECKO_DEMO_API_KEY`).
- Aucune clé privée, pièce d'identité ou donnée biométrique ne doit être enregistrée dans ce prototype.
- Avant tout service financier réel, il faudra examiner le cadre légal malgache et faire auditer les composants concernés par des professionnels compétents.
