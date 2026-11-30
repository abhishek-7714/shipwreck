"""Procedural world: ports on a connected graph, zones, goods profiles, base and reference prices."""
from __future__ import annotations

from dataclasses import dataclass, field

from .config import DEFAULT, Config
from .rng import rng

NAME_POOL = (
    "Kessra", "Ombar", "Vesh", "Tal", "Marrow Bay", "Quillon", "Sarn", "Edrel", "Brisk", "Halvenport",
    "Coralis", "Dunmere", "Ilsa", "Jorvik Key", "Lanto", "Mirel", "Norrow", "Pellas", "Rookhaven", "Sablewick",
    "Tamsin", "Ulvar", "Varra", "Wexley", "Yarrow Point", "Zenna", "Ashgrove", "Belmor", "Corvane", "Dravis",
)


@dataclass
class World:
    seed: int
    ports: list                       # port names, index = port id
    zones: list                       # zone name per port
    edges: dict                       # (a, b) with a < b  -> {"days": float, "zone": str}
    goods: tuple
    produces: dict                    # port -> [good, good]
    demands: dict                     # port -> [good, good]
    port_base: dict                   # port -> {good: base mid price}
    ref_price: dict                   # good -> reference price (public)
    zone_names: list = field(default_factory=list)

    def neighbors(self, port: str) -> list:
        out = []
        for (a, b), e in self.edges.items():
            if a == port:
                out.append(b)
            elif b == port:
                out.append(a)
        return sorted(out, key=self.ports.index)

    def edge(self, a: str, b: str) -> dict | None:
        return self.edges.get((a, b) if self.ports.index(a) < self.ports.index(b) else (b, a))

    def is_connected(self) -> bool:
        seen, stack = {self.ports[0]}, [self.ports[0]]
        while stack:
            for n in self.neighbors(stack.pop()):
                if n not in seen:
                    seen.add(n)
                    stack.append(n)
        return len(seen) == len(self.ports)

    def degrees(self) -> dict:
        return {p: len(self.neighbors(p)) for p in self.ports}

    def to_dict(self) -> dict:
        return {
            "seed": self.seed,
            "ports": [{"name": p, "zone": z, "produces": self.produces[p], "demands": self.demands[p],
                       "base": self.port_base[p]} for p, z in zip(self.ports, self.zones)],
            "edges": [{"a": a, "b": b, **e} for (a, b), e in self.edges.items()],
            "ref_price": self.ref_price,
        }

    def __str__(self) -> str:
        lines = [f"World(seed={self.seed})"]
        for p, z in zip(self.ports, self.zones):
            nb = ", ".join(f"{n}:{self.edge(p, n)['days']}d/{self.edge(p, n)['zone']}" for n in self.neighbors(p))
            lines.append(f"  {p:<12} {z}  produces={self.produces[p]} demands={self.demands[p]}  -> {nb}")
        lines.append(f"  ref_price={self.ref_price}")
        return "\n".join(lines)


def _key(world_ports, a, b):
    return (a, b) if world_ports.index(a) < world_ports.index(b) else (b, a)


def generate(seed: int, config: Config | None = None) -> World:
    c = config or DEFAULT
    r = rng(seed, "map")
    n = c.n_ports
    names = r.sample(NAME_POOL, n)                 # random order = ring order
    zone_names = [f"Z{i + 1}" for i in range(c.n_zones)]
    # contiguous arcs of the ring form zones
    zones = [zone_names[min(i * c.n_zones // n, c.n_zones - 1)] for i in range(n)]

    def edge_days():
        steps = int((c.edge_days_max - c.edge_days_min) * 2)
        return c.edge_days_min + 0.5 * r.randint(0, steps)

    edges = {}
    for i in range(n):                             # ring: connected, degree 2
        a, b = names[i], names[(i + 1) % n]
        edges[_key(names, a, b)] = {"days": edge_days(), "zone": zones[i]}
    deg = {p: 2 for p in names}
    added, tries = 0, 0
    while added < c.extra_edges and tries < 200:   # chords, degree <= max_degree
        tries += 1
        i, j = r.sample(range(n), 2)
        a, b = names[i], names[j]
        k = _key(names, a, b)
        if k in edges or deg[a] >= c.max_degree or deg[b] >= c.max_degree:
            continue
        edges[k] = {"days": edge_days(), "zone": zones[i] if r.random() < 0.5 else zones[j]}
        deg[a] += 1
        deg[b] += 1
        added += 1

    goods = tuple(c.goods)
    # produce/demand: every good produced by >=1 port and demanded by >=1 port
    for _ in range(100):
        produces, demands = {}, {}
        for p in names:
            pick = r.sample(goods, 4)
            produces[p], demands[p] = sorted(pick[:2]), sorted(pick[2:])
        if all(any(g in produces[p] for p in names) and any(g in demands[p] for p in names) for g in goods):
            break

    port_base = {}
    for p in names:
        port_base[p] = {}
        for g, mean in zip(goods, c.good_base):
            v = mean * (1 + r.uniform(-c.base_jitter, c.base_jitter))
            if g in produces[p]:
                v *= c.produce_factor
            elif g in demands[p]:
                v *= c.demand_factor
            port_base[p][g] = round(v, 2)
    ref_price = {g: round(sum(port_base[p][g] for p in names) / n, 2) for g in goods}

    return World(seed=seed, ports=names, zones=zones, edges=edges, goods=goods, produces=produces,
                 demands=demands, port_base=port_base, ref_price=ref_price, zone_names=zone_names)


if __name__ == "__main__":
    import sys
    print(generate(int(sys.argv[1]) if len(sys.argv) > 1 else 7))
