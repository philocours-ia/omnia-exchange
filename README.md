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
- `GET /api/market` — cours publics convertis en MGA.
- `GET /api/history/{coin_id}?date=YYYY-MM-DD` — instantané historique quotidien en lecture seule.
- `GET /api/news` — contenus éditoriaux d'exemple.
- `GET /docs` — documentation interactive de l'API.

## Données de marché

FastAPI récupère les données depuis deux sources publiques :

1. **CoinGecko** : cours crypto en USD, variations, extrêmes et volumes 24 h.
2. **Frankfurter** : taux de référence USD/MGA, en demandant en priorité le fournisseur BFM (Banky Foiben'i Madagasikara). Si le couple ou la source BFM est momentanément indisponible, l'API utilise le taux agrégé Frankfurter et signale le fournisseur effectivement employé.

La conversion d'affichage est : prix crypto USD × taux de référence USD/MGA = équivalence indicative en MGA. Ce résultat n'est ni un taux de change exécutable ni une offre d'achat ou de vente.

Le backend met les cours en cache environ 90 secondes et le taux USD/MGA environ 6 heures par instance. Le cache Vercel/CDN complète ce cache. Les sources peuvent évoluer, limiter ou refuser les requêtes ; dans ce cas, l'API renvoie une erreur de disponibilité et le frontend affiche son mode démo clairement identifié.

### Historique CoinGecko (clé Pro requise)

La section « Explorer le passé » consulte `GET /coins/{id}/history` avec une date au format `YYYY-MM-DD`. Le fournisseur renvoie un instantané à **00:00 UTC** comprenant le prix, la capitalisation et le volume 24 h. Les valeurs peuvent être révisées pendant deux jours après la date concernée. Depuis le 28 août 2026, les objets `community_data` et `developer_data` ne sont plus renvoyés.

Pour activer cette section sur le serveur, la variable Vercel `COINGECKO_PRO_API_KEY` doit contenir une clé Pro autorisée pour cet endpoint. La clé n’est jamais envoyée au navigateur. Sans cette variable, le module historique renvoie un message explicite et la page actuelle continue de fonctionner. La documentation indique que le plan Basic limite l’historique aux deux dernières années ; l’accès à toute la profondeur historique nécessite Analyst ou supérieur.

La conversion en MGA utilise le taux USD/MGA historique correspondant à la date demandée, lorsqu’il est disponible. Sinon, les valeurs en USD restent visibles sans conversion artificielle au taux du jour.

### Clé CoinGecko (facultative)

Le backend peut utiliser une clé Demo CoinGecko pour réduire les refus liés aux quotas publics. Dans Vercel → Project → Settings → Environment Variables, ajouter :

- Nom prioritaire : `COINGECKO_DEMO_API_KEY`
- Ancien nom également reconnu : `COIN_GECKO_DEMO_API`
- Valeur : la clé CoinGecko Demo

Le code accepte les deux noms pour assurer la compatibilité avec la variable Vercel déjà créée dans le projet. La clé doit rester dans les variables d'environnement côté serveur. **Ne jamais la mettre dans `frontend/`, dans GitHub, dans le HTML ou dans JavaScript.** Redéployer après avoir ajouté ou modifié la variable.

Sources :
- CoinGecko API : https://www.coingecko.com/en/api
- Frankfurter API : https://frankfurter.dev/
- Fournisseur BFM dans Frankfurter : https://frankfurter.dev/providers/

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
- Aucun secret API n'est placé dans le frontend.
- Aucune clé privée, pièce d'identité ou donnée biométrique ne doit être enregistrée dans ce prototype.
- Avant tout service financier réel, il faudra examiner le cadre légal malgache et faire auditer les composants concernés par des professionnels compétents.
