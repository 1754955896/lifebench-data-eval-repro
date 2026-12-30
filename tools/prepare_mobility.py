"""Pack the six half-hour grids without row keys, source IDs or pickled objects."""
import argparse
from pathlib import Path

import numpy as np

FILES = {
    "LifeBench-Beijing": "results/lifebench_5p_300d_new.npz",
    "WorldMove": "data/WorldMove/342_CN_Beijing.npz",
    "CoPB": "data/CoPB/copb_beijing_half_hour_missing.npz",
    "ChinaMobile": "data/WorldMove/reference_chinamobile_beijing.npz",
    "Tencent POI": "data/WorldMove/reference_tencent_poi_beijing.npz",
    "GeoLife": "data/WorldMove/reference_geolife_beijing.npz",
}


def pack(root, target):
    target.mkdir(parents=True, exist_ok=True)
    with np.load(root / FILES["LifeBench-Beijing"]) as source:
        coords = source["coords"]
        assert tuple(source["grid_shape"]) == (82, 155)
    np.save(target / "coords.npy", coords)
    for name, path in FILES.items():
        with np.load(root / path, allow_pickle=False) as source:
            if "coords" in source:
                np.testing.assert_allclose(coords, source["coords"])
            traj = source["traj"]
            assert traj.shape[1] == 48 and -1 <= traj.min() and traj.max() < len(coords)
            np.savez_compressed(target / f"{name}.npz", traj=traj.astype(np.int16))
            print(name, len(traj), flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path, help="evaluation/geolocation")
    parser.add_argument("target", type=Path)
    args = parser.parse_args()
    pack(args.source, args.target)
