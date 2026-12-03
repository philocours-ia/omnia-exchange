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

KNOWLEDGE_VERSION = "2026-12-03"

GUIDE_KNOWLEDGE = """
FAITS DE RÉFÉRENCE — OMNIA EXCHANGE

Identité et objectif
- OMNIA EXCHANGE est un portail public malgache de consultation des marchés
  numériques, avec l'ariary (MGA) comme devise d'affichage.
- Son objectif est de rendre l'information sur les actifs numériques plus
  lisible, accessible et ancrée dans la réalité économique malgache, avec une
  approche pédagogique.
- OMNIA n'est pas une bourse de négociation opérationnelle et n'est pas
  répertoriée comme exchange coté : son Trust Score CoinGecko est non évalué.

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
- Cours crypto en USD fournis par CoinGecko.
- Taux de référence USD/MGA fourni par Frankfurter, avec le fournisseur BFM
  demandé en priorité et un taux agrégé en secours.
- Conversion indicative : prix USD x taux USD/MGA = équivalent en MGA.
- Caches serveur d'environ 90 secondes pour l'aperçu du marché, 5 minutes pour
  les recherches, 6 heures pour le taux de change et le catalogue des monnaies.
- Historique quotidien via CoinGecko : instantané à 00:00 UTC, dernier jour
  complet disponible après 00:50 UTC le lendemain, profondeur Demo 365 jours.
- Cotations de catalogue considérées comme fraîches pendant une heure au maximum;
  les cours sans horodatage ou plus anciens sont masqués comme non vérifiés/périmés.
- OHLCV via GeckoTerminal : chandeliers rattachés à une pool et à un réseau spécifiques.
- Prix on-chain WETH sur Ethereum via CoinGecko / GeckoTerminal. WETH est un
  jeton ERC-20 distinct de l'ETH natif.
- Les volumes et capitalisations affichés sont des données mondiales agrégées
  par CoinGecko, pas l'activité propre d'OMNIA.

Sections publiques du site
- Marchés : classement par capitalisation, catalogue complet paginé A–Z, recherche et prix indicatifs en MGA.
- Historique : instantané daté d'un actif.
- OMNIA : fiche descriptive de la plateforme.
- On-chain : prix indicatif de WETH sur Ethereum.
- DEX : recherche de pools décentralisées publiques et historique OHLCV par pool via GeckoTerminal.
- Assistant IA : assistant de marché qui consulte CoinGecko et GeckoTerminal via des fonctions REST en lecture seule.
- Convertisseur : équivalence indicative MGA / actifs.
- Actualités : cartes éditoriales d'exemple.
- À propos : intention et identité du projet.

Limites et sécurité
- Les fournisseurs peuvent être indisponibles ou limités ; l'interface le
  signale et aucune valeur ne doit être inventée.
- Aucune clé API ni aucun secret n'est exposé au navigateur. Ne jamais demander
  de clé, mot de passe, phrase de récupération ou donnée personnelle.
- OMNIA ne fournit pas de conseil financier personnalisé, de recommandation
  d'achat ou de vente, ni de prévision de prix.
""".strip()
