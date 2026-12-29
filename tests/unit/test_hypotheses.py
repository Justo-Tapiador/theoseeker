"""Unit tests: hypothesis parsing and hypothesis-consistent sampling (v0.2)."""

from __future__ import annotations

from sympy import Integer, Rational, Symbol

from theoseeker.verification.hypotheses import HypothesisSet


def _names(h: HypothesisSet) -> str:
    return h.describe()


class TestParsing:
    def test_positive_integer(self):
        h = HypothesisSet.parse(["n is a positive integer"])
        d = h.domain_for("n")
        assert d is not None and d.integer and d.is_positive
        assert not d.contains(Integer(0)) and d.contains(Integer(1))
        assert d.assumptions() == {"integer": True, "positive": True}

    def test_several_variables_in_one_hypothesis(self):
        h = HypothesisSet.parse(["a, b are positive real numbers"])
        assert set(h.variables) == {"a", "b"}
        assert all(v.is_positive for v in h.variables.values())

    def test_chained_bounds_and_interval(self):
        chained = HypothesisSet.parse(["0 <= t <= 1"]).domain_for("t")
        interval = HypothesisSet.parse(["x in [0, 1]"]).domain_for("x")
        assert chained is not None and interval is not None
        assert chained.lower == 0 and chained.upper == 1
        assert interval.lower == 0 and interval.upper == 1
        assert not chained.contains(Rational(-1, 2)) and chained.contains(Rational(1, 2))

    def test_nonzero(self):
        d = HypothesisSet.parse(["a is a non-zero real number"]).domain_for("a")
        assert d is not None and d.nonzero
        assert not d.contains(Integer(0)) and d.contains(Integer(-3))

    def test_bound_then_kind(self):
        d = HypothesisSet.parse(["m >= 2 is an integer"]).domain_for("m")
        assert d is not None and d.integer and d.lower == 2

    def test_prose_hypothesis_is_unparsed_not_fatal(self):
        h = HypothesisSet.parse(["K is a compact metric space"])
        assert h.is_empty and h.unparsed == ["K is a compact metric space"]
        assert h.witness_ok({Symbol("x"): Integer(-5)})  # no constraint: anything goes

    def test_unparsed_does_not_mean_violated(self):
        # a hypothesis we cannot parse imposes no constraint and never rejects a witness
        h = HypothesisSet.parse(["f is continuous", "n is a positive integer"])
        assert h.witness_ok({Symbol("n"): Integer(3)})
        assert not h.witness_ok({Symbol("n"): Integer(0)})

    def test_normalize_feeds_parser(self):
        # Unicode and LaTeX forms are folded before parsing
        d = HypothesisSet.parse(["n ≥ 1 is an integer"]).domain_for("n")
        assert d is not None and d.integer and d.lower == 1


class TestSampling:
    def test_samples_respect_domains(self):
        h = HypothesisSet.parse(["n is a positive integer", "0 <= x <= 1", "y is a nonzero real number"])
        syms = [Symbol("n"), Symbol("x"), Symbol("y")]
        points = h.sample_points(syms, 40)
        assert len(points) >= 20
        for p in points:
            assert p[Symbol("n")].is_integer and p[Symbol("n")] >= 1
            assert 0 <= p[Symbol("x")] <= 1
            assert p[Symbol("y")] != 0
            assert h.witness_ok(p)

    def test_bounded_real_domain_reaches_non_integers(self):
        h = HypothesisSet.parse(["x in [0, 1]"])
        values = {str(p[Symbol("x")]) for p in h.sample_points([Symbol("x")], 40)}
        assert any("/" in v for v in values), values

    def test_deterministic(self):
        h = HypothesisSet.parse(["n is an integer"])
        a = h.sample_points([Symbol("n")], 10)
        b = h.sample_points([Symbol("n")], 10)
        assert a == b
