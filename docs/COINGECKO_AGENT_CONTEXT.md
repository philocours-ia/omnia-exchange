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

- FastAPI conserve les clés et relaie les requêtes côté serveur.
- OpenAI Responses API est le moteur conversationnel ; les réponses sont transmises en streaming et `store: false` est demandé.
- CoinGecko Docs MCP apporte la référence technique.
- CoinGecko API MCP apporte des consultations publiques de données, soumis à ses propres quotas.
- L'interface ne conserve pas l'historique de conversation après rechargement ; la mémoire envoyée pour un tour reste limitée aux derniers échanges.
- Les secrets sont configurés dans Vercel comme variables Sensitive, jamais dans le dépôt.

## Modèle API et configuration

Le modèle par défaut est `gpt-6-luna`, via l'API Responses. Les variables non secrètes suivantes peuvent être adaptées côté Vercel :

- `OPENAI_MODEL` : identifiant du modèle API, par défaut `gpt-6-luna`.
- `OPENAI_REASONING_EFFORT` : effort de raisonnement, par défaut `medium`.
- `OPENAI_SERVICE_TIER` : niveau de service API, par défaut `default`.
- `COINGECKO_DOCS_MCP_URL` : URL du serveur Docs MCP.
- `COINGECKO_API_MCP_URL` : URL du serveur API MCP.

La variable secrète obligatoire pour activer l'assistant est `OPENAI_API_KEY`. Elle doit exister uniquement côté serveur Vercel et ne doit jamais être demandée dans le chat ou exposée à l'interface.
