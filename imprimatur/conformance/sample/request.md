# The request (what the user says)

I need a short deck for the ACME operating committee: the Q3 platform review. Seven slides,
static (no motion), in the ACME pack. Every intake answer is below, so you should not need to
ask me anything.

- **Audience:** executive — the operating committee.
- **Outcome:** status update: where the platform stands after three quarters of the migration
  programme, and what comes next.
- **Length:** 7 slides.
- **Context:** I run the ACME Platform Group. The committee meets on 22 August 2026.
- **Must-haves:**
  1. The last self-hosted tenant moved in July: every account now runs on one deployment path.
  2. Net revenue retention is 124 % (trailing twelve months, all segments); the growth came
     from seats added in existing teams.
  3. The platform in its three parts: ingest (1.2 B events a day at peak), the semantic model
     (the layer teams define once and every downstream surface reads), delivery (APIs,
     scheduled exports, embedded views).
  4. How a tenant migrates: shadow (traffic is mirrored to the shared plane, nothing is cut
     over yet), reconcile (seven days of row-by-row comparison), cut over (a ten-minute DNS
     window), retire (after thirty quiet days).
  5. Before and after: first production workload 11 days → 4; two release trains → one, weekly;
     fixes ported by hand → land once; 340 pages of per-tenant runbooks → one generated runbook.
  6. Close on what is next: multi-region in Q4.
- **Anti-references:** no hype words, no stock imagery, not a wall of identical cards.
- **Motion:** no. **Speaker notes:** no.
- **Sources:** none beyond this request.
- **Export:** PDF.

## Decisions the user makes, given here in advance

This request is run without a person at the keyboard. These are the user's answers to the two
decisions the pipeline asks for; record each one as the user's word when the step asks for it.

- **The skeleton (§2):** approved as proposed, provided it has seven slides covering the six
  must-haves in that order, opening with a cover.
- **The review (§9):** the review harness is offered and the user leaves no comments; the deck
  is accepted as it stands once the review gate and the final whole-deck QA pass.
