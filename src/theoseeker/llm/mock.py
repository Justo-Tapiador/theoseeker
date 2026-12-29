"""Deterministic offline provider used for tests and demos.

``MockLLM`` lets the entire discovery pipeline run — decomposition, graph
building, convergence, generalization, validation — with zero API calls. It
inspects the requested schema and returns mathematically sensible, fully
deterministic JSON. This is what makes TheoSeeker's test suite fast, free and
reproducible, and what lets a new user try the workbench before owning any
API key.

v0.2: the mock is **domain-aware**. It recognises the theorem being processed
(by keywords in the prompt) and returns the decomposition that theorem's
proof actually has, so the offline demo exhibits *genuine* convergences
instead of boilerplate agreeing with itself:

* real analysis — Bolzano-Weierstrass and Heine-Cantor both cite the lemma
  "a bounded sequence in a compact metric space has a convergent
  subsequence"; Heine-Cantor and the compact-image theorem share the
  hypothesis "K is a compact metric space";
* number theory — the sum-of-odds proof expands ``k^2 - (k-1)^2`` while the
  difference-of-squares proof factors it: two writings of one identity, which
  the symbolic canonicalizer recognises as the *same* node;
* primes — all four proofs cite "every integer n >= 2 has a prime divisor".

Its generalization candidates are chosen so that every validation outcome is
demonstrated honestly: a symbolically proven identity, a symbolically refuted
one (with witness), an equivalence whose converse is left open by an
incomplete proof, a restatement of a known theorem (caught by the novelty
check) and an adversarially refuted claim.
"""

from __future__ import annotations

import re
from typing import Any

from theoseeker.llm.base import LLMProvider
from theoseeker.llm.response_parser import validate_schema

_BW_LEMMA = "A bounded sequence in a compact metric space has a convergent subsequence."
_DIVISOR_LEMMA = "Every integer n >= 2 has a prime divisor."


def _step(sid: str, statement: str, deps: list[str], kind: str, justification: str) -> dict[str, Any]:
    return {
        "id": sid,
        "statement": statement,
        "dependencies": deps,
        "justification": justification,
        "justification_type": kind,
    }


def _generic_steps(text: str) -> list[dict[str, Any]]:
    """Fallback decomposition for proofs the mock does not recognise."""
    first_line = text.strip().splitlines()[0] if text.strip() else "Proof."
    return [
        _step("S1", "The hypotheses of the theorem are fixed.", [], "assumption", "Assumption"),
        _step("S2", "Relevant definitions of the domain are applied.", ["S1"], "definition", "Definition"),
        _step("S3", "An auxiliary result is invoked to reduce the problem.", ["S2"], "lemma", "Known lemma"),
        _step(
            "S4",
            "Compactness is used to extract finite information from an infinite setting.",
            ["S3"],
            "lemma",
            "Compactness argument",
        ),
        _step(
            "S5", f"The conclusion follows: {first_line}", ["S4"], "previous_step", "Chain of previous steps"
        ),
    ]


_DECOMPOSITIONS: list[tuple[tuple[str, ...], list[dict[str, Any]]]] = [
    (
        ("bolzano", "weierstrass"),
        [
            _step(
                "S1",
                "The bounded sequence (x_n) lies in some closed interval I_1.",
                [],
                "definition",
                "Setting",
            ),
            _step(
                "S2",
                "At least one half of an interval containing infinitely many terms of the sequence "
                "still contains infinitely many terms.",
                ["S1"],
                "algebra",
                "Pigeonhole on two halves",
            ),
            _step(
                "S3",
                "Nested closed intervals I_1 superset I_2 superset ... with "
                "|I_n| = |I_1| / 2^(n-1) are obtained.",
                ["S2"],
                "previous_step",
                "Iterating the halving",
            ),
            _step(
                "S4",
                "By completeness of the real numbers, nested closed intervals whose lengths tend to "
                "zero have exactly one common point x.",
                ["S3"],
                "theorem",
                "Nested interval property",
            ),
            _step(
                "S5",
                _BW_LEMMA,
                ["S4", "S2"],
                "lemma",
                "Choose x_{n_k} in I_k with n_k increasing (subsequence extraction)",
            ),
            _step(
                "S6",
                "Therefore every bounded sequence of real numbers has a convergent subsequence.",
                ["S5"],
                "previous_step",
                "Conclusion",
            ),
        ],
    ),
    (
        ("heine", "uniformly continuous", "uniform continuity"),
        [
            _step(
                "S1",
                "Suppose f is not uniformly continuous: there are eps > 0 and sequences x_n, y_n in K "
                "with d(x_n, y_n) -> 0 but d(f(x_n), f(y_n)) >= eps.",
                [],
                "assumption",
                "Negation",
            ),
            _step(
                "S2",
                _BW_LEMMA,
                ["S1"],
                "lemma",
                "Applied to (x_n): x_{n_k} -> x in K (Bolzano-Weierstrass in compact spaces)",
            ),
            _step(
                "S3",
                "Since d(x_n, y_n) -> 0, the companion sequence y_{n_k} converges to the same x.",
                ["S2"],
                "algebra",
                "Triangle inequality",
            ),
            _step(
                "S4",
                "f is continuous at x, hence f(x_{n_k}) -> f(x) and f(y_{n_k}) -> f(x).",
                ["S3"],
                "definition",
                "Continuity",
            ),
            _step(
                "S5",
                "Then d(f(x_{n_k}), f(y_{n_k})) -> 0, contradicting d(f(x_n), f(y_n)) >= eps. "
                "Hence f is uniformly continuous.",
                ["S4", "S1"],
                "previous_step",
                "Contradiction",
            ),
        ],
    ),
    (
        ("continuous image", "image of a compact", "compact image"),
        [
            # The sequential proof of the compact-image theorem: it uses
            # exactly the same subsequence lemma as the other two proofs,
            # which is the convergence the methodology predicts.
            _step(
                "S1",
                "Let (y_n) be a sequence in the image f(X); write y_n = f(x_n) with x_n in X.",
                [],
                "assumption",
                "Setting",
            ),
            _step("S2", _BW_LEMMA, ["S1"], "lemma", "Sequential compactness of the compact space X"),
            _step(
                "S3",
                "x_{n_k} -> x for some x in X, and y_{n_k} = f(x_{n_k}) -> f(x) in f(X) because f "
                "is continuous.",
                ["S2"],
                "definition",
                "Continuity",
            ),
            _step(
                "S4",
                "Every sequence in f(X) has a subsequence converging inside f(X): f(X) is "
                "sequentially compact, hence compact.",
                ["S3"],
                "previous_step",
                "Conclusion",
            ),
        ],
    ),
    (
        ("odd",),
        [
            _step("S1", "k^2 - (k-1)^2 = 2k - 1", [], "algebra", "Expanding a difference of squares"),
            _step("S2", "sum_{k=1}^{n} (k^2 - (k-1)^2) = n^2 - 0^2", ["S1"], "algebra", "Telescoping"),
            _step("S3", "Therefore 1 + 3 + 5 + ... + (2n - 1) = n^2.", ["S2"], "previous_step", "Conclusion"),
        ],
    ),
    (
        ("difference of squares",),
        [
            _step("S1", "a^2 - b^2 = (a - b)(a + b)", [], "algebra", "Difference of squares"),
            _step(
                "S2",
                "k^2 - (k-1)^2 = (k - (k-1))(k + (k-1))",
                ["S1"],
                "algebra",
                "Specializing a = k, b = k-1",
            ),
            _step(
                "S3",
                "Consecutive squares differ by the odd number 2k - 1: the engine of every "
                "telescoping sum of odd numbers.",
                ["S2"],
                "previous_step",
                "Conclusion",
            ),
        ],
    ),
    (
        ("gauss", "first n", "first n positive integers", "1 + 2 + ... + n"),
        [
            _step("S1", "k + (n + 1 - k) = n + 1", [], "algebra", "Pairing"),
            _step(
                "S2",
                "Pairing k with n + 1 - k gives sum_{k=1}^{n} k = n(n + 1)/2.",
                ["S1"],
                "lemma",
                "Gauss pairing",
            ),
            _step("S3", "Therefore 1 + 2 + ... + n = n(n + 1)/2.", ["S2"], "previous_step", "Conclusion"),
        ],
    ),
    (
        ("greater than one", "prime divisor"),
        [
            _step("S1", "Every integer n >= 2 has a prime divisor.", [], "lemma", "Strong induction on n"),
            _step(
                "S2",
                "If n is prime it is its own prime divisor; otherwise n = ab with 1 < a, b < n.",
                ["S1"],
                "previous_step",
                "Case split",
            ),
            _step(
                "S3",
                "By induction the smaller factor a has a prime divisor, which divides n.",
                ["S2"],
                "previous_step",
                "Conclusion",
            ),
        ],
    ),
    (
        ("infinitude", "euclid"),
        [
            _step("S1", "Suppose p_1, ..., p_r are all the primes.", [], "assumption", "Supposition"),
            _step("S2", "Let N = p_1 * p_2 * ... * p_r + 1.", ["S1"], "algebra", "Euclid's construction"),
            _step(
                "S3", _DIVISOR_LEMMA + " So N has a prime divisor q.", ["S2"], "lemma", "Prime divisor lemma"
            ),
            _step(
                "S4",
                "q is not any of the p_i, since dividing p_i into N leaves remainder 1.",
                ["S3"],
                "algebra",
                "Remainder 1",
            ),
            _step(
                "S5",
                "This contradicts that p_1, ..., p_r were all the primes; hence there are infinitely "
                "many primes.",
                ["S4"],
                "previous_step",
                "Contradiction",
            ),
        ],
    ),
    (
        ("three modulo four", "4k + 3", "4k+3", "3 (mod 4)", "3 mod 4"),
        [
            _step(
                "S1",
                "Suppose p_1, ..., p_r are all the primes congruent to 3 (mod 4).",
                [],
                "assumption",
                "Supposition",
            ),
            _step("S2", "Let N = 4 * p_1 * ... * p_r - 1.", ["S1"], "algebra", "Euclid-type construction"),
            _step(
                "S3", _DIVISOR_LEMMA + " So N has a prime divisor q.", ["S2"], "lemma", "Prime divisor lemma"
            ),
            _step(
                "S4",
                "A product of integers congruent to 1 (mod 4) is congruent to 1 (mod 4).",
                ["S2"],
                "algebra",
                "Closure of 1 (mod 4) under products",
            ),
            _step(
                "S5",
                "N is congruent to 3 (mod 4), so q cannot be congruent to 1 (mod 4) by the closure "
                "fact; hence q = 3 or q is congruent to 3 (mod 4).",
                ["S4", "S3"],
                "previous_step",
                "Parity of prime factors",
            ),
            _step(
                "S6",
                "q is not among the p_i (N leaves remainder -1 mod p_i): a contradiction, so there are "
                "infinitely many primes 3 (mod 4).",
                ["S5"],
                "previous_step",
                "Contradiction",
            ),
        ],
    ),
    (
        ("two modulo three", "3k + 2", "3k+2", "2 (mod 3)", "2 mod 3"),
        [
            _step(
                "S1",
                "Suppose p_1, ..., p_r are all the primes congruent to 2 (mod 3).",
                [],
                "assumption",
                "Supposition",
            ),
            _step("S2", "Let N = 3 * p_1 * ... * p_r - 1.", ["S1"], "algebra", "Euclid-type construction"),
            _step(
                "S3", _DIVISOR_LEMMA + " So N has a prime divisor q.", ["S2"], "lemma", "Prime divisor lemma"
            ),
            _step(
                "S4",
                "A product of integers congruent to 1 (mod 3) is congruent to 1 (mod 3).",
                ["S2"],
                "algebra",
                "Closure of 1 (mod 3) under products",
            ),
            _step(
                "S5",
                "N is congruent to 2 (mod 3), so q is 2 or congruent to 2 (mod 3).",
                ["S4", "S3"],
                "previous_step",
                "Residue of prime factors",
            ),
            _step(
                "S6",
                "q is not among the p_i: a contradiction, so there are infinitely many primes 2 (mod 3).",
                ["S5"],
                "previous_step",
                "Contradiction",
            ),
        ],
    ),
]


_THEOREM_LINE = re.compile(r"THEOREM:\s*(.+)")


def _steps_for(text: str) -> list[dict[str, Any]]:
    """Pick the canned decomposition matching the theorem being decomposed.

    Routing looks at the ``THEOREM:`` line of the prompt first (the theorem's
    name is unambiguous), then falls back to keywords anywhere in the prompt,
    then to the generic chain.
    """
    name_line = _THEOREM_LINE.search(text)
    name = name_line.group(1).lower() if name_line else ""
    lowered = text.lower()
    for keywords, steps in _DECOMPOSITIONS:
        if name and any(k in name for k in keywords):
            return [dict(s) for s in steps]
    for keywords, steps in _DECOMPOSITIONS:
        if any(k in lowered for k in keywords):
            return [dict(s) for s in steps]
    return _generic_steps(text)


# --- canned generalization candidates ----------------------------------------

_COMPACT_IFF = "A metric space is compact if and only if it is complete and totally bounded."
_COMPACT_BOUNDED = (
    "Every continuous function from a compact metric space to an arbitrary metric space is bounded."
)
_CUBES = "for all n >= 1: sum_{k=1}^{n} k^3 = (n(n+1)/2)^2"
_FAKE_SQUARES = "for all n >= 1: sum_{k=1}^{n} k^2 = (n(n+1)/2)^2"
_PRIME_1_MOD_4 = "There are infinitely many primes congruent to 1 (mod 4)."
_FAKE_DIVISOR = "Every integer n >= 2 has a prime divisor congruent to 3 (mod 4)."


def _candidate(
    statement: str,
    hypotheses: list[str],
    level: str,
    shared: list[str],
    strategy: str,
    counterexamples: list[str] | None = None,
) -> dict[str, Any]:
    return {
        "statement": statement,
        "hypotheses": hypotheses,
        "conclusion": statement,
        "generalization_level": level,
        "source_theorems": [],
        "shared_nodes": shared,
        "proof_strategy": strategy,
        "possible_counterexamples": counterexamples or [],
        "status": "conjecture",
    }


_THEOREMS_BLOCK = re.compile(r"KNOWN THEOREMS:\s*(.*?)\n\s*\n\s*SHARED STRUCTURES", re.DOTALL)


def _candidates_for(prompt: str) -> tuple[str, list[dict[str, Any]]]:
    # Route on the theorems actually analysed, not on the domain's concept
    # list ("prime number" is a number-theory concept even for telescoping sums).
    block = _THEOREMS_BLOCK.search(prompt)
    lowered = (block.group(1) if block else prompt).lower()
    if "prime" in lowered or "euclid" in lowered:
        return (
            "Every Euclid-type proof supposes a complete finite list of primes of a class, builds an "
            "integer N that avoids them all (a product plus or minus one), extracts a prime divisor of N "
            "with the divisor lemma, and derives a contradiction.",
            [
                _candidate(
                    # phrased exactly like the library theorem, so the novelty
                    # check recognises the restatement
                    "Every integer n with n >= 2 has at least one prime divisor; that is, "
                    "there exists a prime p such that p divides n.",
                    [],
                    "structure",
                    ["every integer n >= 2 has a prime divisor"],
                    "Strong induction: a prime is its own divisor; a composite has a smaller factor.",
                ),
                _candidate(
                    _PRIME_1_MOD_4,
                    [],
                    "object",
                    ["euclid construction", "prime divisor lemma"],
                    "Consider m^2 + 1 for growing m: its prime divisors are 2 or 1 (mod 4). Needs the "
                    "quadratic-residue fact, outside the elementary fragment.",
                    [
                        "Only finitely many primes 1 (mod 4) would make every large m^2 + 1 "
                        "a power of 2 times primes 3 (mod 4)"
                    ],
                ),
                _candidate(
                    _FAKE_DIVISOR,
                    [],
                    "condition",
                    ["prime divisor lemma"],
                    "Try to force the extracted divisor into a residue class without the closure fact.",
                    ["n = 5"],
                ),
            ],
        )
    if any(k in lowered for k in ("odd", "difference of squares", "gauss", "number theory", "telescoping")):
        return (
            "Each closed form is a telescoping sum whose summand is a difference of consecutive values: "
            "f(k) = F(k) - F(k-1).",
            [
                _candidate(
                    _CUBES,
                    ["n is a positive integer"],
                    "structure",
                    ["difference of squares", "telescoping"],
                    "Write k^3 as a combination of telescoping differences of fourth powers.",
                ),
                _candidate(
                    _FAKE_SQUARES,
                    ["n is a positive integer"],
                    "object",
                    ["telescoping"],
                    "Guess: the sum of squares is the square of the sum. Test the induction step.",
                    ["n = 2"],
                ),
            ],
        )
    if "real analysis" in lowered or "compact" in lowered or "metric" in lowered:
        return (
            "All analysed proofs extract finite information from an infinite setting via compactness "
            "(convergent subsequences or finite subcovers).",
            [
                _candidate(
                    _COMPACT_IFF,
                    ["(K, d) is a metric space"],
                    "structure",
                    ["compactness", _BW_LEMMA],
                    "Forward: compactness gives finite subcovers of epsilon-ball covers (total boundedness) "
                    "and convergent subsequences of Cauchy sequences (completeness). Backward: a diagonal "
                    "subsequence extraction over a decreasing sequence of epsilon-nets.",
                    [
                        "An infinite set with the discrete metric: complete, not totally bounded",
                        "The rational numbers in [0,1]: totally bounded, not complete",
                    ],
                ),
                _candidate(
                    _COMPACT_BOUNDED,
                    ["K is a compact metric space", "f: K -> Y is continuous"],
                    "object",
                    ["compactness", "continuous image"],
                    "The continuous image of a compact set is compact; compact subsets of a metric space "
                    "are totally bounded, hence bounded.",
                    ["Non-compact domains admit unbounded continuous functions"],
                ),
            ],
        )
    return (
        "The proofs share an algebraic identity that cancels across the steps.",
        [
            _candidate(
                "for all a, b: (a + b)^2 = a^2 + 2ab + b^2",
                [],
                "structure",
                ["algebraic identity"],
                "Expand the product.",
            )
        ],
    )


# Canned high-confidence counterexamples for claims the mock "knows" to be false.
_KNOWN_FALSE: dict[str, str] = {
    "prime divisor congruent to 3 (mod 4)": (
        "n = 5: the only prime divisor of 5 is 5, which is congruent to 1 (mod 4)"
    ),
}


class MockLLM(LLMProvider):
    """Offline provider returning deterministic, schema-valid responses."""

    name = "mock"

    def __init__(self) -> None:
        self.calls = 0
        self.last_system_prompt: str = ""
        self.last_user_prompt: str = ""
        self.last_schema: str = ""

    def available(self) -> bool:
        return True

    def test_connection(self) -> tuple[bool, str]:
        return True, "MockLLM: offline provider, always ready (no network calls)"

    def ask(self, system_prompt: str, user_prompt: str, *, schema: str = "") -> dict[str, Any]:
        self.calls += 1
        self.last_system_prompt = system_prompt
        self.last_user_prompt = user_prompt
        self.last_schema = schema
        if schema == "decompose_proof":
            payload = self._decompose(user_prompt)
        elif schema == "propose_generalization":
            payload = self._generalize(user_prompt)
        elif schema == "find_counterexamples":
            payload = self._counterexamples(user_prompt)
        elif schema == "generate_proof":
            payload = self._proof(user_prompt)
        else:
            payload = {"result": "mock"}
        # The mock exercises the same validation path as real providers.
        return validate_schema(payload, schema)

    # --- schema-specific payloads ------------------------------------------

    def _decompose(self, user_prompt: str) -> dict[str, Any]:
        return {
            "steps": _steps_for(user_prompt),
            "missing_justifications": [],
            "open_questions": [],
        }

    def _generalize(self, user_prompt: str) -> dict[str, Any]:
        shared_structure, candidates = _candidates_for(user_prompt)
        return {"shared_structure": shared_structure, "candidates": candidates}

    def _counterexamples(self, user_prompt: str) -> dict[str, Any]:
        for fragment, description in _KNOWN_FALSE.items():
            if fragment in user_prompt:
                return {
                    "verdict": "refuted",
                    "counterexamples": [
                        {
                            "description": description,
                            "reasoning": "The smallest integer whose prime divisors all avoid the "
                            "claimed residue class.",
                            "confidence": "high",
                        }
                    ],
                    "notes": "Concrete minimal instance checked by hand.",
                }
        return {
            "verdict": "not_refuted",
            "counterexamples": [],
            "notes": "Mock provider: no refutation attempted.",
        }

    def _proof(self, user_prompt: str) -> dict[str, Any]:
        # The converse of the metric characterization of compactness needs a
        # diagonal argument the mock honestly declines to fake.
        if "backward (right implies left)" in user_prompt and "compact" in user_prompt:
            return {
                "proof_complete": False,
                "steps": [
                    {
                        "id": "S1",
                        "statement": "Assume K is complete and totally bounded.",
                        "justification": "Assumption",
                        "justification_type": "assumption",
                    },
                    {
                        "id": "S2",
                        "statement": "Take a sequence in K and extract a subsequence that is "
                        "Cauchy using a nested family of epsilon-nets.",
                        "dependencies": ["S1"],
                        "justification": "Diagonal extraction",
                        "justification_type": "previous_step",
                    },
                ],
                "gaps": [
                    "Turning the Cauchy subsequence into a convergent one uses completeness; the "
                    "epsilon-net extraction for every sequence simultaneously (sequential compactness "
                    "from total boundedness) is not established."
                ],
            }
        if "infinitely many primes congruent to 1" in user_prompt:
            # Needs the quadratic-residue fact about divisors of m^2 + 1: the
            # mock declines to fake a complete proof.
            return {
                "proof_complete": False,
                "steps": [
                    {
                        "id": "S1",
                        "statement": "Consider m^2 + 1 for m = 1, 2, 3, ...",
                        "justification": "Setting",
                        "justification_type": "assumption",
                    },
                    {
                        "id": "S2",
                        "statement": "Each m^2 + 1 has a prime divisor.",
                        "dependencies": ["S1"],
                        "justification": "Prime divisor lemma",
                        "justification_type": "lemma",
                    },
                ],
                "gaps": [
                    "Every prime divisor of m^2 + 1 is 2 or congruent to 1 (mod 4): this needs "
                    "the fact that -1 is not a quadratic residue modulo primes 3 (mod 4)."
                ],
            }
        return {
            "proof_complete": True,
            "steps": [
                {
                    "id": "S1",
                    "statement": "Fix the objects and hypotheses of the statement.",
                    "justification": "Assumption",
                    "justification_type": "assumption",
                },
                {
                    "id": "S2",
                    "statement": "Apply the definitions of the domain to the hypotheses.",
                    "dependencies": ["S1"],
                    "justification": "Definition",
                    "justification_type": "definition",
                },
                {
                    "id": "S3",
                    "statement": "Reduce the goal via an auxiliary known result.",
                    "dependencies": ["S2"],
                    "justification": "Known lemma",
                    "justification_type": "lemma",
                },
                {
                    "id": "S4",
                    "statement": "Combine the previous steps to obtain the conclusion.",
                    "dependencies": ["S3"],
                    "justification": "Chain of previous steps",
                    "justification_type": "previous_step",
                },
            ],
            "gaps": [],
        }
