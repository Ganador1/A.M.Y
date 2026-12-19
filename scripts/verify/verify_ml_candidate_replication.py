"""Offline integrity and prediction replay for the fixed candidate replication."""
from __future__ import annotations

import argparse
import hashlib
import json
import math
from pathlib import Path

import numpy as np

SOURCE_ROOT=Path(__file__).resolve().parents[2]


def sha(path): return hashlib.sha256(Path(path).read_bytes()).hexdigest()
def canonical(value): return json.dumps(value,sort_keys=True,separators=(",",":"),allow_nan=False).encode()


def verify(root: Path) -> dict:
    root=Path(root)
    try:
        seal=json.loads((root/"seal.json").read_text())
        actual={str(path.relative_to(root)):sha(path) for path in sorted(root.rglob("*"))
                if path.is_file() and path.name!="seal.json"}
        assert actual==seal["files"] and hashlib.sha256(canonical(actual)).hexdigest()==seal["root_sha256"]
        origin=json.loads((root/"data-origin.json").read_text());splits=origin["splits"]
        prior_train=set(origin["excluded_previous_train"]);prior_test=set(origin["excluded_previous_test"])
        seen_train=set();seen_test=set()
        for split in splits:
            train=set(split["official_train_indices"]);val=set(split["official_validation_indices"]);test=set(split["official_test_indices"])
            assert len(train)==6000 and len(val)==1000 and len(test)==2000
            assert train.isdisjoint(val) and (train|val).isdisjoint(prior_train|seen_train)
            assert test.isdisjoint(prior_test|seen_test)
            seen_train|=train|val;seen_test|=test
        result=json.loads((root/"result.json").read_text());pairs=result["pairs"]
        protocol=result["protocol"]
        for name,expected in protocol["source_sha256"].items():
            assert sha(SOURCE_ROOT/name)==expected,"replication source changed"
        assert len(pairs)==10
        replay=[]
        for pair in pairs:
            for name,row in pair["models"].items():
                path=root/"replicates"/pair["split"]/str(pair["training_seed"])/name/"test-predictions.npz"
                with np.load(path,allow_pickle=False) as data:
                    accuracy=float(np.mean(np.argmax(data["logits"],axis=1)==data["labels"]))
                assert abs(accuracy-row["test"]["accuracy"])<1e-12
            difference=100*(pair["models"]["adaptive-07"]["test"]["accuracy"]-
                            pair["models"]["baseline-cnn"]["test"]["accuracy"])
            assert abs(difference-pair["adaptive_minus_cnn_pp"])<1e-12;replay.append(difference)
        summary=result["quantitative_summary"];values=np.array(replay);mean=float(values.mean())
        se=float(values.std(ddof=1)/math.sqrt(len(values)))
        assert abs(mean-summary["mean_paired_difference_pp"])<1e-12
        assert np.allclose([mean-2.262*se,mean+2.262*se],summary["t_95_interval_pp"])
        return {"passed":True,"files":len(actual),"prediction_replays":20,"paired_replicates":10,
                "root_sha256":seal["root_sha256"]}
    except Exception as exc:
        return {"passed":False,"error":type(exc).__name__+": "+str(exc)}


if __name__=="__main__":
    parser=argparse.ArgumentParser();parser.add_argument("root",type=Path);args=parser.parse_args()
    output=verify(args.root);print(json.dumps(output,indent=2));raise SystemExit(output.get("passed") is not True)
