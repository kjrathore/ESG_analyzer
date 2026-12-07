import pandas as pd

from esg_analyzer.score import indicators as ind
from esg_analyzer.score.run import risk_from_raw


def claim(
    cid,
    ctype="ACHIEVEMENT",
    topic="emissions",
    q=True,
    base=True,
    dead=True,
    scope=(),
    offsets="not_applicable",
    vague=(),
    flags=(),
    assurance="not_applicable",
    quote="x",
):
    return {
        "claim_id": cid,
        "claim_type": ctype,
        "topic": topic,
        "quantified": q,
        "has_baseline": base,
        "has_deadline": dead,
        "scope_coverage": list(scope),
        "relies_on_offsets": offsets,
        "vague_terms": list(vague),
        "framing_flags": list(flags),
        "assurance_level": assurance,
        "quote": quote,
    }


def metric(mid, name, value, basis="absolute", year=2024, unit="tCO2e", scope="", label=None):
    return {
        "label": label or name,
        "metric_id": mid,
        "metric": name,
        "value": value,
        "basis": basis,
        "year": year,
        "unit": unit,
        "scope_detail": scope,
    }


def C(*rows):
    return pd.DataFrame(list(rows))


def M(*rows):
    cols = ["metric_id", "metric", "value", "basis", "year", "unit", "scope_detail", "label"]
    return pd.DataFrame(list(rows), columns=cols)


def test_risk_mapping_clips():
    assert risk_from_raw(0.0, 0.1, 0.5) == 0.0
    assert abs(risk_from_raw(0.3, 0.1, 0.5) - 0.5) < 1e-9
    assert risk_from_raw(0.9, 0.1, 0.5) == 1.0


def test_vagueness_only_counts_unquantified():
    r = ind.i1_vagueness(
        C(
            claim("a", q=False, vague=["green"]),
            claim("b", vague=["green"]),
            claim("c"),
            claim("d", ctype="ASSURANCE", q=False, vague=["x"]),
        )
    )
    assert r.raw == 1 / 3 and r.evidence_claims == ["a"]


def test_specificity_gap_requires_scope_for_emissions_targets():
    r = ind.i2_specificity_gap(
        C(
            claim("t1", ctype="TARGET", scope=["S1"]),
            claim("t2", ctype="TARGET", q=False, base=False),
        )
    )
    # t1 misses nothing; t2 misses number, baseline and scope -> 3/4
    assert r.raw == (0 + 0.75) / 2 and r.evidence_claims == ["t2"]


def test_scope3_rules_and_financed_emissions_for_banks():
    target = claim("t", ctype="TARGET", topic="finance")
    fe = M(metric("m", "financed_emissions", 10.0))
    assert ind.i5_scope3(C(target), fe, "Financials").rule_risk == 0.0
    assert ind.i5_scope3(C(claim("a")), M(), "Technology").rule_risk == 1.0
    s3 = M(metric("m", "scope3_emissions", 5.0))
    assert ind.i5_scope3(C(claim("a")), s3, "Technology").rule_risk == 0.5


def test_intensity_masking_needs_rise_plus_intensity_emphasis():
    rise = metric("r", "total_emissions", 23.4, basis="change_pct")
    intensity = metric("i", "emissions_intensity", 0.5, basis="intensity", unit="t/$M")
    assert ind.i6_intensity_masking(C(claim("a")), M(rise, intensity)).rule_risk == 1.0
    assert ind.i6_intensity_masking(C(claim("a")), M(rise)).rule_risk == 0.3
    fall = metric("f", "total_emissions", -10, basis="change_pct")
    assert ind.i6_intensity_masking(C(claim("a")), M(fall)).rule_risk == 0.0
    assert ind.i6_intensity_masking(C(claim("a")), M()).raw is None


def test_intensity_masking_detects_year_over_year_rise():
    m = M(
        metric("a", "scope3_emissions", 100, year=2020),
        metric("b", "scope3_emissions", 130),
        metric("i", "emissions_intensity", 1, basis="intensity", unit="t/$"),
    )
    r = ind.i6_intensity_masking(C(claim("x")), m)
    assert r.rule_risk == 1.0 and {"a", "b"} <= set(r.evidence_metrics)


def test_offset_dependence_only_among_neutrality_claims():
    r = ind.i7_offset_dependence(
        C(
            claim("n1", quote="We are carbon neutral", offsets="yes"),
            claim("n2", quote="Net zero by 2040", offsets="no"),
            claim("o", quote="We planted trees", offsets="yes"),
        )
    )
    assert r.raw == 0.5 and r.evidence_claims == ["n1"]


def test_inconsistency_flags_conflicting_repeats_only():
    m = M(
        metric("a", "scope1_emissions", 100),
        metric("b", "scope1_emissions", 120),
        metric("c", "scope3_emissions", 50),
        metric("d", "scope3_emissions", 50.5),
    )
    r = ind.i9_inconsistency(m)
    assert r.raw == 0.5 and set(r.evidence_metrics) == {"a", "b"}


def test_assurance_levels():
    assert (
        ind.i10_assurance(C(claim("a", ctype="ASSURANCE", assurance="reasonable"))).rule_risk == 0.1
    )
    assert ind.i10_assurance(C(claim("a"))).rule_risk == 1.0


def test_claim_matching_is_one_to_one():
    from esg_analyzer.eval.run import match_claims

    a = [{"quote": "We cut Scope 1 emissions 30% since 2019"}, {"quote": "Water positive by 2030"}]
    b = [{"quote": "We cut Scope 1 emissions by 30% since 2019"}, {"quote": "unrelated text"}]
    assert match_claims(a, b) == [(0, 0)]


def test_trend_ignores_targets_currency_intensity_and_fixes_reduction_sign():
    rows = M(
        metric("t", "total_emissions", 30, basis="change_pct", year=2030, label="2030 target"),
        metric("d", "financed_emissions", 226, unit="billion USD", label="SDT progress"),
        metric("d0", "financed_emissions", 196, unit="bn USD", year=2021, label="SDT progress"),
        metric("i", "financed_emissions", 10, basis="change_pct", label="carbon intensity change"),
        metric("r", "total_emissions", 62, basis="change_pct", label="GHG emissions reduction"),
    )
    rose, fell, _ = ind._absolute_trends(rows)
    assert rose == [] and fell == ["r"]


def test_trend_uses_headline_line_not_subcategory():
    rows = M(
        metric("bt0", "scope3_emissions", 65_000, year=2022, label="Scope 3 business travel"),
        metric("bt1", "scope3_emissions", 128_000, year=2024, label="Scope 3 business travel"),
        metric("tot0", "scope3_emissions", 5_000_000, year=2022, label="Total Scope 3"),
        metric("tot1", "scope3_emissions", 4_500_000, year=2024, label="Total Scope 3"),
    )
    rose, fell, _ = ind._absolute_trends(rows)
    assert rose == [] and set(fell) == {"tot0", "tot1"}


def test_reduction_sign_corrected_from_claim_quote():
    m = M(metric("r", "total_emissions", 62, basis="change_pct", label="location-based GHG"))
    m["page_no"] = 17
    c = C(claim("c", quote="We have reduced location-based GHG emissions by 62% since 2010"))
    c["page_no"] = 17
    rose, fell, _ = ind._absolute_trends(m, c)
    assert rose == [] and fell == ["r"]


def test_reduction_sign_correction():
    from esg_analyzer.score.indicators import _signed_change, reduction_mentions

    claims = pd.DataFrame(
        {
            "page_no": [82, 82, 17],
            "quote": [
                "our total emissions were 11.5 MtCO2e, an 11% year-on-year increase",
                "we reduced our scope 1 and scope 2 emissions by 8% and 11%, respectively",
                "since 2010, we have reduced our location-based GHG emissions 62%",
            ],
        }
    )
    red = reduction_mentions(claims)
    assert (17, 62.0) in red
    assert (82, 11.0) not in red  # the same figure is called an increase on the page
    row = lambda label, value, page: pd.Series(  # noqa: E731
        {"label": label, "value": value, "page_no": page}
    )
    assert _signed_change(row("location-based GHG emissions", 62.0, 17), red) == -62.0
    assert _signed_change(row("Total emissions YoY % change", 11.0, 82), red) == 11.0
    assert _signed_change(row("Reduction in scope 1 emissions", 30.0, 5), red) == -30.0
    assert _signed_change(row("overall emissions increase", 23.4, 12), red) == 23.4
