# Methodology

**What this measures:** *risk signals* of greenwashing in one document: a company's FY2024 sustainability (or annual) report. It does not measure environmental performance, and a high score isn't a finding of wrongdoing. Every score can be traced to quoted claims and page numbers, so a reader can check it.

## Pipeline in brief

1. **Parse.** Report pages are split into text chunks that never cross a page, with sections taken from the PDF's outline. Repeated headers, footers and navigation bars are removed.
2. **Extract.** Gemini (structured output, prompt `claims-v3`) reads pages in batches of about 9,000 characters. It returns *claims* (one assertion each, quoted verbatim) and *metrics* (value, unit, year, basis), using fixed vocabularies.
3. **Verify quotes.** Each claim's quote is matched against the page text: `exact` (a normalised substring) or `fuzzy` (at least 85% of its tokens present). Claims that fail the check are kept for audit but excluded from scoring.
4. **Score.** Eleven indicators are computed from the verified claims and the metrics (below). Each maps to a 0–1 risk using thresholds in `configs/scoring.yaml`. The **Greenwashing Risk Index** is the weighted mean ×100 of the indicators that have enough evidence.

## Indicators

| # | Indicator | Raw value | Grounding |
|---|---|---|---|
| I1 | Vagueness | Share of environmental claims using generic green terms with no figure | TerraChoice "sin of vagueness"; EU Directive 2024/825 bans generic environmental claims |
| I2 | Specificity gap | Mean share of missing target elements: number, baseline, deadline and, for emissions targets, GHG scope | SBTi / GHG Protocol target-setting elements |
| I3 | Cheap talk | Share of claims that are commitments or aspirations | Bingler et al., *Cheap talk and cherry-picking* (ClimateBERT) |
| I4 | Unsupported claims | Share of achievement/product claims with no figure | TerraChoice "sin of no proof"; UK CMA Green Claims Code |
| I5 | Scope 3 omission | Rule: reported and targeted 0, reported only 0.5, absent 1. Banks: financed emissions count as Scope 3 Category 15 | GHG Protocol Scope 3 Standard; PCAF |
| I6 | Intensity masking | Rule: absolute emissions rose *and* intensity figures or intensity-only claims are presented → 1; rose without that emphasis → 0.3; fell → 0 | ESMA on misleading through selective metrics |
| I7 | Offset dependence | Share of neutral / net-zero / negative claims relying on credits, RECs or future removals | EU Directive 2024/825 (offset-based neutrality claims); ISO 14068 |
| I8 | Selective framing | Share of claims the model flags for custom boundaries, favourable baselines, omitted negatives or intensity-only framing | ESMA greenwashing definition (omission, cherry-picking) |
| I9 | Inconsistency | Share of metrics reported more than once with values more than 2% apart (same year, unit and scope) | Internal-consistency check |
| I10 | Assurance weakness | Rule: reasonable 0.1, limited 0.4, level unstated 0.7, none stated 1.0 | ISAE 3000/3410 assurance levels |
| I11 | Tone–substance gap | Positive-tone terms per numeric token across all pages | Readability and tone studies of CSR reports |

**Insufficient evidence:** an indicator resting on fewer than 3 observations is shown in grey and left out of the index; the remaining weights are renormalised. This stops a report with no targets from scoring 0 on target quality.

## Evaluation

- **Known cases.** Hypotheses written *before* any scores were computed are in `eval/known_cases.yaml`, for example "company X: I6 ≥ 0.3, because its report states total emissions rose vs its baseline". `esg eval known-cases` reports pass/fail.
- **Stability.** `esg eval stability` re-extracts sampled batches with the cache bypassed. It reports claim-set agreement (one-to-one matching on quote overlap) and claim-type agreement. Gemini 3.x ignores temperature, so this measures real run-to-run variance.
- **Human review.** The dashboard's *Review queue* collects labels on a fixed random sample of 25 claims per company. `esg eval reviews` reports precision, per-field accuracy and a recall estimate based on the claims reviewers say were missed. Reviewing model output can anchor judgements; that's a known limitation of this setup.

## Results so far (6 reports)

| Check | Result |
|---|---|
| Quote verification | 598 / 598 kept claims matched to the page (564 exact, 34 fuzzy) |
| Known cases | 5 / 6 pass. The miss (an I10 ≥ 0.7 expectation) was a wrong hypothesis: the report states a limited-assurance engagement, so 0.4 is correct. It stays on record with an `outcome` note; hypotheses are never edited after scoring. |
| Stability (8 batches, cache bypassed) | 0.74 claim-set agreement, 0.96 claim-type agreement on matched claims |
| Human review | Not started; precision and recall will be reported from the Review queue labels |

Zero-claim batches (two reports) were checked by hand: they are governance sections, letters and appendices with 5–6× fewer environmental terms, not extraction failures.

## Limitations

- **One document per company.** The documents differ in type: some companies only publish sustainability sections inside annual reports, and one report is a 14-page update with assurance published separately. Scores describe *that document*.
- **Thresholds are judgement calls.** They're set once, documented, and adjustable in the dashboard. The weight sliders show how sensitive the ranking is to them.
- **LLM extraction errors.** These are measured, not assumed away; see the evaluation results on the dashboard's Methodology page.
- **I8 relies on the model's judgement.** Of all the indicators it's the most subjective, and it has a low default weight.
- **Headline-line choice for I6.** Year-over-year trends use the line labelled as a total, or the largest line if none is. When a report has no total line, that can be a sub-category (for example franchise manufacturing, one financed-emissions sector, or business travel only); this applies to three of the six reports. Those I6 values are weaker evidence, and the drill-down names the lines used.
- **Sign of percentage changes.** The model sometimes records "reduced 62%" as +62. The scorer flips a positive change when its label, or a claim on the same page, calls that figure a reduction, unless another claim on the page calls the same figure an increase. Covered by unit tests; still a heuristic.
- **Boundaries.** One report gives two emissions inventories with different boundaries side by side. Some of its I9 conflicts (e.g. one Scope 3 category reported as 0.74M and 3.6M tCO2e) are probably different boundaries, not errors.
- **No external data.** There are no checks against CDP, SBTi or news yet; adding them is a planned extension.
