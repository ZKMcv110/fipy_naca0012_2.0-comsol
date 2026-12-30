"""Export the historical six-case batch to a fresh output directory; never modify MPH files."""
import argparse
from pathlib import Path
from .saved_flow_metrics import add_common_args, postprocess_client, process, write_new

from airfoil_cfd.paths import project_root

ROOT = project_root() / "comsol_3d_airfoil_radiator" / "generated_hybrid_hotspot_air_heat_sink"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input-dir", type=Path, default=ROOT)
    parser.add_argument("--output-dir", type=Path, required=True)
    add_common_args(parser)
    args = parser.parse_args()
    cases = [(c, g, args.input_dir / c / f"{c}_{g}_batch_result.mph")
             for c in ("baseline", "optimized") for g in ("coarse", "medium", "fine")]
    for _, _, path in cases:
        path.resolve(strict=True)
    args.output_dir.mkdir(parents=True, exist_ok=False)
    outputs = []
    with postprocess_client(args.legacy_version) as client:
        for case, grid, path in cases:
            model = client.load(str(path.resolve()))
            try:
                metrics = process(model, case, grid, path, profile=args.reference_profile,
                                  dataset=args.dataset)
                write_new(args.output_dir / f"{case}_{grid}_metrics.json", metrics)
                outputs.append(metrics)
            finally:
                client.remove(model)
    write_new(args.output_dir / "metrics_matrix.json", outputs)
    print(args.output_dir.resolve())


if __name__ == "__main__":
    main()
