# Results by paper table

The links below follow the LaTeX labels in the ACL manuscript. Each Markdown report doubles as the reference for `python reproduce.py --check`. Generated JSON contains the values before display rounding.

| Paper label | Result | Scope |
| --- | --- | --- |
| `tab:longitudinal_summary` (a) | [Longitudinal behavior](longitudinal.md) | Four datasets, including interest drift and three-dimension LLM overall |
| `tab:longitudinal_summary` (b) | [GeoLife panel](geolocation.md#geolife) | Five mobility metrics for three methods |
| `tab:activity_detail` | [Activity statistics](longitudinal.md) | 40 histories, 200 calendar days each |
| `tab:longitudinal_judgments` | [Direct and pairwise ratings](longitudinal.md) | Evidence threshold and agreement across both orders |
| `tab:interest_drift_robustness` | [Interest drift](interest.md) | Five cohorts, Top-5, Top-5 + nonempty and missing days |
| `tab:synthesis_ablation` | [Component ablation](ablation.md) | Effective types, novelty, drift, template rate, cross-day chains and consistency |
| `tab:mobility_three_references` | [Coverage-matched JSD](geolocation.md) | All 45 estimates across three real references |
| `tab:mobility_full_sample_scales` | [Descriptive statistics](geolocation.md) | Six datasets, including partial days |
| `tab:lifebench_summary`, `tab:lifebench_categories` | [LifeBench statistics](statistics.md) | Dataset size, content tokens and label counts |
| `tab:lifebench_persona_fields`, `tab:mobility_subset_profiles` | [General](../data/statistics/profiles.json) and [Beijing](../data/statistics/beijing.json) | Profile fields, map dates and [distinct place counts](statistics.md) |
| `tab:dataset_comparison` | [History sizes](statistics.md) | LifeBench, DynamicMem and RHELM counts |

## Figures

- [Five Beijing trajectories](figures/all-five-trajectories-one-map-en.png) · `fig:mobility_five_person_examples`. The sampled dates are in [beijing.json](../data/statistics/beijing.json).
- [Three-reference radar plot](figures/deepmobility_individual_comparison.png) · `fig:mobility_three_reference_radar`. The axes use the [matched JSD estimates](geolocation.md).

The [activity statistics](longitudinal.md) supply the ATUS comparison in `fig:motivation` (c). The [QA counts](statistics.md) supply the labels used in `fig:question_taxonomy`.
