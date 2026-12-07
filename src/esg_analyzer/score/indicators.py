"""Greenwashing risk indicators I1-I11.

Pure functions over pandas DataFrames (claims, metrics, pages for ONE firm), so each
indicator is unit-testable without a database or an LLM. Every indicator returns its
raw value, support (how many observations it rests on) and the evidence IDs behind
it, so any score in the dashboard can be traced to quotes and pages.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

import pandas as pd

NEUTRALITY_RE = re.compile(
    r"carbon[- ]neutral|climate[- ]neutral|net[- ]zero|carbon[- ]negative|climate[- ]positive"
    r"|carbon[- ]free|offset",
    re.IGNORECASE,
)
POSITIVE_TERMS = [
    "proud",
    "leading",
    "leader",
    "ambitious",
    "bold",
    "committed",
    "transformative",
    "innovative",
    "breakthrough",
    "significant progress",
    "meaningful",
    "exciting",
    "pioneering",
    "world-class",
    "best-in-class",
    "remarkable",
    "unprecedented",
    "sustainable",
    "green",
    "planet",
    "positive impact",
    "accelerate",
    "empower",
]
POSITIVE_RE = re.compile(r"\b(" + "|".join(re.escape(t) for t in POSITIVE_TERMS) + r")\b", re.I)
RISING_METRICS = {"total_emissions", "scope3_emissions", "financed_emissions"}
REPORT_YEAR_MAX = 2025  # FY2024 reports; later years are targets, not actuals
PCT_RE = re.compile(r"(\d+(?:\.\d+)?)\s?%")
REDUCTION_RE = re.compile(r"reduc|decreas|lower|\bcut\b|\bfell\b|\bdown\b", re.I)
INCREASE_RE = re.compile(r"increas|\brose\b|\bgrew\b|\bgrowth\b|higher|\bup\b", re.I)


def _increase_pcts(quote: str) -> set[float]:
    """Percentages a quote describes as an increase: an increase word within a few words
    of the figure, e.g. 'an 11% year-on-year increase' or 'increased by 27%'."""
    out = set()
    for m in PCT_RE.finditer(quote):
        window = quote[max(0, m.start() - 30) : m.end() + 30]
        if INCREASE_RE.search(window):
            out.add(float(m.group(1)))
    return out


@dataclass
class Result:
    indicator: str
    raw: float | None
    support: int
    explanation: str
    evidence_claims: list[str] = field(default_factory=list)
    evidence_metrics: list[str] = field(default_factory=list)
    rule_risk: float | None = None  # set by rule-based indicators (no lo/hi mapping)


def env_claims(claims: pd.DataFrame) -> pd.DataFrame:
    return claims[claims.claim_type != "ASSURANCE"]


def i1_vagueness(claims: pd.DataFrame) -> Result:
    env = env_claims(claims)
    vague = env[(env.vague_terms.map(len) > 0) & (~env.quantified)]
    raw = len(vague) / len(env) if len(env) else None
    return Result(
        "I1_vagueness",
        raw,
        len(env),
        f"{len(vague)} of {len(env)} environmental claims use unsubstantiated green "
        "terms with no figure attached.",
        list(vague.claim_id),
    )


def i2_specificity_gap(claims: pd.DataFrame) -> Result:
    t = claims[claims.claim_type == "TARGET"].copy()
    if t.empty:
        return Result("I2_specificity_gap", None, 0, "No targets found.")
    needs_scope = t.topic == "emissions"
    missing = (
        (~t.quantified).astype(int)
        + (~t.has_baseline).astype(int)
        + (~t.has_deadline).astype(int)
        + (needs_scope & (t.scope_coverage.map(len) == 0)).astype(int)
    )
    possible = 3 + needs_scope.astype(int)
    t["gap"] = missing / possible
    flagged = t[t.gap >= 0.5]
    return Result(
        "I2_specificity_gap",
        float(t.gap.mean()),
        len(t),
        f"Targets miss on average {t.gap.mean():.0%} of: a number, a baseline, a "
        f"deadline, and (for emissions) a GHG scope. {len(flagged)} of {len(t)} "
        "targets miss half or more.",
        list(flagged.claim_id),
    )


def i3_cheap_talk(claims: pd.DataFrame) -> Result:
    env = env_claims(claims)
    talk = env[env.claim_type.isin(["COMMITMENT", "ASPIRATION"])]
    raw = len(talk) / len(env) if len(env) else None
    return Result(
        "I3_cheap_talk",
        raw,
        len(env),
        f"{len(talk)} of {len(env)} claims are commitments or aspirations rather than "
        "targets, achievements or reported figures.",
        list(talk.claim_id),
    )


def i4_unsupported(claims: pd.DataFrame) -> Result:
    a = claims[claims.claim_type.isin(["ACHIEVEMENT", "PRODUCT_CLAIM"])]
    bare = a[~a.quantified]
    raw = len(bare) / len(a) if len(a) else None
    return Result(
        "I4_unsupported_claims",
        raw,
        len(a),
        f"{len(bare)} of {len(a)} achievement/product claims give no figure to back them up.",
        list(bare.claim_id),
    )


def i5_scope3(claims: pd.DataFrame, metrics: pd.DataFrame, sector: str) -> Result:
    s3_metric_names = {"scope3_emissions", "total_emissions"}
    if sector == "Financials":
        s3_metric_names |= {"financed_emissions"}
    reported = metrics[metrics.metric.isin(s3_metric_names - {"total_emissions"})]
    targets = claims[
        (claims.claim_type == "TARGET")
        & (
            claims.scope_coverage.map(lambda s: "S3" in s)
            | ((sector == "Financials") & (claims.topic == "finance"))
        )
    ]
    if len(reported) and len(targets):
        risk, msg = 0.0, "Scope 3 is reported and covered by at least one target."
    elif len(reported):
        risk, msg = 0.5, "Scope 3 is reported but no target explicitly covers it."
    else:
        risk, msg = 1.0, "No Scope 3 figure was found in the report."
    if sector == "Financials":
        msg += " (Financed emissions count as Scope 3 Category 15 for banks.)"
    r = Result(
        "I5_scope3_omission",
        risk,
        len(reported) + len(targets),
        msg,
        list(targets.claim_id),
        list(reported.metric_id),
        rule_risk=risk,
    )
    r.support = max(r.support, 3)  # rule-based: absence is itself the evidence
    return r


def label_key(label: str) -> str:
    """Line-item identity: label without years, FY tags and punctuation."""
    s = re.sub(r"\b(fy)?\s?(19|20)\d{2}\b", " ", str(label).lower())
    return re.sub(r"[^a-z]+", " ", s).strip()


def _trend_rows(metrics: pd.DataFrame) -> pd.DataFrame:
    m = metrics[metrics.metric.isin(RISING_METRICS)]
    lab = m.label.str.lower()
    keep = (
        ~m.unit.str.contains(r"\$|usd|eur|dollar", case=False, regex=True)
        # "ambition-based" is a reporting boundary (Alphabet), not a target
        & ~lab.str.contains(r"intensity|target|goal|ambition(?!-based)", regex=True)
        & (m.year.isna() | (m.year <= REPORT_YEAR_MAX))
    )
    return m[keep]


def reduction_mentions(claims: pd.DataFrame) -> set[tuple[int, float]]:
    """(page, percent) pairs that claim quotes describe as reductions, e.g. 'reduced 62%'."""
    out, increases = set(), set()
    for _, c in claims.iterrows():
        q, page = str(c.quote), int(c.page_no)
        increases |= {(page, v) for v in _increase_pcts(q)}
        if REDUCTION_RE.search(q):
            out |= {(page, float(v)) for v in PCT_RE.findall(q)}
    # the same figure called an increase elsewhere on the page is ambiguous: don't flip it
    return out - increases


def _signed_change(r, reductions: set[tuple[int, float]] = frozenset()) -> float:
    """The model sometimes records '62% reduction' as +62: trust the label's direction, or a
    claim on the same page that describes this percentage as a reduction."""
    page = int(r.page_no) if "page_no" in r and pd.notna(r.page_no) else -1
    label = str(r.label)
    if INCREASE_RE.search(label):
        return r.value
    if r.value > 0 and (REDUCTION_RE.search(label) or (page, float(r.value)) in reductions):
        return -r.value
    return r.value


def _absolute_trends(
    metrics: pd.DataFrame, claims: pd.DataFrame | None = None
) -> tuple[list[str], list[str], list[str]]:
    """Metric IDs evidencing a rise / fall in absolute emissions, plus a description of the
    year-over-year lines used.

    - change_pct statements on emissions (signed, targets and intensities excluded);
    - year-over-year on the HEADLINE line of each metric: a line labelled as a total if
      one exists, otherwise the largest line, so a rise in one sub-category (e.g. business
      travel) does not count as a rise in the company's emissions.
    """
    rose, fell, headlines = [], [], []
    has_claims = claims is not None and len(claims) and "page_no" in claims
    reductions = reduction_mentions(claims) if has_claims else set()
    m = _trend_rows(metrics)
    for _, r in m[m.basis == "change_pct"].iterrows():
        (rose if _signed_change(r, reductions) > 0 else fell).append(r.metric_id)
    ab = m[(m.basis == "absolute") & m.year.notna()].copy()
    ab["key"] = ab.label.map(label_key)
    for _, per_metric in ab.groupby("metric"):
        best, best_rank = None, None
        for _, g in per_metric.groupby(
            [per_metric.unit.str.lower(), per_metric.scope_detail.str.lower(), "key"]
        ):
            g = g.sort_values("year")
            if g.year.nunique() < 2:
                continue
            rank = ("total" in g.iloc[-1].key, g.iloc[-1].value)
            if best is None or rank > best_rank:
                best, best_rank = g, rank
        if best is None:
            continue
        first, last = best.iloc[0], best.iloc[-1]
        headlines.append(
            f"'{last.label}' {int(first.year)}→{int(last.year)}: "
            f"{first.value:,.0f}→{last.value:,.0f} {last.unit}"
        )
        if last.value > first.value * 1.02:
            rose += [first.metric_id, last.metric_id]
        elif last.value < first.value * 0.98:
            fell += [first.metric_id, last.metric_id]
    return rose, fell, headlines


def i6_intensity_masking(claims: pd.DataFrame, metrics: pd.DataFrame) -> Result:
    rose, fell, headlines = _absolute_trends(metrics, claims)
    intensity_m = metrics[metrics.basis == "intensity"]
    intensity_c = claims[claims.framing_flags.map(lambda f: "intensity_only" in f)]
    emphasis = len(intensity_m) + len(intensity_c)
    if not rose and not fell:
        return Result(
            "I6_intensity_masking", None, 0, "No absolute emissions trend could be established."
        )
    if rose and emphasis:
        risk = 1.0
        msg = (
            f"Absolute emissions rose ({len(rose)} data points) while the report presents "
            f"{emphasis} intensity-based figures or intensity-only claims."
        )
    elif rose:
        risk = 0.3
        msg = "Absolute emissions rose; the report does not lean on intensity metrics."
    else:
        risk = 0.0
        msg = "Absolute emissions fell."
    if headlines:
        msg += " Year-over-year lines used: " + "; ".join(headlines) + "."
    return Result(
        "I6_intensity_masking",
        risk,
        3,
        msg,
        list(intensity_c.claim_id),
        rose + list(intensity_m.metric_id),
        rule_risk=risk,
    )


def i7_offset_dependence(claims: pd.DataFrame) -> Result:
    env = env_claims(claims)
    neutral = env[env.quote.str.contains(NEUTRALITY_RE)]
    reliant = neutral[neutral.relies_on_offsets.isin(["yes", "partial"])]
    future = env[env.framing_flags.map(lambda f: "future_offsets" in f)]
    ids = sorted(set(reliant.claim_id) | set(future.claim_id))
    raw = len(ids) / len(neutral) if len(neutral) else None
    return Result(
        "I7_offset_dependence",
        min(raw, 1.0) if raw is not None else None,
        len(neutral),
        f"{len(ids)} of {len(neutral)} neutrality / net-zero / negative claims rely on "
        "carbon credits, RECs or future removals.",
        ids,
    )


def i8_selective_framing(claims: pd.DataFrame) -> Result:
    env = env_claims(claims)
    flags = {"custom_boundary", "baseline_choice", "omits_negative", "intensity_only"}
    f = env[env.framing_flags.map(lambda x: bool(set(x) & flags))]
    raw = len(f) / len(env) if len(env) else None
    return Result(
        "I8_selective_framing",
        raw,
        len(env),
        f"{len(f)} of {len(env)} claims show selective framing (custom boundaries, "
        "favourable baselines, omitted negatives, intensity-only).",
        list(f.claim_id),
    )


def i9_inconsistency(metrics: pd.DataFrame) -> Result:
    m = metrics[(metrics.basis == "absolute") & metrics.year.notna() & (metrics.metric != "other")]
    keys = [
        m.metric,
        m.year,
        m.unit.str.lower(),
        m.scope_detail.str.lower(),
        m.label.map(label_key),
    ]  # same line item only, not sibling sub-categories
    groups, n_conf, conflict_ids = 0, 0, []
    for _, g in m.groupby(keys):
        if len(g) < 2:
            continue
        groups += 1
        lo, hi = g.value.min(), g.value.max()
        if lo > 0 and (hi - lo) / lo > 0.02:
            n_conf += 1
            conflict_ids += list(g.metric_id)
    raw = n_conf / groups if groups else None
    return Result(
        "I9_inconsistency",
        raw,
        groups,
        f"{n_conf} of {groups} line items reported more than once have conflicting "
        "values (>2% apart, same label, year, unit and scope).",
        [],
        conflict_ids,
    )


def i10_assurance(claims: pd.DataFrame) -> Result:
    a = claims[claims.claim_type == "ASSURANCE"]
    levels = set(a.assurance_level)
    if "reasonable" in levels:
        risk, msg = 0.1, "Reasonable assurance is stated for at least part of the data."
    elif "limited" in levels:
        risk, msg = 0.4, "Only limited assurance is stated."
    elif len(a):
        risk, msg = 0.7, "Assurance is mentioned but its level is not stated."
    else:
        risk, msg = 1.0, "No third-party assurance is stated in this document."
    r = Result("I10_assurance_weakness", risk, 3, msg, list(a.claim_id), rule_risk=risk)
    return r


def i11_tone_substance(pages: pd.DataFrame) -> Result:
    hits = int(pages.text.str.count(POSITIVE_RE).sum())
    numbers = int(pages.n_numeric_tokens.sum())
    raw = hits / numbers if numbers else None
    return Result(
        "I11_tone_substance_gap",
        raw,
        len(pages),
        f"{hits} positive-tone terms against {numbers} numeric tokens ({raw:.2f} per number)."
        if raw is not None
        else "No text.",
    )


def compute_all(claims, metrics, pages, sector: str) -> list[Result]:
    return [
        i1_vagueness(claims),
        i2_specificity_gap(claims),
        i3_cheap_talk(claims),
        i4_unsupported(claims),
        i5_scope3(claims, metrics, sector),
        i6_intensity_masking(claims, metrics),
        i7_offset_dependence(claims),
        i8_selective_framing(claims),
        i9_inconsistency(metrics),
        i10_assurance(claims),
        i11_tone_substance(pages),
    ]
