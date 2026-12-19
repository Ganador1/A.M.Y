"""Verify an AMY execution directory offline, optionally against a pinned root."""
import argparse
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from core.execution_evidence import verify_run  # noqa: E402


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory")
    parser.add_argument("--expected-root", help="SHA-256 retained through a separately trusted channel")
    args = parser.parse_args()
    result = verify_run(args.directory, expected_root=args.expected_root)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    raise SystemExit(0 if result["integrity_verified"] else 1)
