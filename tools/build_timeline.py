"""Capture hash-pinned checkpoints from local raw saves, without distributing the saves."""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess

root = Path(__file__).resolve().parents[1]
parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("cli", type=Path)
parser.add_argument("directories", type=Path, nargs="+")
parser.add_argument("--out", type=Path, default=root / "registry/timeline")
args = parser.parse_args()
sources = {}
for region in ("platinum", "unova"):
    for row in json.loads((root / f"registry/{region}-sources.json").read_text()):
        file = next((p for d in args.directories if (p := d / row["file"]).is_file()
                     and hashlib.sha256(p.read_bytes()).hexdigest() == row["sha256"]), None)
        if file is None:
            raise ValueError(f"Missing or changed source: {row['file']}")
        sources[row["id"]] = file
        after = ["--after", sources[row["after"]]] if "after" in row else []
        subprocess.run([args.cli, "timeline", "capture", file, "--id", row["id"], "--out",
                        args.out / (row["id"] + ".json"), "--force", *after], check=True)
