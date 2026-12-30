"""Render manuscript precision. Keep full-precision numeric values in JSON."""
from .geolocation import METHODS, REFERENCES
from .interest import COHORTS, VARIANTS
from .longitudinal import DIMENSIONS
from .statistics import QA

SCALES = {
    "jump_km": "Jump length (km)", "daily_km": "Daily distance (km)",
    "radius_km": "Radius (km)", "dwell_minutes": "Dwell (min)", "daily_places": "Daily places",
}


def table(headers, records):
    def line(row):
        return "| " + " | ".join(map(str, row)) + " |"

    return "\n".join([line(headers), line(["---"] * len(headers)), *map(line, records)])


def spread(stat, digits=3):
    return f"{stat['mean']:.{digits}f} ± {stat['sd']:.{digits}f}"


def longitudinal(data, interest):
    main, detail, ratings = [], [], []
    for name, item in data["datasets"].items():
        s, j = item["summary"], item["judgments"]
        drift = interest[name]["summary"]["top5"]
        overall = f"{j['overall']:.2f}" if "overall" in j else "—"
        main.append([name, f"{s['atus_jsd']['mean']:.3f}",
                     spread(drift), f"{s['novelty']['mean']:.3f}",
                     f"{s['effective_types']['mean']:.2f}", overall])
        detail.append([name, s["episodes"], s["activities"], spread(s["coverage"], 1),
                       spread(s["effective_types"], 2), spread(s["atus_jsd"]), spread(s["novelty"])])
        row = [name, f"{j['valid']} / {j['sufficient']}"]
        if "direct" in j:
            row.extend(f"{j['direct'][k]:.2f}" for k in DIMENSIONS)
            for key in DIMENSIONS:
                match = j["pairwise"].get(key)
                row.append(f"{match['score']:g} ({match['n']})" if match else "—")
            row.append(f"{j['pair_mean']:.1f} ({len(j['pairwise'])})" if j["pairwise"] else "—")
        else:
            row.extend(["—"] * 7)
        ratings.append(row)
    return [
        "# Longitudinal behavior",
        "## Main comparison · `tab:longitudinal_summary` (a)",
        table(["Dataset", "ATUS JSD", "Top-5 drift", "Novelty/day", "Effective types",
               "LLM overall"], main),
        "## Activity statistics · `tab:activity_detail`",
        f"Ten users per dataset over 200 days. ATUS reference from {data['diaries']:,} mapped diaries.",
        table(["Dataset", "Episodes", "Activities", "Coverage (%)", "Effective types", "ATUS JSD",
               "Novelty/day"], detail),
        "## LLM judgments · `tab:longitudinal_judgments`",
        "Reports show valid / sufficient. Pairwise scores include the number of retained comparisons "
        "in parentheses. The mean includes the number of dimensions.",
        table(["Dataset", "Reports", "Realism", "Diversity", "Plausibility", "Pair realism",
               "Pair diversity", "Pair plausibility", "Pair mean"], ratings),
    ]


def interest(data):
    results = []
    for name in COHORTS:
        stats = data[name]["summary"]
        results.append([name, spread(stats["top5"]), spread(stats["top5_nonempty"]),
                        spread(stats["missing"], 1)])
    return [
        "# Interest drift · `tab:interest_drift_robustness`",
        "Mean ± sample standard deviation across five users per dataset over 90 days.",
        table(["Dataset", "Top-5", "Top-5 + nonempty", "Missing days"],
              results),
    ]


def ablation(data):
    columns = [("Effective types", "effective_types", 2), ("Novelty/day", "novelty", 3),
               ("Interest drift", "drift", 3), ("Template rate (%)", "template_percent", 2),
               ("Cross-day chains", "chains", 0), ("Consistency (%)", "consistency_percent", 2),
               ("Mean chain span (days)", "mean_span", 2),
               ("Activities/day", "activities_per_day", 2)]
    return [
        "# Component ablation · `tab:synthesis_ablation`",
        "Feng Haoran, 10 September to 8 December 2025. The last two rows support the accompanying text.",
        table(["Metric", "Full model", "Objective only", "Subjective only", "No planning"],
              [[label, *(f"{data[v][key]:.{n}f}" for v in VARIANTS)] for label, key, n in columns]),
    ]


def geolocation(data):
    matched, full = data["matched_jsd"], data["descriptive"]
    matrices = []
    for ref in REFERENCES:
        matrices.extend([f"### {ref}", table(["Metric", *METHODS], [
            [label, *(f"{matched[ref][method][k]:.4f}" for method in METHODS)]
            for k, label in SCALES.items()])])
    desc = []
    for name, stats in full.items():
        desc.append([name, stats["days"], *(f"{stats[k]['mean']:.2f} / {stats[k]['median']:.2f}"
                     for k in SCALES), f"{stats['slots']:.2f}"])
    return [
        "# Beijing mobility",
        "## Coverage-matched JSD · `tab:mobility_three_references`",
        f"Mean of 50 samples of {data['days_per_sample']} days. The GeoLife panel also appears in "
        "`tab:longitudinal_summary` (b).",
        *matrices,
        "## Full-sample statistics · `tab:mobility_full_sample_scales`",
        "Cells give mean / median. The final column is the mean observed half-hour slots per day.",
        table(["Dataset", "Days", *SCALES.values(), "Slots"], desc),
    ]


def statistics(data):
    s = data["general"]
    phone = s["phone_categories"].most_common()
    beijing = data["beijing"]
    return [
        "# Dataset statistics",
        "## LifeBench · `tab:lifebench_summary`",
        table(["Measure", "Value"], [
            ["People", s["people"]], ["Person-days", s["days"]], ["Events", s["events"]],
            ["Events/person", f"{s['events_per_person']:.1f}"],
            ["Events/day", f"{s['events_per_day']:.2f}"],
            ["Phone records", s["phone"]], ["Phone records/day", f"{s['phone_per_day']:.2f}"],
            ["Questions", s["questions"]], ["Question labels", s["labels"]],
            ["Relationships/person", s["relationships"]], ["Persona tokens/person", s["persona_tokens"]],
            ["Phone record tokens/person", s["phone_tokens"]],
        ]),
        "## Categories · `tab:lifebench_categories`",
        "QA labels can overlap. The two rankings are independent.",
        table(["Code", "QA type", "Labels", "Phone category", "Records"],
              [[j, label, s["qa_categories"][label], *phone[j]] for j, label in enumerate(QA.values())]),
        "## Beijing profiles · `tab:mobility_subset_profiles`",
        table(["Persona", "Places"], [
            *beijing["places"].items(),
            ["Sum of person-level unique places", beijing["sum"]],
            ["Cross-person union of unique places", beijing["union"]],
        ]),
        "## External history sizes · `tab:dataset_comparison`",
        table(["Dataset", "Items", "Mean tokens/person"],
              [[name, s["items"], f"{s['tokens_per_person']:.1f}"] for name, s in data["external"].items()]),
    ]
