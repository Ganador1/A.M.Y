"""Official Fashion-MNIST bytes and deterministic balanced subsets, offline at run time."""
from functools import lru_cache
import gzip
import hashlib
import json
import os
from pathlib import Path
import struct

FILES = {
    "train-images-idx3-ubyte.gz": "8d4fb7e6c68d591d4c3dfef9ec88bf0d",
    "train-labels-idx1-ubyte.gz": "25c81989df183df01b3e8a0aad5dffbe",
    "t10k-images-idx3-ubyte.gz": "bef4ecab320f06d8554ea6380940ec79",
    "t10k-labels-idx1-ubyte.gz": "bb300cfdad3c16e7a12a480ee83cd310",
}
BASE_URL = "https://raw.githubusercontent.com/zalandoresearch/fashion-mnist/master/data/fashion/"


def data_root():
    value = os.getenv("AMY_ML_DATA_ROOT")
    if not value:
        raise ValueError("operator must configure AMY_ML_DATA_ROOT containing verified Fashion-MNIST archives")
    return Path(value).resolve()


def source_manifest():
    root = data_root()
    files = {}
    for name, expected in FILES.items():
        raw = (root / name).read_bytes()
        if hashlib.md5(raw).hexdigest() != expected:
            raise ValueError("official dataset checksum mismatch: " + name)
        files[name] = {"sha256": hashlib.sha256(raw).hexdigest(), "md5": expected,
                       "source_url": BASE_URL + name, "bytes": len(raw)}
    return {"dataset": "Fashion-MNIST", "license": "MIT", "files": files,
            "train_examples_per_class": 300, "validation_examples_per_class": 100,
            "test_examples_per_class": 200, "subset_seed": 9023926}


@lru_cache(maxsize=2)
def _load(root_string):
    import numpy as np
    root = Path(root_string)
    for name, expected in FILES.items():
        if hashlib.md5((root / name).read_bytes()).hexdigest() != expected:
            raise ValueError("official dataset checksum mismatch: " + name)
    def load_images(prefix, count):
        raw = gzip.decompress((root / f"{prefix}-images-idx3-ubyte.gz").read_bytes())
        if struct.unpack(">IIII", raw[:16]) != (2051, count, 28, 28) or len(raw) != 16 + count * 784:
            raise ValueError("invalid image archive")
        return np.frombuffer(raw, dtype=np.uint8, offset=16).reshape(count, 784)
    def load_labels(prefix, count):
        raw = gzip.decompress((root / f"{prefix}-labels-idx1-ubyte.gz").read_bytes())
        if struct.unpack(">II", raw[:8]) != (2049, count) or len(raw) != 8 + count:
            raise ValueError("invalid label archive")
        return np.frombuffer(raw, dtype=np.uint8, offset=8)
    images, labels = load_images("train", 60000), load_labels("train", 60000)
    test_images, test_labels = load_images("t10k", 10000), load_labels("t10k", 10000)
    rng = np.random.default_rng(9023926)
    train, validation, test = [], [], []
    for label in range(10):
        indices = rng.permutation(np.flatnonzero(labels == label))
        train.extend(indices[:300])
        validation.extend(indices[300:400])
        test.extend(rng.permutation(np.flatnonzero(test_labels == label))[:200])
    train, validation, test = [rng.permutation(values) for values in (train, validation, test)]
    origin = {"official_train_indices": train.tolist(), "official_validation_indices": validation.tolist(),
              "official_test_indices": test.tolist(), "test_archive_distinct": True}
    x = np.concatenate([images[train], images[validation], test_images[test]]).astype(np.float32) / 255
    y = np.concatenate([labels[train], labels[validation], test_labels[test]]).astype(np.int64)
    return x, y, np.arange(3000), np.arange(3000, 4000), np.arange(4000, 6000), origin


def dataset():
    return _load(str(data_root()))[:5]


def origin_indices():
    return _load(str(data_root()))[5]
