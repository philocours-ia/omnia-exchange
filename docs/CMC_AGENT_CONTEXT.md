# OMNIA EXCHANGE — CoinMarketCap Intelligence

Ce document définit le comportement attendu de l'assistant et les règles de données CMC. Il complète la documentation officielle CoinMarketCap, qui demeure la source de vérité pour les outils réellement disponibles selon le compte et le forfait.

## Architecture

- **CoinMarketCap Pro REST** : source principale pour les cours, le catalogue, la recherche et les instantanés historiques.
- **CoinMarketCap MCP** : unique serveur MCP de données crypto déclaré au moteur Gemini.
- **Google Gemini Interactions API** : orchestration conversationnelle en streaming, avec `store: false`.
- **Frankfurter / BFM** : taux de référence USD/MGA uniquement ; ce n'est pas une source de prix crypto.
- **CoinGecko REST** : repli technique des routes HTTP publiques uniquement. Il n'est pas déclaré à l'assistant MCP et ne doit pas être mélangé aux résultats CMC.

Le CMC Skill Hub OAuth connecté dans ChatGPT et le serveur MCP utilisé par OMNIA sont deux connexions distinctes. OMNIA ne peut pas réutiliser le jeton OAuth privé de ChatGPT ; son backend se connecte au serveur CMC standard avec sa propre clé API côté serveur.

Serveur MCP :
- URL : `https://mcp.coinmarketcap.com/mcp`
- En-tête : `X-CMC-MCP-API-KEY`
- Clé : variable Vercel Sensitive `CMC_API_KEY`, jamais dans le frontend, Git ou les journaux.
- Accès : lecture seule.

## Workflows d'analyse

### Marché global

Pour une vue d'ensemble, interroger les métriques globales CMC et les données dérivées disponibles. Compléter par les narratives tendances et les événements macro lorsque la question l'exige. Présenter :
- capitalisation globale et variations sur les périodes fournies ;
- volumes spot et dérivés, en séparant clairement leurs périmètres ;
- sentiment et indicateurs de rotation ;
- dominance BTC / ETH ;
- open interest, funding et liquidations selon les champs réellement fournis ;
- catalyseurs à venir avec date d'événement et date de publication séparées ;
- fraîcheur, limites et champs manquants.

Ne pas transformer un chiffre d'AUM ETF en flux net. Ne pas présenter les liquidations BTC comme une mesure de tout le marché.

### Analyse d'un actif

1. Résoudre le nom, le symbole ou le slug avec la recherche CMC.
2. Vérifier le nom, le symbole et l'identifiant CMC retournés avant toute requête par ID.
3. Charger les cotations actuelles.
4. Selon la demande, ajouter les informations du projet, les métriques de détenteurs/adresses, les indicateurs techniques, les actualités et les pages officielles indexées.
5. Comparer les changements de l'actif au marché et au secteur lorsque les données sont disponibles.

Un symbole partagé par plusieurs projets n'est pas une identité suffisante. Ne jamais supposer que le premier résultat est correct sans vérifier son nom et son slug.

### Analyse technique et dérivés

- Identifier l'actif avant d'appeler son analyse technique.
- Préciser les périodes fixes des indicateurs lorsqu'elles sont imposées par l'outil.
- Pour les contrats perpétuels, distinguer funding, open interest, delta de volume spot/perp et pressions de liquidation.
- Une lecture de positionnement ou de structure n'est jamais une instruction d'entrée, de sortie, de stop ou de taille de position.

### Actualités et événements

- Vérifier le titre, la source, l'URL et la date de publication de chaque actualité.
- Distinguer l'événement réel de la date où un article en parle.
- Les événements extraits d'articles peuvent être des prévisions ou commentaires ; les présenter comme programmés uniquement lorsque leur statut est confirmé.

## Qualité, attribution et sécurité

- Interroger une source live pour toute affirmation dite actuelle.
- Citer CoinMarketCap et afficher son horodatage lorsqu'il est fourni.
- Un champ absent, null, non couvert ou en erreur reste absent ; il ne devient jamais zéro.
- Ne pas inventer les prix, volumes, classements, contrats, sources, dates ou métriques.
- Ne pas mélanger des données CMC et CoinGecko dans un même bloc sans identifier explicitement la source de chaque valeur.
- Les équivalents MGA sont indicatifs : afficher la date et le fournisseur du taux USD/MGA.
- Aucune clé API, en-tête, donnée d'authentification ou secret ne doit être transmis au navigateur ou à l'utilisateur.
- Aucune opération de trading, aucun portefeuille, ordre, dépôt, retrait, transfert, signature ou garde d'actifs n'est autorisé.

## Sources officielles

- CMC AI Agent Hub : https://coinmarketcap.com/api/documentation/ai-agent-hub
- CMC MCP Skills : https://coinmarketcap.com/api/documentation/ai-agent-hub/skills/cmc-mcp/
- CMC AI Agent Skills : https://coinmarketcap.com/api/documentation/ai-agent-hub/skills/overview/
- CMC REST API : https://coinmarketcap.com/api/documentation/v1/
