# Factures de transaction OMNIA Exchange — Resend

## Rôle

Resend envoie au client un e-mail transactionnel contenant une facture PDF A4 portant l'identité **OMNIA Exchange**.

Le PDF et l'e-mail reprennent :
- le nom et l'adresse e-mail du client ;
- le motif de l'opération ;
- le montant et la devise ;
- la référence unique de transaction ;
- la date et l'heure de l'opération, affichées en heure de Madagascar ;
- le numéro de facture ;
- la signature textuelle « OMNIA Exchange — Service des transactions ».

La signature affichée est une identification de l'émetteur, pas une signature électronique qualifiée ou un certificat cryptographique.

## Variables Vercel

Ajouter ces variables aux environnements Preview et Production :

- `RESEND_API_KEY` : clé API privée créée dans Resend.
- `RESEND_FROM_EMAIL` : expéditeur appartenant à un domaine vérifié dans Resend, par exemple `OMNIA Exchange <factures@notifications.example.com>`.
- `OMNIA_INTERNAL_API_KEY` : secret serveur-à-serveur déjà utilisé par les notifications internes.

Ne jamais placer la clé Resend dans le navigateur, dans le dépôt Git ou dans une variable `VITE_*`.

## Vérifier la configuration

`GET /api/notifications/email/status`

Cette route indique uniquement si les variables requises sont présentes. Elle ne valide pas la clé auprès de Resend et ne confirme pas que le domaine est vérifié.

## Envoyer une facture

`POST /api/notifications/invoice`

En-tête requis :

```http
X-Omnia-Internal-Key: <OMNIA_INTERNAL_API_KEY>
Content-Type: application/json
```

Exemple de corps :

```json
{
  "customer_name": "Rakoto Andry",
  "customer_email": "client@example.com",
  "reason": "Achat de 100 USDT",
  "amount": "450000",
  "currency": "MGA",
  "transaction_reference": "OMNIA-2026-0001",
  "operation_date": "2026-12-05T14:35:00+03:00",
  "transaction_status": "completed"
}
```

Le statut doit obligatoirement être `completed`. Une demande d'achat/vente en attente, examinée, approuvée pour suivi manuel, refusée ou annulée ne doit jamais déclencher une facture de transaction terminée.

La réponse `sent: true` signifie que Resend a accepté la demande et retourné un identifiant d'e-mail. Elle ne signifie pas que le message a été remis dans la boîte de réception. Le suivi de livraison par webhooks Resend n'est pas encore branché.

## Idempotence et registre

La requête Resend utilise `Idempotency-Key: omnia-invoice/<transaction_reference>`. Resend conserve ses clés d'idempotence pendant 24 heures. Le futur grand livre de transactions OMNIA doit donc appliquer en base une contrainte durable garantissant une seule facture émise par référence, même au-delà de cette fenêtre.

## Limite actuelle du projet

L'espace client actuel enregistre des demandes d'achat/vente et l'administrateur peut les examiner ou les approuver pour un suivi manuel. Le projet ne possède pas encore de grand livre transactionnel, de paiement confirmé ni de mécanisme de règlement. **Cette route prépare l'envoi des factures, mais elle n'est volontairement pas déclenchée par le bouton d'approbation actuel.** Elle ne modifie aucun solde et ne confirme aucun paiement.

Avant de présenter ce document comme une facture fiscale officielle, faire valider le format et les mentions obligatoires applicables à Madagascar par un professionnel compétent.
