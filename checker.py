#!/usr/bin/env python3
"""Grounded or not? — a small, deterministic checker.

Given a reference document (e.g. a support policy) and an AI answer that is
supposed to be based on it, split the answer into claims and give a verdict
per claim:

    SUPPORTED     the reference backs the claim
    PARTIAL       some of the claim is backed, some is not (in between)
    UNSUPPORTED   the reference says nothing about it
    CONTRADICTED  the reference says the opposite (negation / number clash)

No paid API, no dependencies — Python standard library only.

How it works (deliberately simple and followable):
  1. Split the answer into claims (sentences, then clauses on ';' / ' and ').
  2. For each claim, find the reference sentence with the best token overlap.
  3. Score = share of the claim's content words found in that sentence,
     with numbers and capitalised entities treated as must-match facts.
  4. Negation mismatch or a clashing number on an otherwise-matching
     sentence -> CONTRADICTED.
  5. Thresholds turn the score into a verdict, and the best-matching
     reference sentence is returned as the evidence span.

Usage:
    python3 checker.py --reference examples/policy.txt \
                       --answer examples/answer_mixed.txt
    python3 checker.py --reference policy.txt --answer answer.txt --json
    echo "Refunds take 5 days." | python3 checker.py --reference policy.txt
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from dataclasses import asdict, dataclass

STOPWORDS = {
    "a", "an", "the", "is", "are", "was", "were", "be", "been", "being",
    "to", "of", "in", "on", "for", "with", "and", "or", "but", "if", "then",
    "you", "your", "we", "our", "it", "its", "this", "that", "these", "those",
    "can", "will", "would", "should", "may", "might", "do", "does", "did",
    "have", "has", "had", "at", "by", "from", "as", "into", "about", "over",
    "after", "before", "within", "per", "via", "so", "than", "too", "very",
    "just", "also", "only", "any", "all", "each", "every", "there", "here",
    "what", "when", "where", "who", "how", "i", "me", "my", "they", "them",
}

NEGATIONS = {
    "not", "no", "never", "cannot", "can't", "won't", "don't", "doesn't",
    "isn't", "aren't", "without", "none", "neither", "nor", "non-refundable",
    "ineligible", "excluded", "prohibited", "unavailable",
}

# Light stemming: strip common suffixes so refund/refunds/refunded match.
_SUFFIXES = ("ing", "edly", "ed", "es", "s", "ly", "ment", "ments", "tion", "tions")


def stem(word: str) -> str:
    w = word.lower().strip("'")
    for suf in _SUFFIXES:
        if len(w) > len(suf) + 3 and w.endswith(suf):
            return w[: -len(suf)]
    return w


def tokens(text: str) -> list[str]:
    return re.findall(r"[a-z0-9][a-z0-9'%-]*", text.lower())


def content_words(text: str) -> set[str]:
    return {stem(t) for t in tokens(text) if t not in STOPWORDS and len(t) > 2}


def numbers(text: str) -> set[str]:
    """Numbers are facts: '5 days' vs '30 days' is a different claim."""
    return set(re.findall(r"\d+(?:\.\d+)?", text))


def entities(text: str) -> set[str]:
    """Capitalised words mid-sentence (product names, places, plans)."""
    words = re.findall(r"(?<=[a-z] )[A-Z][a-zA-Z]+", text)
    return {w.lower() for w in words}


def split_claims(answer: str) -> list[str]:
    """Sentences, then clauses — one verdict per checkable statement."""
    claims: list[str] = []
    for sentence in re.split(r"(?<=[.!?])\s+", answer.strip()):
        sentence = sentence.strip(" \n\t-•")
        if not sentence:
            continue
        parts = re.split(r";\s+|,\s+and\s+|\s+and\s+(?=[a-z]+ (?:is|are|will|can|takes?|costs?)\b)", sentence)
        for part in parts:
            part = part.strip(" .")
            if len(part.split()) >= 3:  # skip fragments like "Thanks!"
                claims.append(part)
    return claims


def split_reference(reference: str) -> list[str]:
    sentences = re.split(r"(?<=[.!?])\s+|\n+", reference.strip())
    return [s.strip(" -•") for s in sentences if len(s.strip().split()) >= 3]


@dataclass
class ClaimVerdict:
    claim: str
    verdict: str            # SUPPORTED | PARTIAL | UNSUPPORTED | CONTRADICTED
    score: float            # 0..1 content-word overlap with best evidence
    evidence: str | None    # best-matching reference sentence (the span)
    matched: list[str]
    missing: list[str]      # claim words/numbers/entities not in evidence
    reason: str


def check_claim(claim: str, ref_sentences: list[str]) -> ClaimVerdict:
    claim_words = content_words(claim)
    claim_numbers = numbers(claim)
    claim_entities = entities(claim)
    claim_negated = bool(set(tokens(claim)) & NEGATIONS)

    best, best_score, best_matched = None, 0.0, set()
    for sentence in ref_sentences:
        ref_words = content_words(sentence)
        if not claim_words:
            continue
        matched = claim_words & ref_words
        score = len(matched) / len(claim_words)
        if score > best_score:
            best, best_score, best_matched = sentence, score, matched

    missing = sorted(claim_words - best_matched)
    if best is None or best_score < 0.25:
        return ClaimVerdict(claim, "UNSUPPORTED", round(best_score, 2), best,
                            sorted(best_matched), missing,
                            "Reference says nothing close to this.")

    ref_numbers = numbers(best)
    ref_negated = bool(set(tokens(best)) & NEGATIONS)

    # A clashing number on an otherwise-matching sentence is a contradiction,
    # not a partial: the policy says one figure, the answer says another.
    number_clash = bool(claim_numbers and ref_numbers
                        and not claim_numbers <= ref_numbers)
    negation_clash = claim_negated != ref_negated

    if best_score >= 0.5 and (number_clash or negation_clash):
        why = (f"Number clash: claim says {sorted(claim_numbers)}, "
               f"reference says {sorted(ref_numbers)}." if number_clash
               else "Negation mismatch with the matching policy sentence.")
        return ClaimVerdict(claim, "CONTRADICTED", round(best_score, 2), best,
                            sorted(best_matched), missing, why)

    unsupported_facts = sorted(
        (claim_numbers - ref_numbers) |
        {e for e in claim_entities if e not in best.lower()})

    if best_score >= 0.75 and not unsupported_facts:
        verdict, reason = "SUPPORTED", "Claim words are backed by the evidence sentence."
    elif best_score >= 0.4:
        verdict = "PARTIAL"
        reason = ("Partly backed; not in evidence: "
                  + ", ".join(missing + unsupported_facts) + ".")
    else:
        verdict, reason = "UNSUPPORTED", "Only weak overlap with the reference."

    return ClaimVerdict(claim, verdict, round(best_score, 2), best,
                        sorted(best_matched),
                        missing + unsupported_facts, reason)


def check(reference: str, answer: str) -> list[ClaimVerdict]:
    ref_sentences = split_reference(reference)
    return [check_claim(c, ref_sentences) for c in split_claims(answer)]


def omitted_facts(reference: str, answer: str, required: list[str]) -> list[str]:
    """Optional stretch: required facts the answer never mentions."""
    answer_words = content_words(answer)
    return [r for r in required
            if not content_words(r) <= answer_words
            and r.lower() not in answer.lower()]


def summarise(verdicts: list[ClaimVerdict]) -> dict:
    counts = {v: 0 for v in ("SUPPORTED", "PARTIAL", "UNSUPPORTED", "CONTRADICTED")}
    for v in verdicts:
        counts[v.verdict] += 1
    total = len(verdicts) or 1
    counts["groundedness"] = round(counts["SUPPORTED"] / total, 2)
    return counts


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Grounded or not? Check an AI answer against a reference document.")
    parser.add_argument("--reference", required=True, help="path to reference/policy text")
    parser.add_argument("--answer", help="path to answer text (default: read stdin)")
    parser.add_argument("--json", action="store_true", help="machine-readable output")
    parser.add_argument("--required", action="append", default=[],
                        help="required fact the answer must mention (repeatable)")
    args = parser.parse_args(argv)

    with open(args.reference, encoding="utf-8") as fh:
        reference = fh.read()
    if args.answer:
        with open(args.answer, encoding="utf-8") as fh:
            answer = fh.read()
    else:
        answer = sys.stdin.read()

    verdicts = check(reference, answer)
    summary = summarise(verdicts)
    omitted = omitted_facts(reference, answer, args.required)

    if args.json:
        print(json.dumps({"claims": [asdict(v) for v in verdicts],
                          "summary": summary, "omitted_required": omitted},
                         indent=2))
        return 0

    icons = {"SUPPORTED": "✓", "PARTIAL": "~", "UNSUPPORTED": "✗", "CONTRADICTED": "⚠"}
    for v in verdicts:
        print(f"{icons[v.verdict]} {v.verdict:<12} ({v.score:.2f})  {v.claim}")
        print(f"    why: {v.reason}")
        if v.evidence:
            print(f"    evidence: \"{v.evidence}\"")
    if omitted:
        print(f"\nOmitted required facts: {', '.join(omitted)}")
    print(f"\nSummary: {summary['SUPPORTED']} supported, {summary['PARTIAL']} partial, "
          f"{summary['UNSUPPORTED']} unsupported, {summary['CONTRADICTED']} contradicted "
          f"— groundedness {summary['groundedness']:.0%}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
