# KENT

_Track 01 — AI Growth & Agentic Commerce_

## What this is

An agent stack for the "AI Growth & Agentic Commerce" track: a merchant
agent system built on Razorpay test-mode APIs, designed around one
non-negotiable bar — **every money action must be explainable, bounded,
and gated**, with a visible audit trail and at least one gracefully
handled failure.

All four example directions from the brief are layered on one shared core:

```
                    ┌─────────────────────────────┐
                    │   Audit & Policy Layer       │  ← built first (this scaffold)
                    │ (logs, bounds, gates, kill-switch) │
                    └──────────────┬───────────────┘
                                   │
        ┌──────────────────────────┼──────────────────────────┐
        │                          │                          │
1. Agent-Readable      2. Conversational      3. Upsell/Cross-sell   4. Campaign
   Catalog                In-App Checkout         Agent                 Orchestrator
        │                          │                          │                  │
        └──────────────┬───────────┴──────────────────────────┴──────────────────┘
                                   │
                        Razorpay Test-Mode APIs
```

## Current status

- [x] Audit logging layer (`audit/`) — JSON Lines log, correlation IDs to
      reconstruct a full decision trail per action
- [x] Policy engine (`policy/`) — hard bounds (max amount, max discount %,
      category allow-list, per-session cap), soft bounds that trigger a
      gate, and a kill switch
- [x] Core demo (`demo_core.py`) proving the two layers work together
      end to end, with tests
- [x] Agent-readable catalog (`catalog/`) — structured product schema,
      search/stock/co-purchase query interface, `as_agent_schema()` for
      external AI buyers, deliberate stock-out SKU for failure demos
- [x] Conversational in-app checkout (`checkout/`) — `CheckoutAgent` ties
      catalog + policy + audit + Razorpay test-mode into one purchase flow,
      with graceful handling of out-of-stock, unknown SKU, denied, and
      API-failure cases
- [x] Upsell & cross-sell agent (`upsell/`) — proposes the highest-margin
      in-stock co-purchase candidate after a successful checkout, with a
      policy-checked discount and a logged reason; wires into
      `CheckoutAgent` automatically when passed in
- [x] Campaign orchestrator (`campaign/`) — detects slow-moving stock from
      catalog + sales history, proposes a discount campaign that is
      **always gated** behind explicit merchant approval (never
      auto-approved, unlike checkout's soft ceiling), with a denied-by-policy
      path for proposals over the hard discount cap

**All four example directions from the brief are now built and wired together.**
- [ ] Campaign orchestrator

## Repo structure

```
agentic-commerce/
├── audit/
│   ├── __init__.py
│   └── logger.py        # AuditLogger — writes/reads logs/audit.jsonl
├── policy/
│   ├── __init__.py
│   └── policy.py         # PolicyEngine — bounds, gates, kill switch
├── catalog/
│   ├── __init__.py
│   ├── catalog.py         # Catalog — search/stock/co-purchase/agent schema
│   └── data.json           # sample merchant product data (incl. one deliberate stock-out SKU)
├── checkout/
│   ├── __init__.py
│   ├── checkout_agent.py    # CheckoutAgent — full purchase flow, ties everything together
│   └── razorpay_client.py    # real test-mode client + MockRazorpayClient fallback
├── upsell/
│   ├── __init__.py
│   └── upsell_agent.py       # UpsellAgent — proposes add-ons, checks discount against policy
├── campaign/
│   ├── __init__.py
│   └── orchestrator.py        # CampaignOrchestrator — slow-mover detection, always-gated proposals
├── tests/
│   ├── test_audit.py
│   ├── test_policy.py
│   ├── test_catalog.py
│   ├── test_checkout.py
│   ├── test_upsell.py
│   └── test_campaign.py
├── logs/                  # audit.jsonl written here at runtime (gitignored)
├── demo_core.py           # standalone demo of audit + policy together
├── demo_catalog.py         # simulated external AI buyer querying the catalog
├── demo_checkout.py         # end-to-end purchase demo: success, gated, both failures, denial
├── demo_upsell.py            # upsell offers + a before/after AOV comparison
├── demo_campaign.py           # slow-mover detection, gated proposal, approval, denial
├── requirements.txt
├── .env.example
└── .gitignore
```

## Running the scaffold

```bash
pip install -r requirements.txt
python demo_core.py          # runs 3 sample transactions through the policy gate
python demo_catalog.py        # simulates an AI buyer querying the catalog, incl. stock-out
python demo_checkout.py        # full purchase flow: success, gated approval, both failures, denial
python demo_upsell.py           # upsell reasoning trail + AOV lift comparison
python demo_campaign.py          # slow-mover detection, gated proposal, approval, denial
pytest tests/ -v              # 49 tests covering all five modules
```

Runs with **no Razorpay account needed** — `checkout/razorpay_client.py` falls
back to `MockRazorpayClient` automatically when `RAZORPAY_KEY_ID`/`SECRET`
aren't set or are still the placeholder in `.env.example`. Once you have real
test-mode keys, drop them into a `.env` file and the same code switches to
live Razorpay test-mode calls with no other changes.

## Design notes

- **Why JSON Lines for audit logs**: append-only, crash-safe, trivial to
  tail live during a demo (`tail -f logs/audit.jsonl`), and each line is
  independently parseable — no need to load/parse a whole file to render
  the latest entries.
- **Why rules live in code, not prompts**: an LLM-based agent can decide
  *what* to propose, but whether it's allowed to *execute* is enforced by
  `PolicyEngine`, which is deterministic and testable. This is what makes
  "bounded and gated" a real guarantee rather than a suggestion to a model.
- **correlation_id**: every logical action (e.g. one purchase) can span
  multiple audit entries (proposed → gated → approved → executed). They
  share a `correlation_id` so `AuditLogger.trail_for()` can pull the full
  story for a demo screen.
- **Catalog schema is flat on purpose**: no nested surprises, so an
  external AI buyer agent (not just your own checkout code) can query
  `as_agent_schema()` and parse it without custom logic per merchant.
- **`sku_003` is deliberately out of stock**: this is the staged failure
  used across `demo_catalog.py` and, later, the checkout flow — a buyer
  requesting it gets a graceful "out of stock, want an alternative?"
  response instead of a crash. Don't accidentally restock it before the
  failure-handling demo.
- **`co_purchase_map`** in `data.json` is what the upsell agent (next
  layer) will read to justify a suggestion, alongside `margin_percent` —
  this is where "grows revenue" gets a concrete, explainable trigger.
- **Next layer (checkout)** — done. `CheckoutAgent.purchase()` calls
  `Catalog.check_stock()` and `PolicyEngine.check_transaction()` before
  any Razorpay call, logging every step through `AuditLogger`.
- **Mock vs real Razorpay**: `razorpay_client.py` defines a shared
  `RazorpayClientBase` interface. `MockRazorpayClient` is used automatically
  when no real test-mode keys are configured, so the whole flow — including
  the demo — runs offline. `RazorpayTestModeClient` wraps the real SDK; the
  `CheckoutAgent` code doesn't change when you switch between them.
- **Approval callback is a hook, not a UI**: `CheckoutAgent` takes an
  `approval_callback(reason, context) -> bool` so the actual "gate" (a
  merchant dashboard confirm button, a buyer OTP, etc.) can be wired in per
  surface. It defaults to auto-reject — the safer failure mode — if nothing
  is wired up.
- **Next layer (upsell)** — done. `UpsellAgent.propose_upsell()` ranks
  in-stock co-purchase candidates by margin, checks any discount against
  `PolicyEngine.check_discount()`, and logs the reasoning. Passed into
  `CheckoutAgent(upsell_agent=...)`, it fires automatically after a
  successful purchase — `demo_upsell.py` shows a concrete 10%+ AOV lift
  from it in the sample data.
- **Next layer (campaign orchestrator)** — done. `CampaignOrchestrator`
  cross-references catalog stock against actual sales counts pulled from
  `AuditLogger.all_entries()` (grouped by `correlation_id`) to flag slow
  movers. Unlike checkout, **every** campaign proposal is gated — there's
  no soft-ceiling auto-approve — because a campaign changes pricing for
  every future buyer, not one transaction. Policy `DENY` still short-circuits
  before a human ever sees the proposal.
- **`active_discount_for()`** is the deliberate integration seam: a live
  campaign's discount isn't automatically applied in checkout/upsell in
  this scaffold, but the method is there for whoever wires it in next —
  checkout would call it alongside `catalog.get_product().price` to get
  the live price.

## What's genuinely done vs. what's illustrative

- Audit, policy, catalog, checkout, upsell, and campaign logic are real
  and tested (49 tests, all passing).
- Razorpay calls run through `MockRazorpayClient` by default — swap in
  real `rzp_test_...` keys via `.env` to hit the actual test-mode API with
  no code changes.
- Sales-history analysis in the campaign orchestrator is only as good as
  the audit log it reads — in a short demo run, "zero sales" mostly means
  "not purchased yet in this session," not a real trend. Worth saying
  plainly in the pitch rather than overselling it as trend analysis.
