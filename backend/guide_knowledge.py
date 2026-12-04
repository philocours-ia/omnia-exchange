"""Versioned, static knowledge for the OMNIA visitor guide.

The text is injected into every guide request, so it must stay short and
factual. It is deliberately kept in code: Vercel functions have no durable
filesystem and reading/parsing the whole README at runtime would add latency.

Sources of truth:
- README.md (scope, data sources, assistant, security)
- backend/platform.py (current OMNIA platform profile)
- frontend/index.html (public sections and wording)

Update KNOWLEDGE_VERSION whenever the facts below change.
"""
from __future__ import annotations

KNOWLEDGE_VERSION = "2026-12-04-market-guide"

GUIDE_KNOWLEDGE = """
FAITS DE RÉFÉRENCE — OMNIA EXCHANGE

Identité et objectif
- OMNIA EXCHANGE est un portail public malgache de consultation des marchés
  numériques, avec l'ariary (MGA) comme devise d'affichage.
- Son objectif est de rendre l'information sur les actifs numériques plus
  lisible, accessible et ancrée dans la réalité économique malgache, avec une
  approche pédagogique.
- OMNIA n'est pas une bourse de négociation opérationnelle et n'est pas
  répertoriée comme exchange coté : aucun score de confiance d'exchange n'est applicable.

Statut actuel
- Prototype informatif en lecture seule.
- Aucun compte client, aucun ordre d'achat ou de vente, aucun dépôt, retrait,
  transfert, portefeuille ou conservation d'actifs.
- Aucune paire de négociation OMNIA et aucun volume de transactions propre.
- L'espace membre n'est pas activé.
- Les prix affichés sont des références informatives, jamais des cotations
  exécutables.
- Les actualités présentées sont des exemples éditoriaux de démonstration.

Fonctionnement des données
- Cours, catalogue, recherche et historique crypto fournis exclusivement par CoinMarketCap.
- Taux de référence USD/MGA fourni par Frankfurter, avec le fournisseur BFM
  demandé en priorité et un taux agrégé en secours. Le taux est daté et n'est
  pas garanti comme une cotation instantanée.
- Cours crypto récupérés par CoinMarketCap ; le guide peut donner les prix USD
  et calculer un équivalent indicatif en MGA lorsque le taux de référence est disponible.
- Conversion indicative : prix USD x taux USD/MGA = équivalent en MGA.
- Caches serveur d'environ 90 secondes pour l'aperçu du marché, 5 minutes pour
  les recherches, 6 heures pour le taux de change et 30 secondes pour les
  cotations crypto sollicitées par le guide.
- Le guide fournit des liens Google Finance pour vérification indépendante,
  sans extraire ni republier ses données. Les données Google Finance sur les
  devises et cryptomonnaies sont indiquées comme actualisées toutes les 3 minutes ;
  elles peuvent rester différées ou approximatives selon les fournisseurs.
- Historique et séries quotidiennes via CoinMarketCap ; la profondeur disponible
  dépend du forfait CMC configuré. En cas de refus ou d'absence de données,
  le site n'affiche aucun point de remplacement simulé.
- Les volumes et capitalisations affichés sont des données mondiales agrégées
  par CoinMarketCap, pas l'activité propre d'OMNIA.

Sections publiques du site
- Marchés : catalogue complet paginé, recherche, prix indicatifs en MGA.
- Historique : instantané daté d'un actif.
- OMNIA : fiche descriptive de la plateforme.
- Assistant IA : assistant de marché qui consulte des outils CoinMarketCap MCP.
- Convertisseur : équivalence indicative MGA / actifs.
- Actualités : cartes éditoriales d'exemple.
- À propos : intention et identité du projet.

Contact et assistance
- Canal de contact public OMNIA EXCHANGE : WhatsApp au +261 38 55 283 49.
- Lien direct : https://wa.me/261385528349. Les disponibilités humaines ne sont pas garanties.
- Les échanges WhatsApp ne constituent ni une confirmation de paiement ni une validation d'opération financière.

Limites et sécurité
- Les fournisseurs peuvent être indisponibles ou limités ; l'interface le
  signale et aucune valeur ne doit être inventée.
- Aucune clé API ni aucun secret n'est exposé au navigateur. Ne jamais demander
  de clé, mot de passe, phrase de récupération ou donnée personnelle.
- OMNIA ne fournit pas de conseil financier personnalisé, de recommandation
  d'achat ou de vente, ni de prévision de prix.
""".strip()
