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

La page s'ouvre directement dans un navigateur moderne. Une connexion Internet est nécessaire pour récupérer les cours publics. Si une source de données est indisponible, le site revient automatiquement à des valeurs fictives clairement identifiées.

## Fonctionnalités actuelles

- Page d'accueil responsive avec une illustration malagasy.
- Bandeau des cryptomonnaies et tableau de marché, affichés en MGA.
- Graphique de prix illustratif pour la présentation de l'interface.
- Convertisseur indicatif MGA / crypto.
- Recherche dans le tableau des actifs.
- Actualités d'exemple, à remplacer par un flux éditorial documenté.
- Fenêtres de connexion et d'inscription de démonstration uniquement.

## Données publiques des marchés

Le frontend charge les valeurs en lecture seule :

- **Prix crypto en USD :** CoinGecko API, endpoint de marché.
- **Taux de référence USD/MGA :** Frankfurter API.

Le prix affiché en ariary est calculé à titre indicatif par la formule :

`prix crypto USD × taux de référence USD/MGA = équivalence en MGA`

Ce calcul rapproche un cours crypto en USD d'un taux de change de référence. Le taux Frankfurter est publié à partir de taux de référence et n'est pas une cotation forex instantanée ou un taux auquel une conversion peut être exécutée.

Le navigateur conserve temporairement les valeurs reçues pour limiter les requêtes : environ 90 secondes pour les marchés crypto et 6 heures pour le taux de change. Les dates et heures transmises par les sources sont présentées dans l'interface. Les sources peuvent appliquer des limites de débit ou faire évoluer leurs conditions d'accès.

- API CoinGecko : https://www.coingecko.com/en/api
- API Frankfurter : https://frankfurter.dev/

Les actualités affichées sont encore des exemples. Elles ne doivent pas être considérées comme un fil de presse en direct.

## Technologies

- **HTML5** : structure accessible.
- **CSS3** : thème graphique, responsive design, animations et effets de braise.
- **JavaScript** : interface, graphique, convertisseur et chargement des données publiques.
- **Python / FastAPI** : backend facultatif pour les expérimentations futures. Il n'est pas nécessaire pour ouvrir la page actuelle.

## Arborescence

~~~text
omnia-exchange/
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

## Backend facultatif

Le backend Python n'est requis ni pour ouvrir ni pour consulter l'interface publique. Il pourra être utilisé ultérieurement comme serveur intermédiaire pour centraliser le cache, protéger les clés d'API et superviser les sources.

## Avant toute évolution vers des services financiers réels

Un service custodial est une activité financière sensible et réglementée. Avant toute collecte de fonds ou conservation d'actifs, il faudra faire examiner le cadre juridique malgache, les obligations LBC/FT, la protection des données et les autorisations applicables, puis faire concevoir et auditer une architecture de garde professionnelle.

Aucune clé privée, donnée biométrique, pièce d'identité ou donnée bancaire ne doit être ajoutée au frontend de ce prototype.
