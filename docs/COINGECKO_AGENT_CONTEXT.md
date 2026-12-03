# Référentiel de l'agent CoinGecko pour OMNIA

Ce document est le contexte technique interne d'OMNIA EXCHANGE. Il synthétise les règles de travail utiles du [CoinGecko Agent SKILL](https://github.com/coingecko/skills) sans remplacer la documentation officielle, qui reste la référence lorsque les endpoints, paramètres ou quotas changent.

## Sources et serveurs MCP

- Documentation CoinGecko (recherche documentaire uniquement) : https://docs.coingecko.com/mcp
- CoinGecko API MCP public (données de marché, bêta publique sans clé dédiée) : https://mcp.api.coingecko.com/mcp
- Documentation index : https://docs.coingecko.com/llms.txt
- Guide Agent SKILL : https://github.com/coingecko/skills
- Documentation d'API : https://docs.coingecko.com/

Le serveur Docs MCP aide à retrouver les endpoints, paramètres, guides et limites. Il ne fournit pas de cotations en temps réel. Le serveur API MCP interroge les données publiques ; sa bêta gratuite peut appliquer des limites partagées et variables. Ne pas la confondre avec la clé Demo REST configurée pour les routes FastAPI d'OMNIA.

## Authentification REST Demo et Pro

La configuration partagée `backend/coingecko.py` sélectionne le plan et adapte automatiquement l'hôte et l'en-tête :

| Plan | Variable serveur Sensitive | Base URL | En-tête |
|---|---|---|---|
| Pro | `COINGECKO_PRO_API_KEY` | `https://pro-api.coingecko.com/api/v3` | `x-cg-pro-api-key` |
| Demo | `COINGECKO_DEMO_API_KEY` | `https://api.coingecko.com/api/v3` | `x-cg-demo-api-key` |

La clé Pro est prioritaire lorsqu'elle est présente. Sinon, OMNIA continue d'utiliser la clé Demo. Une clé Demo n'est pas une clé Pro et ne fonctionne pas simplement en changeant le nom de la variable. Une clé Pro nécessite le forfait payant approprié et doit être générée depuis le Developer Dashboard CoinGecko.

Les routes marché, historique et WETH utilisent le même résolveur. `GET /api/coingecko/status` affiche le plan et l'hôte sélectionnés sans jamais révéler le secret.

La clé ne doit jamais apparaître dans le navigateur, le HTML, JavaScript, les journaux, les commits ou une réponse API. Le client navigateur appelle exclusivement les routes FastAPI d'OMNIA. Ne pas réintroduire l'ancien nom `COIN_GECKO_DEMO_API`.

## Flux de données utilisés par OMNIA

1. Marché agrégé : `/coins/markets` pour les cours USD, variations, capitalisations, volumes et extrêmes des six actifs suivis (BTC, ETH, USDT, SOL, BNB et ADA).
2. Historique : `/coins/{id}/history`. Le navigateur envoie une date ISO `YYYY-MM-DD`, que le backend convertit au format CoinGecko `DD-MM-YYYY`. Le point de données est un instantané quotidien UTC, pas un flux tick par tick.
3. On-chain : `/onchain/simple/networks/{network}/token_price/{addresses}`. Le prototype affiche WETH Ethereum en distinguant explicitement Wrapped Ether (ERC-20) de l'ETH natif.
4. Conversion : les montants USD sont convertis en MGA uniquement lorsqu'un taux de référence daté est disponible. Afficher le fournisseur et la date de ce taux.

## Règles obligatoires de l'agent

- Interroger une source live pour une donnée présentée comme actuelle.
- Indiquer le fournisseur, la date et l'heure lorsque l'API les renvoie.
- Ne jamais inventer prix, volumes, capitalisations, dates, classements, pools, réserves ou citations.
- Si la source est absente, limitée, en erreur ou hors quota, annoncer explicitement l'indisponibilité.
- Distinguer les volumes mondiaux agrégés de l'activité propre d'OMNIA : la plateforme n'exécute aucun ordre.
- Distinguer les prix USD, leurs équivalents indicatifs MGA et un cours de change exécutable.
- Respecter les différences entre endpoints, plans, formats de date, unités et fuseaux horaires.
- Pour toute évolution d'intégration, vérifier d'abord la documentation officielle à jour et ne pas supposer qu'un endpoint est accessible avec Demo.
- Limiter les outils de l'assistant aux opérations en lecture seule. Aucun portefeuille, ordre, dépôt, retrait, transaction, signature ou garde d'actifs.
- L'assistant explique les concepts et les données de manière pédagogique ; il ne donne pas de recommandation personnalisée d'achat, de vente ou de conservation, ni de prévision de prix.

## Architecture applicative

- FastAPI conserve les clés fournisseur et relaie les requêtes Gemini et les consultations CoinGecko côté serveur.
- L'assistant utilise directement Gemini Interactions API avec le modèle `gemini-4-carbon` par défaut.
- Chaque requête de génération envoie explicitement `store: false` : aucun objet Interaction n'est enregistré dans le stockage serveur de cette API.
- Le navigateur conserve les étapes complètes (`user_input`, `thought`, `function_call`, `function_result`, `model_output`) dans la mémoire JavaScript de la page, puis renvoie cet historique à chaque nouveau tour. Un rechargement efface cet historique.
- OMNIA n'enregistre pas les conversations dans une base de données ou un stockage de session. Les messages sont cependant transmis à Google pour générer les réponses ; `store: false` désactive la persistance côté API Interactions, et non la transmission au fournisseur.
- Les secrets sont configurés dans Vercel comme variables Secret, jamais dans le dépôt ou le frontend.

## Modèle API et configuration

Le modèle par défaut est `gemini-4-carbon`, compatible avec les interactions stateless. La variable `GEMINI_MODEL` peut définir un autre identifiant de modèle autorisé pour le projet. Chaque appel réitère le prompt système, les déclarations de fonctions, l'historique complet et `store: false`.

La variable obligatoire est `GEMINI_API_KEY`, créée dans Google AI Studio. Elle doit être ajoutée comme variable Secret dans Vercel, uniquement côté serveur. Elle ne doit jamais être demandée dans le chat, exposée à l'interface ou commitée dans GitHub.

Les fonctions de données déclarées sont limitées à :
- `get_market_overview` — indicateurs publics des six actifs mis en avant.
- `search_crypto_assets` — recherche d'actifs et consultation de leurs indicateurs.
- `get_historical_snapshot` — instantané historique d'un actif.
- `get_weth_onchain_snapshot` — instantané public WETH sur Ethereum.

Ces fonctions utilisent uniquement des requêtes HTTP GET vers les API CoinGecko et Frankfurter. Le modèle ne dispose d'aucune fonction d'écriture ou d'action financière. Les routes REST du site et les fonctions de l'assistant ne réalisent aucun ordre, achat, vente, dépôt, retrait, signature ou transfert.

Variables Vercel relatives à l'assistant :
- `GEMINI_API_KEY` — secret obligatoire.
- `GEMINI_MODEL` — facultative, valeur par défaut `gemini-4-carbon`.

Les variables CoinGecko existantes restent indépendantes : `COINGECKO_PRO_API_KEY` (prioritaire) et `COINGECKO_DEMO_API_KEY). Le backend choisit automatiquement le domaine et l'en-tête correspondants. Le modèle ne reçoit jamais la valeur des secrets.

La version sans stockage ne connecte ni Antigravity géré ni serveur MCP distant. L'assistant peut expliquer les notions CoinGecko générales, mais ne prétend pas faire une recherche documentaire en direct, car aucun outil de documentation n'est connecté.

## Configuration Antigravity locale et déploiement Vercel

Le bloc local `agent_servers` qui contient `agy_acp_server.exe` configure un processus Antigravity ACP démarré sur l'ordinateur par un éditeur compatible. Il dépend d'un exécutable Windows et d'une session locale ; Vercel ne peut pas exécuter ce chemin. Cette configuration locale n'est pas utilisée par OMNIA EXCHANGE en production : le backend communique directement avec Gemini Interactions API.

Les erreurs réseau transitoires HTTP 502/503/504 font l'objet d'une unique nouvelle tentative courte. Les erreurs de quota, d'autorisation et de données non disponibles sont signalées explicitement.
