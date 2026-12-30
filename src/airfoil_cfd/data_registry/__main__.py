"""Read-only project asset registry. No asset data is opened or transferred."""
from __future__ import annotations

import argparse
import json
from pathlib import Path, PurePosixPath

from airfoil_cfd.paths import project_root

CATEGORIES = ("data", "models", "experiments")
LOCATIONS = {"project", "comsol2027_evidence"}
STAGES = {"raw", "processed", "model", "experiment", "evidence"}


def _safe_path(base: Path, text: str) -> Path:
    if not isinstance(text, str) or not text or "\\" in text or ":" in text:
        raise ValueError("Registry accepts only relative POSIX-style paths")
    rel = PurePosixPath(text)
    if rel.is_absolute() or ".." in rel.parts or not rel.parts:
        raise ValueError(f"Unsafe asset path: {text}")
    anchor = base.resolve()
    resolved = (anchor / Path(*rel.parts)).resolve()
    if not resolved.is_relative_to(anchor):
        raise ValueError(f"Asset resolves outside its configured root: {text}")
    return resolved


def inspect_registries(root: Path | None = None, external: Path | None = None) -> list[dict]:
    """List known file/directory locations. External assets require an explicit root.

    A present status confirms path and type, not scientific validity, hashes, or contents.
    Missing files remain missing; no files are created.
    """
    root = (root or project_root()).resolve()
    results, seen = [], set()
    for cat in CATEGORIES:
        registry = root / cat / "registry.json"
        data = json.loads(registry.read_text(encoding="utf-8"))
        if data.get("schema_version") != 1 or data.get("category") != cat:
            raise ValueError(f"Unsupported registry schema/category: {registry}")
        for asset in data["assets"]:
            required = {"id", "path", "kind", "stage", "source", "location"}
            if set(asset) != required or asset["id"] in seen:
                raise ValueError(f"Invalid or duplicate registered asset: {asset.get('id')}")
            if asset["kind"] not in {"file", "directory"} or asset["location"] not in LOCATIONS or asset["stage"] not in STAGES:
                raise ValueError(f"Unrecognized asset metadata: {asset['id']}")
            if not all(isinstance(v,str) and v for v in asset.values()):
                raise ValueError("Asset metadata must be nonempty strings")
            seen.add(asset["id"])
            base = root if asset["location"] == "project" else external
            # Validate the path syntax even for external assets not mounted here.
            if base is None:
                _safe_path(root, asset["path"])
                status = "external_root_required"
                resolved = None
            else:
                resolved = _safe_path(base, asset["path"])
                if not resolved.exists():
                    status = "missing"
                elif (resolved.is_file() if asset["kind"] == "file" else resolved.is_dir()):
                    status = "present"
                else:
                    status = "wrong_type"
            results.append(dict(category=cat, **asset, status=status,
                                resolved_path=str(resolved) if resolved else None))
    return results


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, help="project checkout containing the registry JSON files")
    parser.add_argument("--external-root", type=Path, help="optional evidence root; no defaults or network discovery")
    args = parser.parse_args()
    values = inspect_registries(args.root, args.external_root)
    print(json.dumps(values, ensure_ascii=True, indent=2))
    if any(x["status"] in {"missing","wrong_type"} for x in values):
        raise SystemExit(1)


if __name__ == "__main__":
    main()
