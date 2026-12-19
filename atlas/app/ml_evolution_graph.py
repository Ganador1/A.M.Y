"""Typed acyclic image-classifier programs. Operators are trusted; topology evolves."""
import copy
import random

MAX_CONV_LINEAR_MACS = 12_000_000
SPACE = {
    "family": "graph", "stem": [8, 16, 24], "activation": ["relu", "silu", "gelu"],
    "norm": [True, False], "dropout": [0.0, 0.1, 0.2], "head": ["avg", "spatial"],
    "nodes": "2..6 nodes, all ancestors of final node; each node has EXACT fields below",
    "node": {"inputs": "1..3 distinct indices: -1 is stem, 0..i-1 are prior nodes; ascending order",
             "merge": ["add", "concat"], "op": ["conv3", "conv5", "sep3", "sep5", "pointwise", "avg3",
                                                        "dilated3", "bottleneck", "residual3", "se"],
             "channels": [8, 16, 24, 32, 48, 64], "pool": [True, False]},
    "semantics": "Stem conv3+norm+activation+maxpool gives 14x14. Merge inputs are average-pooled to smallest grid. Add projects each input to output channels and sums/sqrt(n); concat is projected jointly. Operator then norm+activation+dropout, optional maxpool2 FLOOR: 14->7->3 (NOT 4). No grid below 3x3. Head avg=1x1/spatial=2x2 then linear10. Max250000 parameters and 12000000 Conv/Linear multiply-accumulates per image; profile returns exact grids and this compute proxy.",
}
SEED_GRAPH = {"family": "graph", "stem": 16, "activation": "relu", "norm": True,
              "dropout": 0.0, "head": "spatial", "nodes": [
                  {"inputs": [-1], "merge": "add", "op": "conv3", "channels": 32, "pool": True},
                  {"inputs": [0], "merge": "add", "op": "conv3", "channels": 64, "pool": True}]}


def validate(value):
    if not isinstance(value, dict) or set(value) != {"family", "stem", "activation", "norm", "dropout", "head", "nodes"}:
        raise ValueError("graph requires family,stem,activation,norm,dropout,head,nodes")
    if value["family"] != "graph":
        raise ValueError("family must be graph")
    for key in ("stem", "activation", "norm", "dropout", "head"):
        if not any(type(value[key]) is type(v) and value[key] == v for v in SPACE[key]):
            if key != "dropout" or type(value[key]) not in (int, float) or value[key] not in SPACE[key]:
                raise ValueError("invalid " + key)
    nodes = value["nodes"]
    if not isinstance(nodes, list) or not 2 <= len(nodes) <= 6:
        raise ValueError("graph requires 2..6 nodes")
    sizes = {-1: 14}
    for i, node in enumerate(nodes):
        if not isinstance(node, dict) or set(node) != {"inputs", "merge", "op", "channels", "pool"}:
            raise ValueError("each node requires inputs,merge,op,channels,pool")
        parents = node["inputs"]
        if (not isinstance(parents, list) or not 1 <= len(parents) <= 3 or
                any(type(p) is not int or p < -1 or p >= i for p in parents) or parents != sorted(set(parents))):
            raise ValueError("node inputs must be sorted distinct earlier indices or -1")
        for key in ("merge", "op", "channels", "pool"):
            if not any(type(node[key]) is type(v) and node[key] == v for v in SPACE["node"][key]):
                raise ValueError("invalid node " + key)
        if len(parents) == 1 and node["merge"] != "add":
            raise ValueError("single input uses canonical merge add")
        sizes[i] = min(sizes[p] for p in parents) // (2 if node["pool"] else 1)
        if sizes[i] < 3:
            raise ValueError("pooling would reduce grid below 3x3")
    ancestors = set()
    def visit(i):
        if i == -1 or i in ancestors:
            return
        ancestors.add(i)
        for parent in nodes[i]["inputs"]:
            visit(parent)
    visit(len(nodes) - 1)
    if len(ancestors) != len(nodes):
        raise ValueError("dead nodes are forbidden: every node must contribute to final output")
    result = copy.deepcopy(value)
    result["dropout"] = float(result["dropout"])
    return result


def architecture_profile(value):
    """Static Conv/Linear MAC count; excludes normalization, pooling and activation."""
    a = validate(value)
    sizes, channels = {-1: 14}, {-1: a['stem']}
    macs = 28 * 28 * a['stem'] * 9
    nodes = []
    for i, node in enumerate(a['nodes']):
        side = min(sizes[p] for p in node['inputs'])
        out = node['channels']
        if node['merge'] == 'concat':
            macs += side * side * sum(channels[p] for p in node['inputs']) * out
        else:
            macs += side * side * sum(channels[p] * out for p in node['inputs'] if channels[p] != out)
        op = node['op']
        if op.startswith('conv'):
            macs += side * side * out * out * int(op[-1]) ** 2
        elif op.startswith('sep'):
            macs += side * side * (out * int(op[-1]) ** 2 + out * out)
        elif op == 'pointwise':
            macs += side * side * out * out
        elif op == 'dilated3':
            macs += side * side * out * out * 9
        elif op == 'bottleneck':
            hidden = max(4, out // 4)
            macs += side * side * (out * hidden + hidden * hidden * 9 + hidden * out)
        elif op == 'residual3':
            macs += 2 * side * side * out * out * 9
        elif op == 'se':
            hidden = max(4, out // 4)
            macs += 2 * out * hidden
        sizes[i] = side // (2 if node['pool'] else 1)
        channels[i] = out
        nodes.append({'node': i, 'operator_input_side': side, 'output_side': sizes[i], 'channels': out})
    macs += out * (4 if a['head'] == 'spatial' else 1) * 10
    return {'conv_linear_macs_per_image': macs, 'max_conv_linear_macs_per_image': MAX_CONV_LINEAR_MACS,
            'within_compute_budget': macs <= MAX_CONV_LINEAR_MACS, 'nodes': nodes,
            'scope': 'Conv/Linear multiply-accumulates, not total FLOPs or wall time'}


def build_graph(value):
    import torch
    from torch import nn
    from torch.nn import functional as F
    a = validate(value)
    if not architecture_profile(a)['within_compute_budget']:
        raise ValueError('architecture exceeds 12000000 Conv/Linear MACs per image')
    activation = {"relu": nn.ReLU, "silu": nn.SiLU, "gelu": nn.GELU}[a["activation"]]
    def norm(c):
        return nn.GroupNorm(1, c) if a["norm"] else nn.Identity()
    def projection(c, out):
        return nn.Identity() if c == out else nn.Conv2d(c, out, 1, bias=False)
    class Node(nn.Module):
        def __init__(self, spec, channels):
            super().__init__()
            self.spec = spec
            c = spec["channels"]
            if spec["merge"] == "add":
                self.projections = nn.ModuleList([projection(channels[p], c) for p in spec["inputs"]])
            else:
                self.project = nn.Conv2d(sum(channels[p] for p in spec["inputs"]), c, 1, bias=False)
            op = spec["op"]
            if op.startswith("conv"):
                k = int(op[-1]); operator = nn.Conv2d(c, c, k, padding=k // 2)
            elif op.startswith("sep"):
                k = int(op[-1]); operator = nn.Sequential(nn.Conv2d(c, c, k, padding=k // 2, groups=c), nn.Conv2d(c, c, 1))
            elif op == "pointwise":
                operator = nn.Conv2d(c, c, 1)
            elif op == "dilated3":
                operator = nn.Conv2d(c, c, 3, padding=2, dilation=2)
            elif op == "bottleneck":
                hidden = max(4, c // 4)
                operator = nn.Sequential(
                    nn.Conv2d(c, hidden, 1), activation(),
                    nn.Conv2d(hidden, hidden, 3, padding=1), activation(),
                    nn.Conv2d(hidden, c, 1))
            elif op == "residual3":
                class Residual3(nn.Module):
                    def __init__(self):
                        super().__init__()
                        self.path = nn.Sequential(nn.Conv2d(c, c, 3, padding=1), norm(c), activation(),
                                                  nn.Conv2d(c, c, 3, padding=1))

                    def forward(self, x):
                        return (x + self.path(x)) / 2 ** 0.5
                operator = Residual3()
            elif op == "se":
                class SqueezeExcitation(nn.Module):
                    def __init__(self):
                        super().__init__()
                        hidden = max(4, c // 4)
                        self.gate = nn.Sequential(nn.AdaptiveAvgPool2d(1), nn.Conv2d(c, hidden, 1),
                                                  activation(), nn.Conv2d(hidden, c, 1), nn.Sigmoid())

                    def forward(self, x):
                        return x * self.gate(x)
                operator = SqueezeExcitation()
            else:
                operator = nn.AvgPool2d(3, stride=1, padding=1)
            self.transform = nn.Sequential(operator, norm(c), activation(), nn.Dropout2d(a["dropout"]),
                                           nn.MaxPool2d(2) if spec["pool"] else nn.Identity())

        def forward(self, values):
            incoming = [values[p] for p in self.spec["inputs"]]
            size = min(v.shape[-1] for v in incoming)
            incoming = [F.adaptive_avg_pool2d(v, size) if v.shape[-1] != size else v for v in incoming]
            if self.spec["merge"] == "add":
                x = sum(p(v) for p, v in zip(self.projections, incoming)) / len(incoming) ** 0.5
            else:
                x = self.project(torch.cat(incoming, dim=1))
            return self.transform(x)

    class Graph(nn.Module):
        def __init__(self):
            super().__init__()
            self.stem = nn.Sequential(nn.Conv2d(1, a["stem"], 3, padding=1), norm(a["stem"]), activation(), nn.MaxPool2d(2))
            channels = {-1: a["stem"]}
            self.nodes = nn.ModuleList()
            for i, spec in enumerate(a["nodes"]):
                self.nodes.append(Node(spec, channels)); channels[i] = spec["channels"]
            side = 1 if a["head"] == "avg" else 2
            self.head = nn.Sequential(nn.AdaptiveAvgPool2d(side), nn.Flatten(), nn.Linear(channels[len(a["nodes"])-1] * side**2, 10))

        def forward(self, x):
            values = {-1: self.stem(x.reshape(-1, 1, 28, 28))}
            for i, node in enumerate(self.nodes):
                values[i] = node(values)
            return self.head(values[len(self.nodes)-1])
    model = Graph()
    if sum(p.numel() for p in model.parameters()) > 250000:
        raise ValueError("architecture exceeds 250000 parameters")
    return model


def random_graphs(seed, count):
    rng = random.Random(seed)
    result = []
    while len(result) < count:
        a = {key: rng.choice(SPACE[key]) for key in ("stem", "activation", "norm", "dropout", "head")}
        a.update(family="graph", nodes=[])
        for i in range(rng.randint(2, 6)):
            # Chain backbone guarantees every node contributes; extra edges permit branching.
            parents = [i - 1]
            options = list(range(-1, i - 1))
            rng.shuffle(options)
            parents = sorted(parents + options[:rng.randint(0, min(2, len(options)))])
            a["nodes"].append({"inputs": parents, "merge": rng.choice(["add", "concat"]) if len(parents)>1 else "add",
                               "op": rng.choice(SPACE["node"]["op"]), "channels": rng.choice(SPACE["node"]["channels"]),
                               "pool": rng.random() < 0.3})
        try:
            build_graph(a)
        except ValueError:
            continue
        if a != SEED_GRAPH and a not in result:
            result.append(a)
    return result
