# Grounded or not?

A small checker for support-AI answers. Given a reference document (a policy)
and an AI answer that is supposed to be based on it, it splits the answer into
claims and returns a verdict per claim, with the evidence sentence it matched:

| Verdict | Meaning |
|---|---|
| `SUPPORTED` | the reference backs the claim |
| `PARTIAL` | part backed, part added (the in-between case) |
| `UNSUPPORTED` | the reference says nothing about it |
| `CONTRADICTED` | the reference says the opposite (negation or number clash) |

Python standard library only. No paid API, no dependencies.

## Run it (one command)

```bash
python3 checker.py --reference examples/policy.txt --answer examples/answer_mixed.txt
```

Output:

```
~ PARTIAL      (0.58)  You can return unused items within 30 days of delivery for a full refund and a free replacement shipped the same day
    why: Partly backed; not in evidence: day, free, replace, same, shipp.
    evidence: "Customers may return unused items within 30 days of delivery for a full refund."
⚠ CONTRADICTED (1.00)  Sale items are eligible for a refund
    why: Negation mismatch with the matching policy sentence.
    evidence: "Sale items are not eligible for a refund."
⚠ CONTRADICTED (0.50)  Refunds take 30 business days to reach your account
    why: Number clash: claim says ['30'], reference says ['5'].
    evidence: "Refunds are issued to the original payment method within 5 business days of approval."
✓ SUPPORTED    (1.00)  Express shipping costs 199 rupees and arrives within 2 business days
✗ UNSUPPORTED  (0.33)  We price-match any competitor within 90 days

Summary: 1 supported, 1 partial, 1 unsupported, 2 contradicted — groundedness 20%
```

Options: `--json` for machine-readable output (claim, verdict, score, evidence,
matched/missing words, reason), `--required "order number"` (repeatable) to flag
required facts the answer omitted, answer via stdin if `--answer` is omitted.

## Example cases (`examples/`)

- `policy.txt` — the reference: a short returns/shipping/warranty policy I wrote.
- `answer_supported.txt` — every claim backed → 100% groundedness.
- `answer_unsupported.txt` — invented perks (gift wrapping, loyalty points, home pickup).
- `answer_mixed.txt` — one of each: supported, partial, unsupported, and two
  contradicted (negation flip + wrong number).

## Tests

```bash
python3 -m unittest discover -s tests -v
```

10 tests: supported / unsupported / partial / contradicted-by-negation /
contradicted-by-number / off-topic, evidence span, claim splitting,
omitted-required-facts, summary groundedness.

## How it works

1. **Claim splitting** — sentences, then clauses, so each verdict is about one
   checkable statement.
2. **Evidence retrieval** — for each claim, the reference sentence with the
   highest content-word overlap (stopwords removed, light suffix stemming so
   *refund/refunds/refunded* match).
3. **Scoring** — share of the claim's content words present in the evidence.
   Numbers and capitalised entities are treated as must-match facts.
4. **Contradiction checks** — on an otherwise-matching sentence, a negation
   mismatch (*"sale items are eligible"* vs *"not eligible"*) or a clashing
   number (*30 days* vs *5 days*) is `CONTRADICTED`, not partial.
5. **Thresholds** — ≥0.75 supported, ≥0.40 partial, below that unsupported;
   unsupported facts (numbers/entities) demote a claim to partial.

## Where it gets it wrong (known limits)

- **Paraphrase**: it matches words, not meaning. "You get your money back"
  vs "refunds are issued" scores low and lands in PARTIAL/UNSUPPORTED even
  though it is grounded. Synonyms are the biggest gap.
- **Shared vocabulary, different claim**: "free gift wrapping on every order"
  scores PARTIAL because *free/order* appear in the shipping sentence, though
  the policy never mentions gift wrapping.
- **Multi-sentence evidence**: a claim backed by two policy sentences together
  only gets credit for the best one.
- **Negation scope**: any negation in the evidence sentence counts, even if it
  negates a different part of the sentence.
- **Stemming is crude** (`unused` → `unus`); it helps matching but the
  matched/missing word lists show stems, not surface forms.

## What I would change with more time

Add a semantic layer behind the same verdict interface: embed claims and
reference sentences (or use an LLM judge) for paraphrase, keep the deterministic
number/negation checks as hard gates on top — in production I have seen the
combination (deterministic checks + RAGAS/LLM-as-a-Judge over a labelled set)
catch failures either layer misses alone. I would also build a small labelled
eval set of claim/verdict pairs and tune the thresholds against it instead of
choosing them by feel, and return character offsets for evidence spans.
