# OMNIA EXCHANGE

**Prototype d'interface — portail de marché crypto pensé pour Madagascar.**

OMNIA EXCHANGE explore une expérience d'exchange centralisé (CEX) avec une identité visuelle noire, rouge incandescent et braise. L'ariary (MGA) est la devise d'affichage par défaut.

> **Important : démonstration uniquement.** Les cours, variations, graphiques et contenus éditoriaux sont des exemples fictifs. Ce dépôt ne permet pas d'ouvrir un vrai compte, d'effectuer un achat ou une vente, de déposer ou retirer des actifs, ni de conserver des cryptomonnaies. N'envoyez aucun fonds à cette application.

## Aperçu fonctionnel

- Page d'accueil responsive et navigation publique.
- Bandeau des marchés et tableau d'actifs, tous affichés en MGA.
- Graphique de démonstration dessiné en JavaScript.
- Convertisseur indicatif MGA / crypto basé sur les valeurs fictives du prototype.
- Rubrique éditoriale avec contenus explicitement marqués comme exemples.
- Fenêtre de connexion/inscription de démonstration, sans création de compte.
- API Python/FastAPI servant les données d'exemple.

## Technologies

- **HTML5** : structure sémantique et accessible.
- **CSS3** : interface responsive, fumée rouge, braises et animations.
- **JavaScript** : navigation, tableau des marchés, graphique et convertisseur.
- **Python + FastAPI** : API de démonstration pour le marché et les actualités.

## Arborescence

~~~text
omnia-exchange/
├── backend/
│   └── main.py
├── frontend/
│   ├── app.js
│   ├── index.html
│   └── styles.css
├── .gitignore
├── README.md
└── requirements.txt
~~~

## Lancer le prototype en local

Python 3.10 ou supérieur est recommandé.

~~~bash
python -m venv .venv
~~~

Activer l'environnement virtuel :

- Windows PowerShell : .venv/Scripts/Activate.ps1
- macOS / Linux : source .venv/bin/activate

Installer les dépendances :

~~~bash
pip install -r requirements.txt
~~~

Démarrer le serveur :

~~~bash
uvicorn backend.main:app --reload
~~~

Puis ouvrir http://127.0.0.1:8000.

## API de démonstration

- GET /api/health — état du service.
- GET /api/market — actifs et prix fictifs exprimés en MGA.
- GET /api/news — exemples de contenus éditoriaux.

Toutes les réponses financières de cette version indiquent demo: true.

## Avant toute évolution vers un service réel

La mise en production d'un service custodial est un projet financier et réglementé, pas une simple activation technique. Il faudra notamment faire valider le cadre juridique applicable à Madagascar, la protection des données personnelles, les conditions d'exploitation, les contrôles LBC/FT et les éventuelles autorisations requises.

L'architecture de production devra être conçue et auditée séparément : prestataire professionnel de conservation, gestion des clés hors du frontend, rapprochement des réserves et des engagements clients, registre comptable à double entrée, contrôles de retraits, surveillance, journal d'audit, gestion des incidents et tests de sécurité indépendants.

Les futures connexions à des fournisseurs de cours, de change ou d'actualités devront être documentées, mises en cache, surveillées et accompagnées de l'heure de dernière actualisation. Aucun cours indicatif ne devra être présenté comme un prix exécutable.

**Aucune clé privée, donnée biométrique, pièce d'identité ou information bancaire ne doit être ajoutée à ce prototype.**
