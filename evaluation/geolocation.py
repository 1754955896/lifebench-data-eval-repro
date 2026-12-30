"""Matched JSD and unpaired descriptive statistics for half-hour Beijing grids."""
import math
import numpy as np

from .common import DATA

FOLDER = DATA / "mobility"
METHODS = ("LifeBench-Beijing", "WorldMove", "CoPB")
REFERENCES = ("ChinaMobile", "Tencent POI", "GeoLife")
BINS = {
    "jump_km": np.r_[-np.inf, np.arange(101), np.inf],
    "daily_km": np.r_[-np.inf, np.arange(0, 505, 5), np.inf],
    "radius_km": np.r_[-np.inf, np.arange(101), np.inf],
    "dwell_minutes": np.r_[-np.inf, np.arange(0, 1470, 30), np.inf],
    "daily_places": np.r_[-np.inf, np.arange(0.5, 49.5), np.inf],
}


def haversine(left, right):
    lon1, lat1 = np.radians(left.T)
    lon2, lat2 = np.radians(right.T)
    a = (np.sin((lat2-lat1)/2)**2 +
         np.cos(lat1) * np.cos(lat2) * np.sin((lon2-lon1)/2)**2)
    return 2 * 6371.0088 * np.arcsin(np.sqrt(np.clip(a, 0, 1)))


def features(traj, coords):
    # Each row is an independent day. Missing slots break both moves and stays.
    traj = traj[(traj >= 0).any(axis=1)]
    valid = traj >= 0
    n = valid.sum(axis=1)
    moved = traj[:, 1:] != traj[:, :-1]
    day, slot = np.nonzero(moved & valid[:, :-1] & valid[:, 1:])
    jumps = haversine(coords[traj[day, slot]], coords[traj[day, slot+1]])
    distances = np.bincount(day, weights=jumps, minlength=len(n)).astype(float)

    # Boundaries include both ends of every row, even for equal locations at midnight.
    boundary = np.ones((len(n), 49), dtype=bool)
    boundary[:, 1:-1] = moved
    r, col = np.nonzero(boundary)
    within_day = r[:-1] == r[1:]
    starts = (r[:-1][within_day], col[:-1][within_day])
    stays = np.diff(col)[within_day][valid[starts]] * 30
    ordered = np.sort(traj, axis=1)
    places = (ordered[:, 0] >= 0) + (ordered[:, 1:] != ordered[:, :-1]).sum(axis=1)

    # Local planar distance to the daily centroid, as in the source evaluation.
    lon, lat = np.moveaxis(coords[traj], 2, 0)
    center_lon = (lon * valid).sum(axis=1) / n
    center_lat = (lat * valid).sum(axis=1) / n
    x = (lon - center_lon[:, None]) * 111.32 * np.cos(np.radians(center_lat[:, None]))
    y = (lat - center_lat[:, None]) * 110.57
    radius = np.sqrt(((x*x + y*y) * valid).sum(axis=1) / n)
    return dict(jump_km=jumps, daily_km=distances, radius_km=radius,
                dwell_minutes=stays, daily_places=places)


def describe(traj, coords):
    chunks = [features(traj[i:i+8192], coords) for i in range(0, len(traj), 8192)]
    result = {}
    for metric in BINS:
        values = np.concatenate([part.pop(metric) for part in chunks])
        result[metric] = {"mean": float(values.mean()), "median": float(np.median(values))}
    counts = (traj >= 0).sum(axis=1)
    result["slots"] = float(counts[counts > 0].mean())
    result["days"] = len(traj)
    return result


def jsd(left, right, bins):
    def hist(values):
        counts = np.histogram(values, bins=bins)[0] + 1e-12
        return counts / counts.sum()
    p, q = hist(left), hist(right)
    mid = (p + q) / 2
    return float((p @ np.log(p/mid) + q @ np.log(q/mid)) / (2 * math.log(2)))


def grid(name, coords):
    with np.load(FOLDER / f"{name}.npz", allow_pickle=False) as data:
        traj = data["traj"]
    if traj.shape[1] != 48 or traj.min() < -1 or traj.max() >= len(coords):
        raise ValueError(f"Invalid Beijing grid for {name}")
    return traj


def eligible(traj, slots):
    return np.flatnonzero(np.count_nonzero(traj >= 0, axis=1) >= slots)


def run():
    coords = np.load(FOLDER / "coords.npy", allow_pickle=False)
    life, world, copb = (grid(name, coords) for name in METHODS)
    stats = {name: describe(x, coords) for name, x in zip(METHODS, (life, world, copb))}
    life = life[eligible(life, 48)]
    if len(life) != 265:
        raise ValueError("Expected 265 complete LifeBench days")
    wpool, cpool = eligible(world, 48), eligible(copb, 4)
    result = {}
    for name in REFERENCES:
        real = grid(name, coords)
        stats[name] = describe(real, coords)
        pool = eligible(real, 4)
        scores = {method: {key: [] for key in BINS} for method in METHODS}
        for seed in range(100, 150):
            rng = np.random.default_rng(seed)

            def sample(data, indices):
                return data[np.sort(rng.choice(indices, len(life), replace=False))]

            reference = sample(real, pool)
            samples = (life, sample(world, wpool), sample(copb, cpool))
            for method, synthetic in zip(METHODS, samples):
                visible = (reference >= 0) & (synthetic >= 0)
                left = features(np.where(visible, reference, -1), coords)
                right = features(np.where(visible, synthetic, -1), coords)
                for key, bins in BINS.items():
                    scores[method][key].append(jsd(left[key], right[key], bins))
        result[name] = {method: {key: float(np.mean(v)) for key, v in table.items()}
                        for method, table in scores.items()}
        del real
    return {"days_per_sample": len(life), "matched_jsd": result, "descriptive": stats}
