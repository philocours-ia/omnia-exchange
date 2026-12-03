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
- `GET /api/coingecko/status` — plan CoinGecko actif et domaine utilisé, sans exposer la clé.
- `GET /api/market` — aperçu dynamique des six actifs les mieux classés par capitalisation, convertis en MGA lorsque le taux de référence est disponible.
- `GET /api/assets?page=1&per_page=100&sort=ranked` — classement CoinGecko par capitalisation; `sort=name` affiche le catalogue complet par ordre alphabétique. De 1 à 250 actifs par page.
- `GET /api/assets?q=bitcoin` — recherche d'actifs dans le catalogue CoinGecko par nom, symbole ou identifiant.
- `GET /api/history/{coin_id}?date=YYYY-MM-DD` — instantané historique quotidien en lecture seule (accepte aussi `DD-MM-YYYY`).
- `GET /api/platform/profile` — fiche descriptive d'OMNIA (lecture seule).
- `GET /api/onchain/eth/weth` — instantané public du prix on-chain WETH sur Ethereum.
- `GET /api/dex/search/pools?q=...` — recherche de pools décentralisées publiques par nom, symbole ou adresse.
- `GET /api/dex/pools/{network}/{pool_address}/ohlcv` — chandeliers historiques OHLCV d'une pool GeckoTerminal.
- `GET /api/assistant/status` — état de configuration de l'assistant, sans exposer de secrets.
- `POST /api/assistant/chat` — assistant Gemini stateless avec fonctions CoinGecko REST et GeckoTerminal en lecture seule.
- `GET /api/guide/status` — état du guide visiteur, sans exposer de secrets.
- `POST /api/guide/chat` — guide visiteur Gemini en streaming (FR/MG/EN), sans outil de marché.
- `GET /chat` — page dédiée du guide visiteur.
- `GET /api/news` — contenus éditoriaux d'exemple.
- `GET /docs` — documentation interactive de l'API.

## Données de marché

FastAPI récupère les données depuis deux sources publiques :

1. **CoinGecko** : cours crypto en USD, variations, extrêmes et volumes 24 h.
2. **Frankfurter** : taux de référence USD/MGA, en demandant en priorité le fournisseur BFM (Banky Foiben'i Madagasikara). Si le couple ou la source BFM est momentanément indisponible, l'API utilise le taux agrégé Frankfurter et signale le fournisseur effectivement employé.

La conversion d'affichage est : prix crypto USD × taux de référence USD/MGA = équivalence indicative en MGA. Ce résultat n'est ni un taux de change exécutable ni une offre d'achat ou de vente.

Le backend met les cours de l'aperçu et les pages du catalogue en cache environ 90 secondes, les recherches environ 5 minutes et le taux USD/MGA environ 6 heures par instance. Le répertoire complet des monnaies actives est récupéré depuis `GET /coins/list` puis mis en cache six heures en mémoire serveur. Il est rafraîchi automatiquement plusieurs fois par jour; les cours de la page visible sont actualisés beaucoup plus fréquemment. Le cache Vercel/CDN complète ces caches. Les sources peuvent évoluer, limiter ou refuser les requêtes ; dans ce cas, l'API renvoie une erreur de disponibilité et l'interface le signale clairement.

## Authentification CoinGecko Demo et Pro

OMNIA sélectionne automatiquement le bon hôte et le bon en-tête en fonction de la variable configurée. Si les deux clés sont présentes, **Pro est prioritaire**.

| Plan | Variable Vercel Sensitive | API root | En-tête |
|---|---|---|---|
| Pro (abonnement payant) | `COINGECKO_PRO_API_KEY` | `https://pro-api.coingecko.com/api/v3` | `x-cg-pro-api-key` |
| Demo | `COINGECKO_DEMO_API_KEY` | `https://api.coingecko.com/api/v3` | `x-cg-demo-api-key` |

Pour configurer Pro : Vercel → Project → Settings → Environment Variables → ajouter `COINGECKO_PRO_API_KEY` comme variable **Sensitive** pour Preview et Production, puis redéployer. La clé Pro doit être générée dans le Developer Dashboard CoinGecko avec un forfait API payant. Une clé Demo ne peut pas être convertie en clé Pro en changeant simplement son nom : la clé, le domaine et l'en-tête doivent correspondre au type d'abonnement.

Les trois flux REST OMNIA — marché, historique et prix On-chain WETH — utilisent le même résolveur sécurisé et basculent ensemble vers Pro lorsque `COINGECKO_PRO_API_KEY` est présente. Sans clé Pro, la configuration Demo actuelle continue de fonctionner. Le endpoint `/api/coingecko/status` indique le plan sélectionné et le domaine, jamais la valeur de la clé.

**Sécurité :** utiliser l'en-tête recommandé, jamais le paramètre de clé dans l'URL. Ne jamais publier de clé dans le chat, les captures d'écran, le frontend, les journaux, GitHub ou les fichiers de configuration versionnés. Après une modification d'une variable Vercel, lancer un nouveau déploiement.

### Historique CoinGecko (API publique / Demo et Pro)

La section « Explorer le passé » utilise l’endpoint public `https://api.coingecko.com/api/v3/coins/{id}/history`. CoinGecko attend une date au format `DD-MM-YYYY` (ex. `02-12-2026`) et `localization=false` afin d’alléger la réponse. Le backend OMNIA reçoit la date du navigateur en ISO `YYYY-MM-DD`, puis la convertit au format attendu par CoinGecko.

Le fournisseur renvoie un instantané à **00:00 UTC** comprenant notamment l’identifiant, le nom, le symbole, les images, le prix, la capitalisation et le volume 24 h. Les valeurs peuvent être révisées pendant deux jours après la date concernée. Le dernier jour UTC complet devient disponible après **00:50 UTC le lendemain** ; le sélecteur de date limite donc la recherche à hier en UTC. Depuis le 28 août 2026, les objets `community_data` et `developer_data` ne sont plus renvoyés.

Une clé CoinGecko Demo est recommandée pour l’API publique. Dans Vercel → Project → Settings → Environment Variables, configurer `COINGECKO_DEMO_API_KEY`. Si aucune clé n’est présente, le backend tente l’appel public sans clé, sous réserve des règles et quotas de CoinGecko. La clé reste exclusivement côté serveur. D’après le guide CoinGecko mis à jour en avril 2026, le forfait Demo permet de consulter l’historique jusqu’à 365 jours en arrière ; les forfaits supérieurs donnent accès à une profondeur historique plus importante.

La conversion en MGA utilise le taux USD/MGA historique correspondant à la date demandée, lorsqu’il est disponible. Sinon, les valeurs en USD restent visibles sans conversion artificielle au taux du jour.



### Prix on-chain WETH sur Ethereum (CoinGecko Demo et Pro)

La rubrique « On-chain » utilise l’endpoint Demo officiel de CoinGecko / GeckoTerminal :
`GET https://api.coingecko.com/api/v3/onchain/simple/networks/eth/token_price/{addresses}`.

OMNIA demande l’adresse du contrat Wrapped Ether sur Ethereum :
`0xc02aaa39b223fe8d0a0e5c4f27ead9083c756cc2`.
**WETH est Wrapped Ether (jeton ERC-20), et non l’actif natif ETH** ; l’interface le nomme explicitement pour éviter de confondre les deux.

Cet endpoint fonctionne avec Demo ou Pro. Le résolveur sélectionne le domaine et l'en-tête adaptés : `api.coingecko.com` + `x-cg-demo-api-key` en Demo, ou `pro-api.coingecko.com` + `x-cg-pro-api-key` en Pro. Une clé Pro est prioritaire si elle est configurée.

Le backend demande les indicateurs facultatifs suivants :
- `include_market_cap=true` : capitalisation vérifiée si disponible ;
- `include_24hr_vol=true` : volume sur 24 heures ;
- `include_24hr_price_change=true` : variation de prix sur 24 heures ;
- `include_total_reserve_in_usd=true` : réserves agrégées des pools en USD ;
- `mcap_fdv_fallback=false` : ne remplace pas une capitalisation absente par la valorisation entièrement diluée (FDV).

La réponse comprend aussi le dernier cours USD et, lorsqu’il est fourni, l’horodatage de la dernière transaction. Les valeurs en MGA sont calculées uniquement si un taux USD/MGA de Frankfurter est disponible ; sinon les données restent visibles en USD.

CoinGecko/GeckoTerminal sélectionne automatiquement le pool jugé le plus pertinent pour le prix à partir de la liquidité et de l’activité. Le pool retenu peut évoluer. Une adresse qui n’est pas reconnue par GeckoTerminal peut être omise de la réponse. La capitalisation peut être absente si elle n’est pas vérifiée. Le backend OMNIA met la réponse en cache 10 secondes afin de maîtriser les appels Demo. Ces données sont des repères informatifs, pas des prix d’exécution.

**Configuration :** `COINGECKO_DEMO_API_KEY` ou `COINGECKO_PRO_API_KEY` est stockée comme variable Sensitive côté serveur Vercel pour Preview et Production. Le résolveur n'expose jamais leur valeur au navigateur.

### Fiche propre à OMNIA EXCHANGE

La fiche décrit OMNIA comme un portail informatif malgache en lecture seule, et non comme une place de négociation. OMNIA n'exécute aucun ordre, ne détient aucun actif et ne publie aucun volume de transactions propre. Les statistiques du tableau sont des données mondiales du fournisseur.

L'aperçu général est maintenant une sélection dynamique des six actifs ayant les capitalisations les plus élevées dans la réponse CoinGecko. Il ne prétend plus représenter six actifs suivis manuellement par OMNIA. Le catalogue détaillé conserve la liste des monnaies actives CoinGecko et distingue deux modes : classement par capitalisation et répertoire complet A–Z. Les actifs non cotés ou sans cours récent restent visibles, mais leur prix est présenté comme indisponible.

Les cours sont considérés comme frais pendant une heure au maximum. Les cours dont l'horodatage manque ou dépasse cette limite sont masqués et signalés « cours périmé » ou « cours non vérifié ». La recherche du convertisseur et du sélecteur historique consulte l'API de recherche sur le catalogue complet, indépendamment de la page actuellement affichée.

La couverture correspond au catalogue CoinGecko. Elle ne garantit pas chaque contrat de jeton ou chaque pool DEX existant sur toutes les blockchains. Les volumes et capitalisations restent des statistiques mondiales agrégées, pas des transactions effectuées sur OMNIA.

### Variables de clés CoinGecko

- `COINGECKO_PRO_API_KEY` : facultative, clé issue d'un forfait API CoinGecko payant. Prioritaire lorsqu'elle est configurée.
- `COINGECKO_DEMO_API_KEY` : clé du forfait Demo, utilisée en l'absence de clé Pro.

Ces deux variables doivent être de type Sensitive et être ajoutées uniquement côté serveur Vercel. Le nom de la variable ne change pas le type de clé : une clé Demo ne fonctionne pas avec le domaine Pro. La clé doit rester dans les variables d'environnement côté serveur. **Ne jamais la mettre dans `frontend/`, dans GitHub, dans le HTML ou dans JavaScript.** Redéployer après avoir ajouté ou modifié la variable.

Sources :
- CoinGecko API : https://www.coingecko.com/en/api
- Frankfurter API : https://frankfurter.dev/
- Fournisseur BFM dans Frankfurter : https://frankfurter.dev/providers/


## Assistant conversationnel Google Gemini

L'assistant de marché utilise directement l'API Interactions de Google Gemini et des fonctions REST en lecture seule. Aucun serveur MCP distant n'est attaché à cette version. Les outils comprennent :
- aperçu dynamique des principaux actifs ;
- recherche CoinGecko par nom, symbole ou identifiant ;
- instantanés historiques quotidiens ;
- prix on-chain WETH sur Ethereum ;
- recherche de pools GeckoTerminal ;
- récupération de chandeliers OHLCV d'une pool.

La clé est lue uniquement côté serveur depuis `GEMINI_API_KEY`. Le modèle est sélectionné via `GEMINI_MODEL`; aucun changement automatique de modèle n'est appliqué par l'application. Configurez ces variables côté Vercel pour Preview et Production en fonction des autorisations de votre projet Google AI Studio.

### Confidentialité et conservation

Chaque requête Gemini envoie explicitement `store: false`. OMNIA ne conserve pas de transcript dans une base de données ou une session serveur. Les étapes de la conversation sont conservées temporairement dans la mémoire de la page du navigateur et retransmises à Google pour générer les réponses. Recharger ou fermer la page efface cet historique local. Le mode sans stockage ne signifie donc pas que les messages ne sont pas transmis au fournisseur.

Ne saisissez jamais de clé API, mot de passe, phrase de récupération ou clé privée dans la conversation. L'assistant est informatif et pédagogique : il ne donne pas de conseil financier personnalisé, de recommandation d'achat ou de vente, ni de prédiction de prix.

### FinancialData.Net

FinancialData.Net n'est pas configuré dans la version active et n'est plus déclaré comme outil de l'assistant. Les données de marché générales sont fournies par CoinGecko; la découverte de pools DEX et les historiques OHLCV de pools sont fournis par GeckoTerminal. Aucune clé FinancialData n'est transmise à Google par cette architecture.

### Variables Vercel

- `GEMINI_API_KEY` — clé Google AI Studio, variable Sensitive côté serveur.
- `GEMINI_MODEL` — identifiant du modèle Gemini autorisé pour la clé.

Les diagnostics `/api/assistant/status` indiquent le modèle sélectionné et les fonctionnalités de données, sans exposer de secret.

## Données DEX et historique OHLCV

L'explorateur DEX utilise l'API publique GeckoTerminal :
- recherche de pools par nom, symbole ou adresse ;
- données de prix et de réserves affichées avec la pool source ;
- chandeliers OHLCV par réseau et adresse de pool, en périodes minute, heure ou jour.

Une série OHLCV appartient à une pool précise. Elle ne représente pas nécessairement le prix consolidé d'un actif sur tous les réseaux et marchés. L'API publique GeckoTerminal est en bêta, ses quotas peuvent varier et ses réponses sont mises en cache côté OMNIA environ une minute. Les routes de consultation restent en lecture seule.

Documentation officielle : https://api.geckoterminal.com/docs/index.html

## Guide visiteur (chatbot)

Le guide visiteur est distinct de l'assistant de marché : il explique les objectifs, le fonctionnement, les sections et les limites d'OMNIA EXCHANGE. Il n'utilise aucun outil de marché, ne fournit pas de cotation en direct et ne remplace pas l'assistant de marché.

- `GET /api/guide/status` — état de configuration du guide, sans secret.
- `POST /api/guide/chat` — réponse Gemini en streaming SSE (`delta`, `done`, `error`). Message limité à 800 caractères, historique à 6 messages, 400 jetons de sortie.
- `GET /chat` — page dédiée. La bulle est injectée par `frontend/guide-widget.js` sur les pages qui chargent ce script (`frontend/index.html` et `frontend/chat.html`).

Le modèle détecte automatiquement le français, le malagasy ou l'anglais et répond dans la langue du visiteur. Les faits utilisés par le prompt sont centralisés dans `backend/guide_knowledge.py` ; les consignes interdisent d'inventer, de révéler un secret et de donner un conseil financier. Les réponses du guide sont également demandées avec `store: false`.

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
- Aucun secret API n'est placé dans le frontend. Tous les appels actuellement activés utilisent la variable serveur Sensitive \`COINGECKO_DEMO_API_KEY\`.
- Aucune clé privée, pièce d'identité ou donnée biométrique ne doit être enregistrée dans ce prototype.
- Avant tout service financier réel, il faudra examiner le cadre légal malgache et faire auditer les composants concernés par des professionnels compétents.
