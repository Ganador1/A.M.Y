"""Strict, code-owned grammar for small image classifiers. No generated code."""
from __future__ import annotations

FAMILIES = ("mlp", "cnn", "separable_cnn", "mixer", "transformer")
MAX_PARAMETERS = 250000
SPACE = {
    "mlp": {"widths": "list of 1..3 values from 32,64,96,128", "block": ["plain", "residual", "gated"],
            "activation": ["relu", "gelu", "silu", "tanh"], "layer_norm": [False, True], "dropout": [0.0, 0.1, 0.2]},
    "cnn": {"channels": [[8, 16], [16, 32], [16, 32, 64], [32, 64]], "kernel_size": [3, 5],
            "activation": ["relu", "gelu", "silu"], "group_norm": [False, True], "dropout": [0.0, 0.1, 0.2]},
    "mixer": {"width": [32, 64], "depth": [1, 2, 3], "patch_size": [4, 7], "token_hidden": [16, 32, 64],
              "channel_expansion": [2, 4], "activation": ["relu", "gelu", "silu"], "dropout": [0.0, 0.1, 0.2]},
    "transformer": {"width": [32, 64], "depth": [1, 2, 3], "patch_size": [4, 7], "heads": [2, 4],
                    "ff_mult": [2, 4], "activation": ["relu", "gelu"], "dropout": [0.0, 0.1, 0.2]},
}
SPACE["separable_cnn"] = SPACE["cnn"].copy()
BASELINE = {"family": "mlp", "widths": [64, 64], "block": "plain", "activation": "relu",
            "layer_norm": True, "dropout": 0.0}


def validate_architecture(value):
    if not isinstance(value, dict) or value.get("family") not in FAMILIES:
        raise ValueError("family must be one of: " + ", ".join(FAMILIES))
    spec = SPACE[value["family"]]
    if set(value) != {"family", *spec}:
        raise ValueError("required keys for " + value["family"] + ": family," + ",".join(spec))
    for key, choices in spec.items():
        actual = value[key]
        if key == "widths":
            if (not isinstance(actual, list) or not 1 <= len(actual) <= 3
                    or any(type(v) is not int or v not in (32, 64, 96, 128) for v in actual)):
                raise ValueError("widths must be 1..3 integers from 32,64,96,128")
        elif key == "channels":
            if not isinstance(actual, list) or any(type(v) is not int for v in actual) or actual not in choices:
                raise ValueError("invalid channels")
        elif not any(type(actual) is type(c) and actual == c for c in choices):
            if key != "dropout" or type(actual) not in (int, float) or actual not in choices:
                raise ValueError("invalid " + key)
    return {k: (list(v) if isinstance(v, list) else float(v) if k == "dropout" else v) for k, v in value.items()}


def build_model(architecture):
    import torch
    from torch import nn
    a = validate_architecture(architecture)
    activation = {"relu": nn.ReLU, "gelu": nn.GELU, "silu": nn.SiLU, "tanh": nn.Tanh}[a["activation"]]

    class DenseBlock(nn.Module):
        def __init__(self, incoming, outgoing):
            super().__init__()
            self.branch = nn.Sequential(nn.Linear(incoming, outgoing),
                nn.LayerNorm(outgoing) if a["layer_norm"] else nn.Identity(), activation(), nn.Dropout(a["dropout"]))
            if a["block"] != "plain":
                self.skip = nn.Identity() if incoming == outgoing else nn.Linear(incoming, outgoing, bias=False)
            if a["block"] == "gated":
                self.gate = nn.Linear(incoming, outgoing)

        def forward(self, x):
            z = self.branch(x)
            if a["block"] == "plain":
                return z
            if a["block"] == "residual":
                return (z + self.skip(x)) / 2 ** 0.5
            g = torch.sigmoid(self.gate(x))
            return g * z + (1 - g) * self.skip(x)

    class MixerBlock(nn.Module):
        def __init__(self, width, tokens):
            super().__init__()
            self.norm1, self.norm2 = nn.LayerNorm(width), nn.LayerNorm(width)
            self.token = nn.Sequential(nn.Linear(tokens, a["token_hidden"]), activation(), nn.Dropout(a["dropout"]),
                                       nn.Linear(a["token_hidden"], tokens), nn.Dropout(a["dropout"]))
            self.channel = nn.Sequential(nn.Linear(width, width * a["channel_expansion"]), activation(),
                nn.Dropout(a["dropout"]), nn.Linear(width * a["channel_expansion"], width), nn.Dropout(a["dropout"]))

        def forward(self, x):
            x = x + self.token(self.norm1(x).transpose(1, 2)).transpose(1, 2)
            return x + self.channel(self.norm2(x))

    class Patches(nn.Module):
        def __init__(self):
            super().__init__()
            width, patch = a["width"], a["patch_size"]
            tokens = (28 // patch) ** 2
            self.embedding = nn.Conv2d(1, width, kernel_size=patch, stride=patch)
            if a["family"] == "mixer":
                self.blocks = nn.Sequential(*(MixerBlock(width, tokens) for _ in range(a["depth"])))
            else:
                self.position = nn.Parameter(torch.randn(1, tokens, width) * 0.02)
                layer = nn.TransformerEncoderLayer(width, a["heads"], width * a["ff_mult"],
                    dropout=a["dropout"], activation=a["activation"], batch_first=True, norm_first=True)
                self.blocks = nn.TransformerEncoder(layer, a["depth"], enable_nested_tensor=False)
                # Encoder clones start with equal parameters by default. Initialize
                # each block independently rather than silently inheriting that quirk.
                for block in self.blocks.layers:
                    nn.init.xavier_uniform_(block.self_attn.in_proj_weight)
                    nn.init.zeros_(block.self_attn.in_proj_bias)
                    for module in block.modules():
                        if isinstance(module, nn.Linear):
                            module.reset_parameters()
            self.norm, self.head = nn.LayerNorm(width), nn.Linear(width, 10)

        def forward(self, x):
            x = self.embedding(x.reshape(-1, 1, 28, 28)).flatten(2).transpose(1, 2)
            if a["family"] == "transformer":
                x = x + self.position
            return self.head(self.norm(self.blocks(x)).mean(1))

    if a["family"] == "mlp":
        widths = [784, *a["widths"]]
        model = nn.Sequential(*(DenseBlock(i, o) for i, o in zip(widths, widths[1:])), nn.Linear(widths[-1], 10))
    elif a["family"] in ("cnn", "separable_cnn"):
        layers = [nn.Unflatten(1, (1, 28, 28))]
        incoming = 1
        for outgoing in a["channels"]:
            kernel = a["kernel_size"]
            if a["family"] == "separable_cnn":
                layers.extend([nn.Conv2d(incoming, incoming, kernel, padding=kernel//2, groups=incoming),
                               nn.Conv2d(incoming, outgoing, 1)])
            else:
                layers.append(nn.Conv2d(incoming, outgoing, kernel, padding=kernel//2))
            layers.extend([nn.GroupNorm(1, outgoing) if a["group_norm"] else nn.Identity(),
                           activation(), nn.MaxPool2d(2), nn.Dropout(a["dropout"])])
            incoming = outgoing
        layers.extend([nn.AdaptiveAvgPool2d((2, 2)), nn.Flatten(), nn.Linear(incoming * 4, 10)])
        model = nn.Sequential(*layers)
    else:
        model = Patches()
    if sum(p.numel() for p in model.parameters()) > MAX_PARAMETERS:
        raise ValueError(f"architecture exceeds {MAX_PARAMETERS} parameters")
    return model


def random_architectures(seed, per_family=4):
    import random
    rng = random.Random(seed)
    output = []
    for family in FAMILIES:
        selected = []
        while len(selected) < per_family:
            a = {"family": family}
            for key, choices in SPACE[family].items():
                a[key] = [rng.choice([32, 64, 96, 128]) for _ in range(rng.choice([1, 2, 3]))] if key == "widths" else rng.choice(choices)
            if a == BASELINE or a in selected:
                continue
            try:
                build_model(a)
            except ValueError:
                continue
            selected.append(a)
        output.extend(selected)
    return output
