"""Download official Fashion-MNIST archives and verify published checksums."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import hashlib
import importlib.util
import json
from pathlib import Path
import urllib.request

ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location("fashion_data", ROOT / "atlas/app/ml_fashion_data.py")
data = importlib.util.module_from_spec(spec)
spec.loader.exec_module(data)


def prepare(directory):
    directory.mkdir(parents=True, exist_ok=True)
    def download(item):
        name, expected = item
        path = directory / name
        if not path.exists():
            with urllib.request.urlopen(data.BASE_URL + name, timeout=90) as response:
                raw = response.read(40000000)
            if hashlib.md5(raw).hexdigest() != expected:
                raise ValueError("Downloaded bytes do not match published checksum: " + name)
            path.write_bytes(raw)
        raw = path.read_bytes()
        if hashlib.md5(raw).hexdigest() != expected:
            raise ValueError("Cached checksum mismatch: " + name)
        return name, {"sha256": hashlib.sha256(raw).hexdigest(), "md5": expected,
                      "source_url": data.BASE_URL + name, "bytes": len(raw)}
    with ThreadPoolExecutor(max_workers=4) as pool:
        files = dict(pool.map(download, data.FILES.items()))
    (directory / "download-manifest.json").write_text(json.dumps(files, indent=2) + "\n")
    print(json.dumps({"verified_archives": len(files), "directory": str(directory)}))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    prepare(parser.parse_args().directory.resolve())
