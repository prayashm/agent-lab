# Payments Ops Workflow Templates

This repo ships two deterministic payments-company demo workflows. They are built for local demos: the agents use static in-repo mock data, OpenRouter-backed reasoning, Temporal orchestration, and Telegram signals for human-in-the-loop pauses. No real payment systems are contacted.

## Jobs To Be Done

### Merchant Payment Failure Triage

When a merchant or support teammate asks why payments are failing, classify the request, pull payment/provider evidence, answer safe FAQ questions from memory, and escalate high-impact cases to a human operator before the final response.

Best for:
- "Globo Bistro is seeing Pix failures in Brazil. What should we tell them?"
- "What is the refund SLA for Pix?"
- "A merchant is angry and threatening churn because card approvals dropped."

### Provider Incident Brief

When ops suspects a provider or payment-method degradation, gather deterministic provider status and transaction evidence, draft a short incident brief, run it through a critic loop, and produce a Telegram/internal-ready update.

Best for:
- "Investigate PixHub BR Pix degradation and prepare an update."
- "Is PayGateOne card processing in Brazil degraded?"
- "Create an internal brief for PE bank-transfer maintenance impact."

## Mock Data Assumptions

The demo fixtures live in `backend/app/runtime/payments_mock.py`.

- Merchants: `Globo Bistro` (`mch_globo_bistro`, BR), `Andes Outfitters` (`mch_andes_outfitters`, CO), `Lima Luxe Travel` (`mch_lima_luxe`, PE).
- Payment methods: card, Pix, wallet, bank transfer.
- Providers: PixHub, PayGateOne, CardNet, BankTransferLatam, WalletLink.
- Degraded cases are deterministic: PixHub BR Pix, PayGateOne BR cards, and BankTransferLatam PE bank transfer maintenance.
- Healthy cases are deterministic: CardNet CO cards and WalletLink BR wallet.

The payments tools return stable JSON-like dictionaries:
- `lookup_merchant(merchant_id_or_name)` -> `{ok, merchant, recent_summary}`
- `search_transactions(merchant_id, country?, payment_method?, status?, limit=10)` -> `{ok, transactions, aggregate}`
- `provider_status(provider?, country?, payment_method?)` -> `{ok, provider, status, incidents, recommendation}`

## Workflow Diagrams

### Merchant Payment Failure Triage

```mermaid
flowchart LR
  T[Payment Triage] -->|FAQ| R[Merchant Responder]
  T -->|PAYMENT_ISSUE| I[Payment Investigator]
  T -->|ESCALATE| E[Ops Escalation<br/>wait_for_input]
  I -->|NORMAL_IMPACT| R
  I -->|HIGH_IMPACT| E
```

Agents:
- `Payment Triage` returns only `PAYMENT_ISSUE`, `FAQ`, or `ESCALATE`.
- `Payment Investigator` uses `lookup_merchant`, `search_transactions`, and `provider_status`, then labels impact as `HIGH_IMPACT` or `NORMAL_IMPACT`.
- `Merchant Responder` uses `memory_read` for FAQs and strips internal labels from merchant-safe responses.
- `Ops Escalation` has `wait_for_input=true`, so Temporal blocks until a human reply arrives by signal.

### Provider Incident Brief

```mermaid
flowchart LR
  M[Provider Monitor] --> W[Incident Writer]
  W --> C[Incident Critic]
  C -->|APPROVED| P[Incident Publisher]
  C -->|REVISE| W
```

Agents:
- `Provider Monitor` uses mock provider/payment data and optional web search.
- `Incident Writer` creates a concise incident brief.
- `Incident Critic` returns only `APPROVED` or `REVISE: <reason>`.
- `Incident Publisher` formats the approved brief for Telegram/internal sharing.

## Sample Runs

Manual provider incident run:

```text
Investigate PixHub BR Pix degradation for Globo Bistro and prepare a payments ops update.
```

Expected shape:

```text
[Payments Ops Update]
Title: BR Pix degradation on PixHub
Status: Degraded
Impact: Intermittent failed or delayed Pix confirmations for Globo Bistro.
Action: Retry failed Pix payments after 10 minutes and use wallet fallback where available.
Next update: After provider timeout rate returns to baseline.
```

Telegram merchant triage run:

```text
Globo Bistro is seeing failed Pix payments in Brazil. Can we tell the merchant what is happening?
```

Expected shape:

```text
We are seeing intermittent Pix confirmation delays in Brazil. Please retry the affected Pix payments after about 10 minutes; wallet fallback is currently available where configured. We are monitoring the provider route and will update you once confirmations stabilize.
```

High-impact escalation sample:

```text
Globo Bistro has repeated Pix and card failures and needs approval before we send a status note.
```

Expected behavior: the workflow routes to `Ops Escalation`, pauses at the `wait_for_input` node, and resumes when Telegram or the API signals an inbound human reply.

## Demo Notes

Run locally:

```bash
make dev
```

Seed or re-seed:

```bash
make seed
```

The seeder is idempotent. It creates `Merchant Payment Failure Triage` and `Provider Incident Brief` when missing. It does not delete older generic templates from an existing local database, so a database that previously had `Research & Brief` or `Telegram Triage` may show those alongside the payments templates until you remove them manually or start with a fresh database.
