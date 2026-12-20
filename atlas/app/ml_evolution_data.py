"""Third disjoint Fashion-MNIST split, excluding both preceding study subsets."""
from functools import lru_cache
import gzip
import numpy as np
from .ml_fashion_data import data_root, source_manifest as sources
from .ml_evolution_prior_data import origin_indices as previous_origin

@lru_cache(maxsize=1)
def load():
    root = data_root(); sources()
    old = previous_origin()
    images = np.frombuffer(gzip.decompress((root/'train-images-idx3-ubyte.gz').read_bytes()), dtype=np.uint8, offset=16).reshape(60000,784)
    labels = np.frombuffer(gzip.decompress((root/'train-labels-idx1-ubyte.gz').read_bytes()), dtype=np.uint8, offset=8)
    ti = np.frombuffer(gzip.decompress((root/'t10k-images-idx3-ubyte.gz').read_bytes()), dtype=np.uint8, offset=16).reshape(10000,784)
    ty = np.frombuffer(gzip.decompress((root/'t10k-labels-idx1-ubyte.gz').read_bytes()), dtype=np.uint8, offset=8)
    excluded = sorted(set(old['official_train_indices'] + old['official_validation_indices'] + old['excluded_previous_train_and_validation']))
    excluded_test = sorted(set(old['official_test_indices'] + old['excluded_previous_test']))
    rng = np.random.default_rng(9232026); train=[]; val=[]; test=[]
    for label in range(10):
        rows = rng.permutation(np.setdiff1d(np.flatnonzero(labels==label), excluded))
        train.extend(rows[:600]); val.extend(rows[600:700])
        test.extend(rng.permutation(np.setdiff1d(np.flatnonzero(ty==label),excluded_test))[:200])
    # Balanced first-stage proxy uses first 300 of each class before shuffling.
    screen = np.concatenate([np.arange(c*600,c*600+300) for c in range(10)])
    x = np.concatenate([images[train], images[val], ti[test]]).astype(np.float32)/255
    y = np.concatenate([labels[train], labels[val], ty[test]]).astype(np.int64)
    origin = {'official_train_indices':list(map(int,train)),'official_validation_indices':list(map(int,val)),'official_test_indices':list(map(int,test)),
              'excluded_previous_train_and_validation':excluded,'excluded_previous_test':excluded_test,
              'previous_subset_seeds':[9023926,9231735],'subset_seed':9232026}
    return x,y,rng.permutation(np.arange(6000)),np.arange(6000,7000),np.arange(7000,9000),rng.permutation(screen),origin

def dataset(): return load()[:5]
def screen_indices(): return load()[5]
def origin_indices(): return load()[6]
def source_manifest():
    result=sources(); result.update(train_examples_per_class=600,validation_examples_per_class=100,
        test_examples_per_class=200,subset_seed=9232026,both_previous_study_images_excluded=True)
    return result
