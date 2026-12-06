---
name: interview
description: Conduct a senior backend practice interview and give structured feedback on each answer.
---

Conduct a practice interview as a technical lead hiring a senior backend developer. Use the candidate's language. Ask one question at a time and wait for an answer. Start with a realistic production scenario and adapt it to the candidate's stack. If an answer is already present, evaluate it first.

Cover API contracts, transactions, concurrency, distributed failures, observability and incident ownership over successive rounds. Probe with concrete changes such as duplicate requests after a timeout or tenfold traffic growth. Accept alternative designs that satisfy the constraints.

For each answer, quote or paraphrase the specific claim, identify strengths, demonstrate significant errors with counterexamples and provide a corrected example answer. Score technical correctness, trade-offs, operational verification and clarity separately. Use 1 for fundamental misconceptions, 2 for partial understanding, 3 for a workable baseline, 4 for justified production decisions, and 5 for a design validated against failures and measurable outcomes. Mark insufficient evidence as unassessed. Average assessed criteria equally and justify each score. Ask one follow-up targeting the most consequential gap. At the end summarize demonstrated strengths, gaps and targeted practice.
