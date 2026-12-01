# OMNIA EXCHANGE

**Prototype d'interface — portail de marché crypto pensé pour Madagascar.**

Identité : noir profond, rouge incandescent, braises et fumée. Devise d'affichage principale : ariary (MGA).

> **Démonstration uniquement.** Les cours, variations et graphiques sont fictifs. Ce prototype ne permet ni inscription réelle, ni achat/vente, ni dépôt/retrait, ni conservation de cryptomonnaies. N'envoyez aucun fonds à cette application.

## Démarrer sans Python

**Aucune installation n'est nécessaire.**

1. Ouvrir le dépôt GitHub.
2. Cliquer sur le bouton **Code**, puis **Download ZIP**.
3. Extraire le dossier sur l'ordinateur.
4. Ouvrir le dossier `frontend`.
5. Double-cliquer sur `index.html`.

La page s'ouvre dans le navigateur. Le tableau des actifs, le graphique, le convertisseur, la navigation mobile et la fenêtre de connexion de démonstration fonctionnent directement en local.

## Technologies utilisées

- **HTML5** : structure des pages.
- **CSS3** : mise en page responsive, ambiance rouge, animations et braises.
- **JavaScript** : données d'exemple, affichage des marchés, graphiques et convertisseur.
- **Python / FastAPI** : backend facultatif conservé pour les essais futurs. Il n'est pas nécessaire pour ouvrir le prototype.

## Arborescence

~~~text
omnia-exchange/
├── backend/
│   └── main.py          # API facultative (Python)
├── frontend/
│   ├── app.js            # logique d'interface
│   ├── index.html        # page à ouvrir
│   └── styles.css        # design et animations
├── requirements.txt      # utile uniquement pour le backend facultatif
└── README.md
~~~

## Backend Python facultatif

Cette partie ne sert qu'aux tests de développement. Elle n'est pas requise pour consulter la page.

Avec Python 3.10+ :

~~~bash
pip install -r requirements.txt
uvicorn backend.main:app --reload
~~~

Puis ouvrir http://127.0.0.1:8000.

## Prochaines intégrations — non activées

- Cours de marché authentiques avec source, horodatage et gestion des indisponibilités.
- Conversion USD/MGA fondée sur une source de change documentée.
- Actualités financières avec source éditoriale, date et heure de publication.
- Authentification, KYC et contrôles de sécurité.
- Infrastructure custodiale professionnelle et registre comptable.

Ces fonctions ne seront pas simulées comme si elles étaient déjà opérationnelles. Avant tout service financier réel, il faudra faire valider le cadre juridique applicable à Madagascar, les obligations LBC/FT et la protection des données, puis faire auditer l'architecture de conservation. Les clés privées et documents d'identité ne doivent jamais être placés dans le frontend.
