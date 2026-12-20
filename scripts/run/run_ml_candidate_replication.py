"""Paired, preregistered replication of adaptive-07 against the fixed CNN."""
from __future__ import annotations

import argparse
import gzip
import hashlib
import json
import math
import os
from pathlib import Path
import sys
import time

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "atlas"))
from app.ml_architecture_lab import CNN_BASELINE, build_model, metrics
from app.ml_evolution_data import origin_indices
from app.ml_fashion_data import FILES, data_root
from app.ml_training_slots import training_slot

SCHEMA = "amy.ml_candidate_replication.v1"
SPLIT_SEEDS = [2026092401, 2026092402]
TRAINING_SEEDS = [17, 29, 43, 71, 101]
EPOCHS = 30
ADAPTIVE_07 = {"family": "graph", "stem": 16, "activation": "gelu", "norm": True,
               "dropout": 0.1, "head": "spatial", "nodes": [
                   {"inputs": [-1], "merge": "add", "op": "conv3", "channels": 32, "pool": True},
                   {"inputs": [0], "merge": "add", "op": "conv3", "channels": 64, "pool": True},
                   {"inputs": [1], "merge": "add", "op": "conv3", "channels": 64, "pool": False}]}


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def write(path, value):
    path = Path(path); path.parent.mkdir(parents=True, exist_ok=True)
    temporary = Path(str(path) + ".tmp")
    temporary.write_bytes(json.dumps(value, sort_keys=True, indent=2, allow_nan=False).encode() + b"\n")
    temporary.replace(path)


def load_official():
    root = data_root()
    for name, expected in FILES.items():
        if hashlib.md5((root / name).read_bytes()).hexdigest() != expected:
            raise ValueError("official dataset checksum mismatch: " + name)
    images = np.frombuffer(gzip.decompress((root / "train-images-idx3-ubyte.gz").read_bytes()),
                           dtype=np.uint8, offset=16).reshape(60000, 784)
    labels = np.frombuffer(gzip.decompress((root / "train-labels-idx1-ubyte.gz").read_bytes()),
                           dtype=np.uint8, offset=8)
    test_images = np.frombuffer(gzip.decompress((root / "t10k-images-idx3-ubyte.gz").read_bytes()),
                                dtype=np.uint8, offset=16).reshape(10000, 784)
    test_labels = np.frombuffer(gzip.decompress((root / "t10k-labels-idx1-ubyte.gz").read_bytes()),
                                dtype=np.uint8, offset=8)
    return images, labels, test_images, test_labels


def make_splits():
    images, labels, test_images, test_labels = load_official()
    old = origin_indices()
    used_train = set(old["excluded_previous_train_and_validation"] + old["official_train_indices"] +
                     old["official_validation_indices"])
    used_test = set(old["excluded_previous_test"] + old["official_test_indices"])
    splits = []
    claimed_train, claimed_test = set(), set()
    for split_number, seed in enumerate(SPLIT_SEEDS):
        rng = np.random.default_rng(seed); train=[]; validation=[]; test=[]
        for label in range(10):
            available = np.setdiff1d(np.flatnonzero(labels == label), list(used_train | claimed_train))
            rows = rng.permutation(available)
            train.extend(rows[:600]); validation.extend(rows[600:700])
            available_test = np.setdiff1d(np.flatnonzero(test_labels == label), list(used_test | claimed_test))
            test.extend(rng.permutation(available_test)[:200])
        claimed_train.update(train); claimed_train.update(validation); claimed_test.update(test)
        splits.append({"id": f"split-{split_number+1}", "seed": seed,
                       "official_train_indices": list(map(int, train)),
                       "official_validation_indices": list(map(int, validation)),
                       "official_test_indices": list(map(int, test))})
    return images, labels, test_images, test_labels, splits, sorted(used_train), sorted(used_test)


def train_once(architecture, seed, train_x, train_y, validation_x, validation_y, test_x, test_y):
    import random
    import torch
    torch.set_num_threads(1); torch.use_deterministic_algorithms(True)
    random.seed(seed); np.random.seed(seed); torch.manual_seed(seed)
    model = build_model(architecture)
    optimizer = torch.optim.AdamW(model.parameters(), lr=0.001, weight_decay=0.0001)
    tx = torch.from_numpy(train_x); ty = torch.from_numpy(train_y)
    vx = torch.from_numpy(validation_x); qx = torch.from_numpy(test_x)
    order_rng = torch.Generator().manual_seed(seed + 10000); curve=[]
    for epoch in range(EPOCHS):
        model.train(); total=0.0
        for batch in torch.randperm(len(tx), generator=order_rng).split(128):
            optimizer.zero_grad(set_to_none=True)
            loss = torch.nn.functional.cross_entropy(model(tx[batch]), ty[batch])
            if not torch.isfinite(loss): raise ValueError("non-finite training loss")
            loss.backward(); optimizer.step(); total += loss.item() * len(batch)
        model.eval()
        with torch.no_grad(): validation_logits=np.concatenate([model(x).numpy() for x in vx.split(128)])
        curve.append({"epoch": epoch + 1, "training_loss": total / len(tx),
                      "validation": metrics(validation_logits, validation_y)})
    with torch.no_grad(): test_logits=np.concatenate([model(x).numpy() for x in qx.split(128)])
    return test_logits, curve, sum(parameter.numel() for parameter in model.parameters())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    args = parser.parse_args(); output = args.directory.resolve()
    output.mkdir(parents=True, exist_ok=False)
    images, labels, test_images, test_labels, splits, excluded_train, excluded_test = make_splits()
    protocol = {"schema": SCHEMA, "models": {"adaptive-07": ADAPTIVE_07, "baseline-cnn": CNN_BASELINE},
                "selection": "none; both models fixed before replication", "split_seeds": SPLIT_SEEDS,
                "training_seeds": TRAINING_SEEDS, "paired_replicates": 10, "epochs": EPOCHS,
                "train_per_split": 6000, "validation_per_split": 1000, "test_per_split": 2000,
                "primary_metric": "mean paired test-accuracy difference in percentage points",
                "test_policy": "two new mutually disjoint official test subsets; never used for selection",
                "source_sha256": {str(path.relative_to(ROOT)): sha(path) for path in (
                    Path(__file__).resolve(), ROOT/"atlas/app/ml_architecture_lab.py",
                    ROOT/"atlas/app/ml_evolution_graph.py", ROOT/"atlas/app/ml_evolution_data.py")},
                "dataset_sha256": {name: hashlib.sha256((data_root()/name).read_bytes()).hexdigest() for name in FILES}}
    write(output / "protocol.json", protocol)
    write(output / "data-origin.json", {"splits": splits, "excluded_previous_train": excluded_train,
                                         "excluded_previous_test": excluded_test})
    results=[]; started=time.time()
    for split in splits:
        train=np.array(split["official_train_indices"]); val=np.array(split["official_validation_indices"])
        test=np.array(split["official_test_indices"])
        train_x=images[train].astype(np.float32)/255; train_y=labels[train].astype(np.int64)
        val_x=images[val].astype(np.float32)/255; val_y=labels[val].astype(np.int64)
        test_x=test_images[test].astype(np.float32)/255; test_y=test_labels[test].astype(np.int64)
        for seed in TRAINING_SEEDS:
            pair={"split":split["id"],"split_seed":split["seed"],"training_seed":seed,"models":{}}
            for name,architecture in protocol["models"].items():
                with training_slot(): logits,curve,parameters=train_once(architecture,seed,train_x,train_y,val_x,val_y,test_x,test_y)
                folder=output/"replicates"/split["id"]/str(seed)/name;folder.mkdir(parents=True)
                np.savez_compressed(folder/"test-predictions.npz",logits=logits,labels=test_y,official_indices=test)
                write(folder/"learning-curve.json",curve)
                score=metrics(logits,test_y)
                pair["models"][name]={"parameters":parameters,"test":score,
                                      "predictions_sha256":sha(folder/"test-predictions.npz"),
                                      "curve_sha256":sha(folder/"learning-curve.json")}
            pair["adaptive_minus_cnn_pp"]=100*(pair["models"]["adaptive-07"]["test"]["accuracy"]-
                                                pair["models"]["baseline-cnn"]["test"]["accuracy"])
            results.append(pair);write(output/"progress.json",{"completed_pairs":len(results),"total_pairs":10})
    differences=np.array([row["adaptive_minus_cnn_pp"] for row in results]);n=len(differences)
    mean=float(differences.mean());se=float(differences.std(ddof=1)/math.sqrt(n));critical=2.262
    summary={"paired_replicates":n,"adaptive_mean_test_accuracy":float(np.mean([r["models"]["adaptive-07"]["test"]["accuracy"] for r in results])),
             "cnn_mean_test_accuracy":float(np.mean([r["models"]["baseline-cnn"]["test"]["accuracy"] for r in results])),
             "mean_paired_difference_pp":mean,"paired_difference_sd_pp":float(differences.std(ddof=1)),
             "t_95_interval_pp":[mean-critical*se,mean+critical*se],"elapsed_seconds":time.time()-started,
             "novelty_claimed":False}
    write(output/"result.json",{"schema":SCHEMA,"status":"completed","protocol":protocol,
                                 "pairs":results,"quantitative_summary":summary,
                                 "limitations":["One dataset and two held-out subset draws do not establish generality.",
                                                "The t interval treats ten paired training runs as replicates despite shared split structure.",
                                                "This replication tests stability, not architecture novelty."]})
    files={str(path.relative_to(output)):sha(path) for path in sorted(output.rglob("*")) if path.is_file() and path.name!="seal.json"}
    write(output/"seal.json",{"schema":SCHEMA,"files":files,
                               "root_sha256":hashlib.sha256(canonical(files)).hexdigest()})
    print(json.dumps(summary,sort_keys=True));return 0


if __name__ == "__main__":
    raise SystemExit(main())
