"""Hypothesis parsing: turn prose conditions into something a checker can honour.

The validation gauntlet must never refute a statement with a "counterexample"
that violates the statement's own hypotheses. ``sqrt(a*b) = sqrt(a)*sqrt(b)``
is *true* for positive ``a, b``; SymPy alone refutes it because it knows
nothing about the hypotheses. This module extracts the decidable fragment of
prose hypotheses — sign, integrality, bounds, nonzero — into
:class:`VariableDomain` objects that the symbolic and numerical levels use to

* build assumption-carrying SymPy symbols before simplifying,
* sample evaluation points *inside* the hypothesis domain, and
* reject any witness that does not satisfy every parsed hypothesis.

Hypotheses outside the fragment ("K is compact") are recorded verbatim and
impose no constraint on the checker: the checker can then neither exploit nor
violate them, which is the conservative outcome.
"""

from __future__ import annotations

import random
import re
from dataclasses import dataclass, field
from typing import Any

from sympy import Integer, Rational, Symbol
from sympy.core.basic import Basic

from theoseeker.ingestion.normalizer import normalize_text

_VAR = r"(?:[a-z](?:_[a-z0-9]+)?|[a-z]\d)"
_VAR_LIST = rf"{_VAR}(?:\s*,\s*{_VAR})*"
_ADJS = (
    r"(?:strictly\s+|non[-\s]?zero\s+|non[-\s]?negative\s+|non[-\s]?positive\s+|"
    r"positive\s+|negative\s+|nonzero\s+|integer\s+|whole\s+)*"
)
_KINDS = r"(?:numbers?|integers?|reals?|rationals?|naturals?)(?:\s+numbers?)?"

# "n is a positive integer", "a, b are real numbers", "m >= 2 is an integer"
_KIND_RE = re.compile(
    rf"\b(?P<vars>{_VAR_LIST})\b[^.;{{}}]{{0,40}}?\b(?:is|are)\s+(?:an?\s+|the\s+)?"
    rf"(?P<adjs>{_ADJS})(?P<kind>{_KINDS})\b"
)
# "n >= 2", "a > 0", "x != 0"
_BOUND_RE = re.compile(rf"\b(?P<var>{_VAR})\s*(?P<op>>=|<=|!=|>|<)\s*(?P<num>-?\d+(?:/\d+)?)")
# "0 <= x <= 1" (chained bound; the single-bound regex only sees the right half)
_CHAIN_RE = re.compile(
    rf"(?P<lo>-?\d+(?:/\d+)?)\s*(?P<lop><=|<)\s*(?P<var>{_VAR})\s*(?P<uop><=|<)\s*"
    rf"(?P<hi>-?\d+(?:/\d+)?)"
)
_AT_LEAST_RE = re.compile(
    rf"\b(?P<var>{_VAR})\s+(?:is\s+)?(?:at\s+least|at\s+most)\s+(?P<num>-?\d+(?:/\d+)?)",
    re.IGNORECASE,
)
_INTERVAL_RE = re.compile(
    rf"\b(?P<var>{_VAR})\s+(?:is\s+)?in\s+(?P<lopen>[\[\(])\s*(?P<lo>-?\d+(?:/\d+)?)\s*,\s*"
    rf"(?P<hi>-?\d+(?:/\d+)?)\s*(?P<rclose>[\]\)])"
)

_INTEGER_KINDS = ("integer", "whole", "natural")


def _num(text: str) -> Rational:
    return Rational(text)


@dataclass
class VariableDomain:
    """The decidable restrictions imposed on one variable."""

    name: str
    integer: bool = False
    lower: Rational | None = None
    lower_open: bool = False
    upper: Rational | None = None
    upper_open: bool = False
    nonzero: bool = False
    source: list[str] = field(default_factory=list)

    def tighten_lower(self, bound: Rational, *, open_bound: bool, source: str) -> None:
        """Keep the strictest lower bound (a closed bound beats an open one at the same value)."""
        if (
            self.lower is None
            or bound > self.lower
            or (bound == self.lower and self.lower_open and not open_bound)
        ):
            self.lower, self.lower_open = bound, open_bound
        if source not in self.source:
            self.source.append(source)

    def tighten_upper(self, bound: Rational, *, open_bound: bool, source: str) -> None:
        if (
            self.upper is None
            or bound < self.upper
            or (bound == self.upper and self.upper_open and not open_bound)
        ):
            self.upper, self.upper_open = bound, open_bound
        if source not in self.source:
            self.source.append(source)

    @property
    def is_positive(self) -> bool:
        return self.lower is not None and (self.lower > 0 or (self.lower == 0 and self.lower_open))

    @property
    def is_nonnegative(self) -> bool:
        return self.lower is not None and self.lower == 0 and not self.lower_open

    @property
    def is_negative(self) -> bool:
        return self.upper is not None and (self.upper < 0 or (self.upper == 0 and self.upper_open))

    def assumptions(self) -> dict[str, bool]:
        """SymPy ``Symbol`` keywords encoding what the hypotheses assert."""
        out: dict[str, bool] = {}
        if self.integer:
            out["integer"] = True
        if self.is_positive:
            out["positive"] = True
        elif self.is_negative:
            out["negative"] = True
        elif self.is_nonnegative:
            out["nonnegative"] = True
        elif self.nonzero:
            out["nonzero"] = True
        return out

    def contains(self, value: Basic) -> bool:
        """Does a concrete value satisfy every restriction?"""
        if not value.is_number:
            return False
        try:
            if self.integer and not value.is_integer:
                return False
            if self.nonzero and value == 0:
                return False
            if self.lower is not None and (value < self.lower or (value == self.lower and self.lower_open)):
                return False
            if self.upper is not None and (value > self.upper or (value == self.upper and self.upper_open)):
                return False
        except TypeError:
            return False
        return True

    def describe(self) -> str:
        parts: list[str] = []
        if self.integer:
            parts.append("integer")
        if self.lower is not None:
            parts.append(f"{'> ' + str(self.lower) if self.lower_open else '>= ' + str(self.lower)}")
        if self.upper is not None:
            parts.append(f"{'< ' + str(self.upper) if self.upper_open else '<= ' + str(self.upper)}")
        if self.nonzero and self.lower is None and self.upper is None:
            parts.append("nonzero")
        return f"{self.name}: " + (", ".join(parts) if parts else "unrestricted")


@dataclass
class HypothesisSet:
    """Parsed constraints of all the hypotheses of one candidate."""

    variables: dict[str, VariableDomain] = field(default_factory=dict)
    raw: list[str] = field(default_factory=list)
    unparsed: list[str] = field(default_factory=list)

    @classmethod
    def parse(cls, hypotheses: list[str] | None) -> HypothesisSet:
        result = cls(raw=list(hypotheses or []))
        for text in result.raw:
            before = sum(len(v.source) for v in result.variables.values())
            result._parse_one(normalize_text(text), text)
            after = sum(len(v.source) for v in result.variables.values())
            if after == before:
                result.unparsed.append(text)
        return result

    def _domain(self, name: str) -> VariableDomain:
        return self.variables.setdefault(name, VariableDomain(name=name))

    def _cite(self, domain: VariableDomain, source: str) -> None:
        if source not in domain.source:
            domain.source.append(source)

    def _parse_one(self, text: str, source: str) -> None:
        for match in _KIND_RE.finditer(text):
            adjs = re.sub(r"[\s-]+", "", match.group("adjs"))
            integer = any(k in match.group(0) for k in _INTEGER_KINDS)
            for name in re.split(r"\s*,\s*", match.group("vars")):
                domain = self._domain(name)
                if integer:
                    domain.integer = True
                if "positive" in adjs and "nonpositive" not in adjs:
                    domain.tighten_lower(Integer(0), open_bound=True, source=source)
                elif "negative" in adjs and "nonnegative" not in adjs:
                    domain.tighten_upper(Integer(0), open_bound=True, source=source)
                elif "nonnegative" in adjs:
                    domain.tighten_lower(Integer(0), open_bound=False, source=source)
                elif "nonpositive" in adjs:
                    domain.tighten_upper(Integer(0), open_bound=False, source=source)
                if "nonzero" in adjs:
                    domain.nonzero = True
                self._cite(domain, source)
        chained: list[str] = []
        for match in _CHAIN_RE.finditer(text):
            domain = self._domain(match.group("var"))
            domain.tighten_lower(_num(match.group("lo")), open_bound=match.group("lop") == "<", source=source)
            domain.tighten_upper(_num(match.group("hi")), open_bound=match.group("uop") == "<", source=source)
            chained.append(match.group(0))
        for match in _BOUND_RE.finditer(text):
            if any(match.group(0) in c for c in chained):
                continue  # already handled as the right half of a chained bound
            domain = self._domain(match.group("var"))
            op, value = match.group("op"), _num(match.group("num"))
            if op in {">", ">="}:
                domain.tighten_lower(value, open_bound=op == ">", source=source)
            elif op in {"<", "<="}:
                domain.tighten_upper(value, open_bound=op == "<", source=source)
            elif op == "!=" and value == 0:
                domain.nonzero = True
                self._cite(domain, source)
        for match in _BOUND_RE.finditer(text):
            # "m >= 2 is an integer": a bound followed by a kind declaration
            tail = text[match.end() :]
            kind = re.match(rf"\s+(?:is\s+|,\s*)(?:an?\s+|the\s+)?{_ADJS}{_KINDS}\b", tail)
            if kind and any(k in kind.group(0) for k in _INTEGER_KINDS):
                self._domain(match.group("var")).integer = True
        for match in _AT_LEAST_RE.finditer(text):
            domain = self._domain(match.group("var"))
            value = _num(match.group("num"))
            if "least" in match.group(0):
                domain.tighten_lower(value, open_bound=False, source=source)
            else:
                domain.tighten_upper(value, open_bound=False, source=source)
        for match in _INTERVAL_RE.finditer(text):
            domain = self._domain(match.group("var"))
            domain.tighten_lower(
                _num(match.group("lo")), open_bound=match.group("lopen") == "(", source=source
            )
            domain.tighten_upper(
                _num(match.group("hi")), open_bound=match.group("rclose") == ")", source=source
            )

    # --- consumption ----------------------------------------------------------

    @property
    def is_empty(self) -> bool:
        return not self.variables

    def domain_for(self, name: str) -> VariableDomain | None:
        return self.variables.get(name)

    def symbols_for(self, names: list[str]) -> dict[str, Symbol]:
        """``local_dict`` for SymPy parsing: symbols carrying the hypotheses."""
        out: dict[str, Symbol] = {}
        for name in names:
            domain = self.variables.get(name)
            out[name] = Symbol(name, **(domain.assumptions() if domain else {}))
        return out

    def witness_ok(self, point: dict[Symbol, Basic]) -> bool:
        """A counterexample point must satisfy every parsed hypothesis."""
        for symbol, value in point.items():
            domain = self.variables.get(symbol.name)
            if domain is not None and not domain.contains(value):
                return False
        return True

    def sample_points(self, symbols: list[Symbol], count: int, *, seed: int = 7) -> list[dict[Symbol, Basic]]:
        """Deterministic evaluation points inside the hypothesis domain.

        Small integers come first (number-theoretic statements live there),
        then pseudo-random rationals. Variables outside every parsed
        hypothesis range over the integers/rationals as before.
        """
        rng = random.Random(seed)
        points: list[dict[Symbol, Basic]] = []
        seen: set[tuple] = set()
        attempts = 0
        while len(points) < count and attempts < count * 20:
            attempts += 1
            # Phase 1 (first ``count`` attempts): small integers, where number-theoretic
            # statements live. Phase 2: rationals, so bounded real domains like
            # x in [0,1] are also probed between their integers.
            prefer_integer = attempts <= count
            point = {
                symbol: self._draw(self.variables.get(symbol.name), rng, prefer_integer=prefer_integer)
                for symbol in symbols
            }
            key = tuple(str(v) for v in point.values())
            if key in seen or not self.witness_ok(point):
                continue
            seen.add(key)
            points.append(point)
        return points

    @staticmethod
    def _draw(domain: VariableDomain | None, rng: random.Random, *, prefer_integer: bool) -> Basic:
        if domain is None:
            if prefer_integer:
                return Integer(rng.randint(-5, 5))
            return Rational(rng.randint(-40, 40), rng.randint(1, 9))

        lo = Rational(domain.lower) if domain.lower is not None else None
        hi = Rational(domain.upper) if domain.upper is not None else None
        # smallest / largest admissible integers given strict bounds
        lo_eff = Integer(int(lo) + 1) if lo is not None and domain.lower_open else lo
        hi_eff = Integer(int(hi) - 1) if hi is not None and domain.upper_open else hi

        value: Basic
        if domain.integer or prefer_integer:
            a = int(lo_eff) if lo_eff is not None else (1 if domain.is_positive else -5)
            b = int(hi_eff) if hi_eff is not None else a + 11
            if a > b:
                a, b = b, a
            value = Integer(rng.randint(a, b))
        elif lo is not None and hi is not None:
            value = lo + Rational(rng.randint(1, 19), 20) * (hi - lo)
        elif lo is not None:
            value = lo + Rational(rng.randint(1, 40), rng.randint(1, 9))
        elif hi is not None:
            value = hi - Rational(rng.randint(1, 40), rng.randint(1, 9))
        else:
            value = Rational(rng.randint(-40, 40), rng.randint(1, 9))
        if domain.nonzero and value == 0:
            value = Integer(1)
        # nudge into the admissible set when strict bounds or rounding miss it
        step = Integer(1) if lo is not None or not domain.is_negative else Integer(-1)
        for _ in range(64):
            if domain.contains(value):
                return value
            value = value + step
        return value

    def describe(self) -> str:
        parts = [v.describe() for v in self.variables.values()]
        if self.unparsed:
            parts.append("unparsed: " + "; ".join(self.unparsed))
        return " | ".join(parts)

    def summary(self) -> dict[str, Any]:
        return {
            "variables": {name: d.describe() for name, d in self.variables.items()},
            "unparsed": list(self.unparsed),
        }
