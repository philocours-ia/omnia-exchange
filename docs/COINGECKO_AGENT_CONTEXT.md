# Référentiel des données de marché OMNIA EXCHANGE

Ce document décrit l'architecture active de consultation des données. Il remplace les anciens essais MCP : l'assistant de marché utilise désormais des fonctions REST côté serveur, sans connexion à FinancialData.Net ni serveur MCP distant.

## Sources actives

- **CoinGecko API REST** : liste d'actifs, recherche, cours, capitalisations, volumes, historiques quotidiens et données on-chain.
- **Frankfurter** : taux de référence USD/MGA. OMNIA demande prioritairement le fournisseur BFM; si ce taux n'est pas disponible, le taux agrégé Frankfurter peut servir de repli.
- **GeckoTerminal API V2** : recherche des pools DEX publiques et séries OHLCV par pool, réseau et période.

Les cours USD sont convertis en MGA uniquement lorsqu'un taux de référence valide est disponible. Cette conversion est informative et n'est pas un prix d'exécution.

## Catalogue CoinGecko

- `GET /coins/list` fournit la liste légère des identifiants actifs. Elle est dédupliquée, validée et mise en cache six heures.
- `GET /coins/markets` fournit les cotations et indicateurs par page.
- `GET /search` retrouve un actif par nom, symbole ou identifiant.
- `GET /api/assets?sort=ranked` affiche les résultats du endpoint de marché classés par capitalisation.
- `GET /api/assets?sort=name` affiche la liste complète CoinGecko par ordre alphabétique.
- La taille d'une page OMNIA est comprise entre 1 et 250 lignes.
- Les nouvelles inscriptions deviennent visibles après leur indexation chez CoinGecko. Le catalogue ne prétend pas couvrir tous les contrats et pools DEX existants.

Les cours sont affichés uniquement lorsque leur horodatage est présent et ne dépasse pas une heure. Les cours anciens ou non horodatés restent dans le catalogue, mais leurs valeurs de prix sont neutralisées et leur état est signalé. Aucun chiffre absent n'est remplacé par zéro.

## Données DEX GeckoTerminal

- `GET /search/pools?query=...` recherche les pools publiques.
- `GET /networks/{network}/pools/{pool_address}/ohlcv/{timeframe}` fournit les chandeliers OHLCV.
- Les périodes acceptées par OMNIA sont `minute`, `hour` et `day`.
- Chaque série décrit une pool spécifique, pas une cotation consolidée de l'actif sur l'ensemble des marchés.
- Le cache côté OMNIA est d'environ 60 secondes. Une limite locale best-effort évite les rafales, mais elle n'est pas une limite globale entre toutes les instances Vercel.

GeckoTerminal documente une API publique en bêta et des limites de fréquence variables. Les quotas et formats peuvent évoluer : vérifier la documentation officielle avant une modification de l'intégration.

Documentation : https://api.geckoterminal.com/docs/index.html

## Historique et on-chain

L'instantané historique CoinGecko `/coins/{id}/history` est quotidien et correspond à 00:00 UTC. Il fournit prix, capitalisation et volume du jour, mais **n'est pas un historique OHLCV**.

Les chandeliers OHLCV proviennent de GeckoTerminal pour une pool DEX déterminée. Il ne faut pas mélanger ces deux types d'historique ni présenter un instantané journalier comme un chandelier.

WETH est interrogé sur le réseau Ethereum via l'API on-chain CoinGecko/GeckoTerminal. WETH est un jeton Wrapped Ether ERC-20, distinct de l'actif natif ETH.

## Assistant Gemini stateless

L'assistant utilise directement l'API Interactions de Google Gemini avec des fonctions locales de consultation CoinGecko et GeckoTerminal. Chaque requête fixe explicitement `store: false`.

- Les étapes d'historique de la conversation restent en mémoire du navigateur.
- Les messages sont transmis à Google pour générer les réponses.
- OMNIA ne conserve pas de transcript côté serveur ou en base de données.
- Recharger/fermer la page efface l'historique local.
- Aucun outil de transaction, portefeuille, ordre, dépôt, retrait ou transfert n'est déclaré.
- L'assistant ne donne pas de conseil financier personnalisé, ne recommande pas l'achat ou la vente et ne prédit pas les prix.

Variables serveur :
- `GEMINI_API_KEY` : clé Google AI Studio, Sensitive.
- `GEMINI_MODEL` : identifiant du modèle activé pour la clé.

FinancialData.Net n'est pas configuré ni connecté dans l'architecture active. Les anciennes variables `FINANCIALDATA_MCP_URL` et `FINANCIALDATA_PUBLIC_DISPLAY_ALLOWED` ne sont plus utilisées par l'assistant.

## Intégrité et séparation des données

- Les prix, volumes et capitalisations sont des statistiques mondiales du fournisseur, pas des chiffres propres à OMNIA.
- La fiche OMNIA décrit uniquement le produit réel; elle ne fabrique pas de Trust Score, de classement d'exchange, de paire ou de volume propre.
- Les actualités restent des contenus d'exemple tant qu'elles ne sont pas remplacées par des articles sourcés et horodatés.
- Les données manquantes restent nulles et l'interface les présente comme indisponibles.
- Les fonctions publiques restent exclusivement en lecture seule.
