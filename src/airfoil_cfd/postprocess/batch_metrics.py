"""Export metrics for a single saved stationary hybrid-hotspot MPH; does not run a study."""
import argparse
from pathlib import Path
from .saved_flow_metrics import add_common_args, postprocess_client, process, write_new


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--case", required=True)
    parser.add_argument("--grid", required=True)
    add_common_args(parser)
    args = parser.parse_args()
    path = args.input.resolve(strict=True)
    if args.output.exists():
        parser.error("Choose a new output file; existing evidence is not overwritten")
    with postprocess_client(args.legacy_version) as client:
        model = client.load(str(path))
        try:
            metrics = process(model, args.case, args.grid, path,
                              profile=args.reference_profile, dataset=args.dataset)
            write_new(args.output, metrics)
        finally:
            client.remove(model)
    print(args.output.resolve())


if __name__ == "__main__":
    main()
