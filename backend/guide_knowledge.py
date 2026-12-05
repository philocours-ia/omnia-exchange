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

KNOWLEDGE_VERSION = "2026-12-05-omnia-account-rates-live"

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
- Les espaces sécurisés Client et Administrateur permettent l'accès au compte et au convertisseur indicatif OMNIA. Le rôle administrateur est attribué de manière contrôlée ; une inscription publique crée un compte Client.
- Aucun ordre réel, dépôt, retrait, transfert, portefeuille ou conservation d'actifs n'est disponible.
- Aucune transaction propre à OMNIA n'est exécutée ou enregistrée ; aucun volume de transactions OMNIA n'est revendiqué.
- Les soldes clients, paiements, tickets d'opération et l'historique transactionnel ne sont pas activés.
- Le guide OMNIA peut calculer le montant total indicatif à prévoir en MGA à partir d'un montant en USD et d'un actif demandé ; il ne crée aucune transaction et ne réserve aucun actif.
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
- Conversion indicative : prix de marché Binance Spot converti en MGA au moyen de la référence USDT/USDC CoinMarketCap et du taux USD/MGA BFM/Frankfurter.
- Le tableau des cours OMNIA affiche deux valeurs indicatives par crypto : « OMNIA achat » est le prix indicatif auquel OMNIA rachète un actif au client ; « OMNIA vente » est le prix indicatif auquel OMNIA le revend au client. Les deux valeurs dérivent des meilleures offres Binance Spot et sont recalculées environ toutes les 15 secondes ; le taux USD/MGA demeure une référence datée. Aucun cours ne garantit une exécution.
- Simulation d'achat dans le guide : le montant total indicatif à payer est calculé côté serveur et présenté en MGA sans ventilation des paramètres internes de tarification. La simulation n'est pas un prix exécutable.
- Caches serveur d'environ 90 secondes pour l'aperçu du marché, 5 minutes pour
  les recherches, 6 heures pour le taux de change et 30 secondes pour les
  cotations crypto sollicitées par le guide.
- Google Finance peut être ouvert comme référence externe, mais OMNIA ne récupère pas, ne copie pas et ne redistribue pas ses données automatiquement. La précision et les délais des cours affichés par Google peuvent varier.
- Historique et séries quotidiennes via CoinMarketCap ; la profondeur disponible
  dépend du forfait CMC configuré. En cas de refus ou d'absence de données,
  le site n'affiche aucun point de remplacement simulé.
- Les volumes et capitalisations affichés sont des données mondiales agrégées
  par CoinMarketCap, pas l'activité propre d'OMNIA.

Sections publiques du site
- Marchés : catalogue complet paginé, recherche, prix indicatifs en MGA.
- Historique : instantané daté d'un actif.
- OMNIA : fiche descriptive de la plateforme.
- OMNIA : assistant unique Gemini connecté aux outils CoinMarketCap MCP et aux huit familles de compétences CMC.
- Accès membre : espaces Client et Administrateur sécurisés avec authentification Supabase.
- Convertisseur : accessible uniquement après connexion depuis les espaces Client et Administrateur ; il permet une simulation indicative d'achat crypto avec MGA et de vente crypto contre MGA.
- La simulation d'achat en dollars et les demandes de cours OMNIA achat/vente sont également gérées par OMNIA Guide ; aucun convertisseur n'est affiché sur la page d'accueil.
- Actualités : cartes éditoriales d'exemple.
- CMC AI : les insights par cryptomonnaie sont réservés au forfait CMC Enterprise ; les réponses peuvent être différées et ne sont pas des prévisions garanties.
- Marchés de prédiction : OMNIA peut diriger le visiteur vers https://coinmarketcap.com/prediction-markets/ ; aucun odds ou résultat n'est inventé.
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
- OMNIA peut expliquer des facteurs de marché de façon générale et pédagogique, mais ne fournit pas de conseil financier personnalisé ni de recommandation d'achat ou de vente. L'assistant doit préciser qu'il n'est pas conseiller financier.
- Ne jamais demander un numéro Mvola, un nom de titulaire ou une preuve de paiement dans la conversation. Aucun paiement Mvola ne doit être demandé ou confirmé : le parcours transactionnel n'est pas activé.
""".strip()
