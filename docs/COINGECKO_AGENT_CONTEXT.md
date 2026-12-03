# Référentiel des fournisseurs de données de l'agent OMNIA

Ce document est le contexte technique interne d'OMNIA EXCHANGE. Il décrit l'ordre des fournisseurs de données, les règles d'authentification et les points d'intégration utilisés par les routes FastAPI et l'assistant Gemini. Il complète le [CoinGecko Agent SKILL](https://github.com/coingecko/skills) et les documentations officielles, sans les remplacer.

## Ordre de priorité des fournisseurs

1. **CoinMarketCap Pro API** pour le marché, le catalogue et l'historique, lorsque `CMC_API_KEY` est configurée.
2. **CoinGecko REST** en repli automatique pour les mêmes flux. C'est l'unique fournisseur lorsque `CMC_API_KEY` est absente : le comportement antérieur reste inchangé.
3. **DefiLlama** pour le prix on-chain WETH, sans clé.
4. **CoinGecko Onchain / GeckoTerminal** en repli pour WETH.
5. **Frankfurter** pour le taux de référence USD/MGA. CoinMarketCap ne fournit pas de MGA.

Un repli ne doit jamais masquer une indisponibilité : la réponse indique le fournisseur réellement utilisé (`provider`, `provider_mode`, `fallback_provider`).

## CoinMarketCap Pro API

Configuration centralisée dans `backend/cmc.py` :

| Variable | Rôle | Défaut |
|---|---|---|
| `CMC_API_KEY` | Clé Pro, variable serveur Sensitive. Sans elle, le module est inactif. | aucune |
| `CMC_API_HOST` | Hôte HTTPS de l'API. | `https://pro-api.coinmarketcap.com` |
| `CMC_API_PLAN` | Forfait utilisé pour la fenêtre historique. | `basic` |
| `CMC_MCP_URL` | Serveur MCP distant de l'assistant. | `https://mcp.coinmarketcap.com/mcp` |

Toutes les requêtes REST portent l'en-tête `X-CMC_PRO_API_KEY`. La clé ne doit jamais être placée dans une URL, le frontend, les journaux, les commits ou une réponse API.

Endpoints utilisés :

| Usage OMNIA | Endpoint | Remarques |
|---|---|---|
| Prix des six actifs | `GET /v3/cryptocurrency/quotes/latest` | IDs stables : BTC 1, ETH 1027, USDT 825, SOL 5426, BNB 1839, ADA 2010. `convert=USD`, `skip_invalid=true`. |
| Catalogue paginé | `GET /v3/cryptocurrency/listings/latest` | `sort=market_cap`, plafond OMNIA de 5 000 actifs. Cache 60 s. |
| Recherche | `GET /v1/cryptocurrency/map` | Table complète `listing_status=active`, cache 6 h, filtrage local classé exact > préfixe > contenu, puis `quotes/latest` pour les résultats. |
| Historique | `GET /v3/cryptocurrency/quotes/historical` | `interval=daily`, `convert=USD`, fenêtre UTC d'une journée. |

Profondeur historique : **Basic 365 jours**, Builder 3 ans, Startup/Growth/Professional/Enterprise 5 ans. Une date hors fenêtre n'est pas envoyée à CoinMarketCap : la route bascule vers CoinGecko, qui applique ensuite sa propre limite (365 jours en Demo/public). Une date future ou le jour UTC courant est refusée avant tout appel.

Normalisation : une cotation absente reste vide (`price_usd = null`), aucune valeur n'est inventée, `high_24h` et `low_24h` ne sont pas fournis par ces endpoints et restent nuls. La conversion MGA n'est calculée que si Frankfurter renvoie un taux positif ; sinon les montants restent en USD.

`GET /api/coingecko/status` conserve son nom pour compatibilité mais expose le fournisseur actif : `provider`, `active_provider`, `mode`, `plan`, `api_host`, `authentication_header`, `fallback_provider`, `history_limit_days`, `provider_order`, plus les blocs `coinmarketcap` et `coingecko`. Aucune clé n'est renvoyée.

## Authentification CoinGecko REST Demo et Pro (repli)

`backend/coingecko.py` sélectionne le plan et adapte l'hôte et l'en-tête :

| Plan | Variable serveur Sensitive | Base URL | En-tête |
|---|---|---|---|
| Pro | `COINGECKO_PRO_API_KEY` | `https://pro-api.coingecko.com/api/v3` | `x-cg-pro-api-key` |
| Demo | `COINGECKO_DEMO_API_KEY` | `https://api.coingecko.com/api/v3` | `x-cg-demo-api-key` |

La clé Pro est prioritaire. Une clé Demo n'est pas une clé Pro et ne fonctionne pas en changeant le nom de la variable. La clé ne doit jamais apparaître dans le navigateur, les journaux ou le dépôt. Ne pas réintroduire l'ancien nom `COIN_GECKO_DEMO_API`.

CoinGecko reste le repli pour `/api/market`, `/api/assets`, `/api/history` et `/api/onchain/eth/weth`. Sans clé, les endpoints publics sont tentés sous réserve des quotas.

## On-chain WETH

- Primaire : `GET https://coins.llama.fi/prices/current/ethereum:0xc02aaa39b223fe8d0a0e5c4f27ead9083c756cc2`. DefiLlama renvoie un prix, un horodatage et une confiance. Il ne fournit ni capitalisation ni volume : ces champs restent nuls.
- Repli : `GET {CoinGecko}/onchain/simple/networks/eth/token_price/{addresses}` avec les indicateurs de marché facultatifs.
- WETH est Wrapped Ether (ERC-20), distinct de l'ETH natif.
- Cache serveur 10 secondes. Les données restent des repères informatifs, jamais des prix d'exécution.

## Sources et serveurs MCP

- CoinMarketCap MCP : `https://mcp.coinmarketcap.com/mcp`, en-tête `X-CMC-MCP-API-KEY`. Déclaré seulement si `CMC_API_KEY` est présente. Le schéma `mcp_server` de l'API Interactions Gemini accepte `type`, `name`, `url`, `headers` et `allowed_tools` : aucun client MCP local n'est requis.
- Documentation CoinGecko : https://docs.coingecko.com/mcp (recherche documentaire uniquement).
- CoinGecko API MCP public : https://mcp.api.coingecko.com/mcp (données de marché, bêta publique soumise à quotas).
- Documentation index : https://docs.coingecko.com/llms.txt
- Guide Agent SKILL : https://github.com/coingecko/skills
- Documentation d'API : https://docs.coingecko.com/

Le serveur Docs MCP ne fournit pas de cotations en temps réel. Le serveur API MCP et le serveur CoinMarketCap sont distincts des clés REST configurées pour les routes FastAPI. Sans `CMC_API_KEY`, l'assistant conserve exactement les deux serveurs CoinGecko.

## Flux de données utilisés par OMNIA

1. Marché agrégé : CoinMarketCap `quotes/latest` pour les six actifs suivis, avec repli CoinGecko `/coins/markets`.
2. Catalogue : CoinMarketCap `listings/latest` et `map`, avec repli CoinGecko `/coins/list` + `/coins/markets`.
3. Historique : CoinMarketCap `quotes/historical` (intervalle daily), avec repli CoinGecko `/coins/{id}/history` au format `DD-MM-YYYY`. Le point de données est un instantané quotidien UTC, pas un flux tick par tick.
4. On-chain : DefiLlama `prices/current`, avec repli CoinGecko Onchain.
5. Conversion : les montants USD sont convertis en MGA uniquement lorsqu'un taux de référence daté Frankfurter est disponible. Afficher le fournisseur et la date de ce taux.

## Règles obligatoires de l'agent

- Interroger une source live pour une donnée présentée comme actuelle.
- Indiquer le fournisseur, la date et l'heure lorsque l'API les renvoie. Ne pas attribuer à CoinGecko une valeur servie par CoinMarketCap, ni l'inverse.
- Ne jamais inventer prix, volumes, capitalisations, dates, classements, pools, réserves ou citations.
- Si la source principale est absente, limitée, en erreur ou hors quota, utiliser le repli documenté puis annoncer explicitement une indisponibilité si les deux échouent.
- Distinguer les volumes mondiaux agrégés de l'activité propre d'OMNIA : la plateforme n'exécute aucun ordre.
- Distinguer les prix USD, leurs équivalents indicatifs MGA et un cours de change exécutable.
- Respecter les différences entre endpoints, plans, formats de date, unités et fuseaux horaires.
- Pour toute évolution d'intégration, vérifier d'abord la documentation officielle à jour et ne pas supposer qu'un endpoint est accessible avec le forfait courant.
- Limiter les outils de l'assistant aux opérations en lecture seule. Aucun portefeuille, ordre, dépôt, retrait, transaction, signature ou garde d'actifs.
- L'assistant explique les concepts et les données de manière pédagogique ; il ne donne pas de recommandation personnalisée d'achat, de vente ou de conservation, ni de prévision de prix.
- Ne jamais révéler une clé API, un en-tête d'authentification ou un secret serveur.

## Architecture applicative

- FastAPI conserve les clés et relaie les requêtes côté serveur.
- Google Gemini Interactions API est le moteur conversationnel ; les réponses sont transmises en streaming et `store: false` est demandé.
- CoinMarketCap MCP apporte les données de marché principales, quand la clé est configurée.
- CoinGecko Docs MCP apporte la référence technique ; CoinGecko API MCP complète ou sert de repli.
- L'interface ne conserve pas l'historique de conversation après rechargement ; la mémoire envoyée pour un tour reste limitée aux derniers échanges.
- Les secrets sont configurés dans Vercel comme variables Sensitive, jamais dans le dépôt.

## Modèle API et configuration

Le modèle par défaut est `gemini-3.8-flash`, via l'API Interactions de Google AI Studio. Les variables suivantes peuvent être adaptées côté Vercel :

- `GEMINI_MODEL` : identifiant du modèle API, par défaut `gemini-3.8-flash`.
- `CMC_API_KEY` : clé Pro CoinMarketCap (Sensitive), active le fournisseur principal et le MCP associé.
- `CMC_API_HOST`, `CMC_API_PLAN`, `CMC_MCP_URL` : hôte, forfait et URL MCP CoinMarketCap.
- `COINGECKO_DOCS_MCP_URL` : URL du serveur Docs MCP.
- `COINGECKO_API_MCP_URL` : URL du serveur API MCP.

La variable secrète obligatoire pour activer l'assistant est `GEMINI_API_KEY`, créée dans Google AI Studio. Elle doit être ajoutée comme variable Sensitive dans Vercel, uniquement côté serveur, et ne doit jamais être demandée dans le chat, exposée à l'interface ou commitée dans GitHub.
