# OMNIA EXCHANGE

**Portail de consultation des marchés numériques conçu avec une identité malagasy.**

Identité visuelle : noir profond, rouge incandescent, braises et fumée. Devise d'affichage principale : ariary (MGA).

> **Prototype informatif uniquement.** OMNIA ne propose actuellement aucun compte réel, ordre d'achat ou de vente, dépôt, retrait ou service de conservation. Les cours publics affichés sont des références indicatives, pas des prix d'exécution. Les actualités de la page restent des contenus éditoriaux d'exemple.

## Ouvrir le site sans installer Python

**Aucune installation n'est nécessaire pour consulter l'interface.**

1. Télécharger le dépôt avec **Code → Download ZIP**.
2. Décompresser le fichier ZIP.
3. Ouvrir le dossier `frontend`.
4. Double-cliquer sur `index.html`.

La page s'ouvre directement dans un navigateur moderne. Une connexion Internet est nécessaire pour les cours publics. Si une source est indisponible, le site revient aux valeurs fictives et le signale.

## Données publiques des marchés

- **Prix crypto :** CoinGecko API, endpoint de marché `/coins/markets`.
- **Taux de référence USD/MGA :** Frankfurter API.

Le prix indicatif en ariary est obtenu par : prix crypto USD × taux de référence USD/MGA. Le taux Frankfurter est un taux de référence, actualisé selon les publications des sources, et non une cotation forex instantanée ou un cours auquel une opération peut être exécutée.

Sur le site hébergé par Vercel, le fichier `api/market.js` sert de proxy de lecture seule. Il garde la clé CoinGecko côté serveur, jamais dans le JavaScript du navigateur. Pour activer ce proxy, il faudra définir une variable d'environnement Vercel nommée `COINGECKO_DEMO_API_KEY`. Ne jamais mettre cette clé dans le dépôt, dans un fichier frontend, ni dans un message public.

En ouverture locale directe (`file://`), le navigateur tente le flux public sans clé si le fournisseur l'accepte. Cela peut être limité par les règles et quotas de l'API. En cas d'échec, le prototype conserve son mode de démonstration.

Les données sont mises en cache temporairement dans le navigateur. Les valeurs de prix ne sont pas des cotations de transaction. Les actualités restent des exemples, pas un fil de presse en direct.

Sources :
- https://www.coingecko.com/en/api
- https://support.coingecko.com/articles/9471335603-user-guide-to-sign-up-for-coingecko-demo-api-and-generate-an-api-key
- https://frankfurter.dev/

## Technologies

- **HTML5** : structure accessible.
- **CSS3** : thème graphique, responsive design, animations et effets de braise.
- **JavaScript** : interface, graphique, convertisseur et chargement des données publiques.
- **JavaScript côté serveur (Vercel Function)** : proxy de marché et protection de la clé API.
- **Python / FastAPI** : backend facultatif pour les expérimentations futures. Il n'est pas nécessaire pour ouvrir la page actuelle.

## Arborescence

~~~text
omnia-exchange/
├── api/
│   └── market.js
├── backend/
│   └── main.py
├── frontend/
│   ├── assets/
│   │   └── omnia-malagasy-bitcoin-hero.webp
│   ├── app.js
│   ├── index.html
│   ├── market-data.js
│   └── styles.css
├── requirements.txt
└── README.md
~~~

## Avant toute évolution vers des services financiers réels

Un service custodial est une activité financière sensible et réglementée. Avant toute collecte de fonds ou conservation d'actifs, il faudra faire examiner le cadre juridique malgache, les obligations de vigilance et de lutte contre le blanchiment, et la protection des données. La conception de tout service réel devra être revue par des professionnels indépendants.

Aucune clé privée, donnée biométrique, pièce d'identité ou donnée bancaire ne doit être ajoutée au frontend de ce prototype.
