# Hackathon Submission — Track 01: AI Growth & Agentic Commerce

## Project Name/Title

**KENT**

## Project Objectives

**What does it solve?**

Agent-to-agent commerce (NPCI's UAP, ACP, AP2, x402) is moving fast, but
the open problem isn't *can an agent buy something* — it's *can a
merchant trust an agent to buy, upsell, and price things without a human
watching every step*. KENT answers that by building a merchant-side
agent stack where:

- A merchant's catalog is exposed in a structured, agent-readable schema
  so any AI buyer — not just ours — can query products, prices, and stock
  directly.
- A conversational checkout agent lets that buyer complete a real
  purchase against Razorpay test-mode, end to end, with no human in the
  loop for routine transactions.
- An upsell agent grows revenue by proposing relevant, margin-justified
  add-ons at the moment of purchase — measurable as a concrete AOV lift,
  not a vague "personalization" claim.
- A campaign orchestrator proactively finds slow-moving stock and
  proposes discount campaigns, but — deliberately more conservatively
  than checkout — never lets one go live without explicit merchant
  approval, because a campaign touches every future buyer's price, not
  just one transaction.

Underneath all four is one shared audit and policy layer: every money
action is logged with *why* it happened, bounded by hard caps enforced in
code (not prompted into an LLM), and gated behind approval whenever it
exceeds a safe default. The project treats "explainable, bounded, gated"
as the actual product, not a compliance checkbox bolted on after the
fact — the four example directions from the brief are demonstrations of
that core, not four separate builds.

## GitHub Repository URL

*[Add once pushed — the full scaffold (audit, policy, catalog, checkout,
upsell, campaign, 49 passing tests) is ready to push as-is from the
delivered zip.]*

## 5-min Pitch Video Link

*[Add after recording. Suggested structure, ~5 min:]*
- 0:00–0:30 — the problem (agent commerce needs trust primitives, not just transaction plumbing)
- 0:30–3:30 — live demo walkthrough: `demo_catalog.py` (AI buyer queries catalog) → `demo_checkout.py` (purchase + gated approval + graceful stock-out) → `demo_upsell.py` (AOV lift) → `demo_campaign.py` (gated campaign approval)
- 3:30–4:30 — audit trail shown rendering live (`tail -f logs/audit.jsonl` or the printed trail), proving explainability isn't just a claim
- 4:30–5:00 — close: what's real vs. illustrative (see README), what's next

## Build Challenges & Technical Obstacles

**1. Silent accounting errors are worse than crashes.**
While building the upsell AOV comparison (`demo_upsell.py`), an early
version of the demo counted a purchase's price toward "average order
value" without checking whether the purchase actually succeeded. Because
the item priced above the auto-approve ceiling and no approval callback
was wired in yet, every purchase was silently being rejected by the
policy gate — but the demo kept counting full price anyway, producing a
misleadingly perfect-looking number. It surfaced immediately once the
"with upsell" scenario used a stricter helper that *did* check
`result.success`, and the two numbers didn't reconcile (₹0 AOV vs. full
price). Fix: always branch on the actual `PurchaseResult.success` flag
before treating a transaction as revenue, and default `CheckoutAgent`'s
approval callback to auto-*reject* rather than auto-approve, so an
unwired gate fails safe instead of silently succeeding or silently
looking like it worked.

**2. Deciding how "gated" should scale with stakes.**
The checkout agent auto-approves small transactions and only pauses for
approval above a soft ceiling — reasonable for one buyer's one purchase.
Applying that same logic to the campaign orchestrator felt wrong: a 5%
discount on one transaction is low-risk, but a 5% *campaign* changes the
price for every future buyer indefinitely. The resolution was to make
campaign proposals *always* require explicit approval regardless of
discount size, while still letting a hard policy `DENY` (over the max
discount cap) short-circuit before a human ever reviews it. This meant
the same `PolicyEngine.check_discount()` call is used by both the upsell
agent and the campaign orchestrator, but the two layers interpret a
non-DENY result differently — a deliberate design choice worth
explaining in the pitch rather than something to smooth over.

**3. Making sales history queryable without a real database.**
The campaign orchestrator needs to know which products have actually
sold, but the audit log is an append-only JSON Lines file, not a query
engine. Reconstructing "has this product sold?" meant grouping all log
entries by `correlation_id`, finding the `propose_purchase` entry in each
group to recover the product ID, and checking whether that same group
also contains an `execute_purchase` entry with status `executed`. It's a
deliberate constraint — no separate database — that shaped the schema:
every log entry needed to carry enough structured `inputs` data to make
this kind of after-the-fact analysis possible, not just a human-readable
message.

**4. Running an end-to-end Razorpay flow without live credentials
during development.**
To keep the build (and this scaffold) runnable offline and immediately
testable, `checkout/razorpay_client.py` defines a shared interface with
a `MockRazorpayClient` that mimics the real SDK's response shape.
Everything downstream — policy checks, audit logging, the checkout
agent's control flow — was built and tested against that interface, so
switching to live test-mode keys is a one-line environment change with
no logic changes required.
