# Evaluation

Run these commands from the repository root. Each command writes a Markdown table and a JSON file and compares the table with its saved reference.

```bash
python reproduce.py --only statistics --check
python reproduce.py --only interest --check
python reproduce.py --only longitudinal --check --max-calls 0
python reproduce.py --only ablation --check
python reproduce.py --only geolocation --check
python -m unittest discover -s tests
```

Omit `--only` and its argument to run everything. Use `--output path` for a different destination. Omit `--check` for exploratory calculations. The full check also validates [file checksums](../config/inputs.sha256).

## Dataset statistics

[statistics.py](statistics.py) divides event and phone record totals by 3,650 simulated person-days (10 personas ? 365 days). Dates beyond the simulation year do not extend this denominator. Undated phone entries count toward volume. QA labels are counted independently, with each question counted once in the total. Content token averages use saved per-person and per-category counts.

## Longitudinal activity

See [generation and cache behavior](longitudinal_pipeline/README.md) to recover missing activities, reports, ratings or embeddings from raw sources or an original archive. Use `--max-calls 0` to prohibit network requests.

[longitudinal.py](longitudinal.py) gives users equal weight. Each profile starts at the first observation and spans 200 calendar days. Density divides episodes by all calendar days. Coverage counts days with at least one episode. Across-user spreads use sample standard deviation.

- Effective types are two raised to the base-2 entropy of category and subcategory pairs. Empty, unknown and generic other subcategories are excluded.
- ATUS JSD compares the mean of each user's normalized daily activity counts with the survey-weighted mean of normalized diaries. Both sides skip days with no mapped activity. The five classes are work, eating, shopping, physical activity and leisure, including social activity in leisure.
- Novelty uses the largest cosine similarity to an action in the same original category over the previous 30 calendar days. Similarity is clipped to [0, 1] and defaults to zero. Sum one minus similarity across retained actions and divide by days with an episode.
- Direct ratings require at least five reports with sufficient evidence. Overall gives equal weight to realism, diversity and plausibility. Pairwise judgments must agree in both orders. For each dimension with retained comparisons, the score is `1 + 9 × (wins + 0.5 × ties) / comparisons`. The pairwise mean uses only those dimensions.

## Interest drift

[interest.py](interest.py) computes one minus Jaccard similarity on consecutive observed calendar days. It skips gaps and pairs with two empty sets. One empty set gives distance one. Both the longitudinal comparison and the ablation use the five most frequent categories per day, breaking ties by name. The Top-5 + nonempty sensitivity analysis also skips pairs with one empty set. We report the mean and sample standard deviation of five user averages per dataset. The longitudinal comparison uses phone data for LifeBench, while the component ablation uses daily events.

## Component ablation

[ablation.py](ablation.py) reuses the same diversity, novelty and drift metrics for four 90-day histories. It orders descriptions by day and event ID. The template rate uses token bigram Jaccard similarity of at least 0.8 to earlier text on the same day or the previous 30 days. The denominator includes only events with a prior candidate.

Each variant has 80 candidate groups. The code verifies verbatim evidence and merges same-type segments sharing an event and matching topics. It excludes routine-only habits and discards chains sharing at least two events with a longer retained chain. Sorting prioritizes event count, then span. Span is the last day minus the first day.

### Consistency

For each variant, sum the daily correct and wrong judgments across all 90 days separately for events and people. Event checks look for evidence on the stated date. A match only on a nearby date is marked as suspected and excluded. Person checks match a name, nickname or relationship against the persona's relationship list.

Each rate is `correct / (correct + wrong)`. The table reports `100 * (event_rate + person_rate) / 2`, rounded only at the end. For example, the full model gives `100 * (166/310 + 451/578) / 2 = 65.79%`. The two denominators differ. Each dimension has equal weight. The unrounded rates and underlying counts are available in `output/ablation.json`.

## Mobility

[geolocation.py](geolocation.py) uses 48 half-hour slots per day. Adjacent valid slots yield jumps and stays. Gaps and midnight break both. The daily radius uses displacement from the centroid of observed slots.

The comparison fixes 265 complete LifeBench days. For each seed from 100 through 149 it independently draws rows without replacement in the order reference, WorldMove, CoPB, sorting the indices of each draw. WorldMove requires complete days. Other sampled sources require at least four slots. Both sides use the intersection of observed slots.

Histograms use 1 km bins for jumps and radius, 5 km for daily distance, 30 minutes for dwell and integer counts for daily locations. Each bin receives a numerical smoothing term of `1e-12`. Mean base-2 JSD is computed over 50 draws. The descriptive table uses all nonempty days without matching.
