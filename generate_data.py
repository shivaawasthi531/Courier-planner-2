import json, random
from dataclasses import asdict
from parcels import Parcel

def make_dataset(n_parcels, n_nodes, seed=42):
    rnd = random.Random(seed)
    edges = []
    for v in range(1, n_nodes):                      # spanning tree => connected graph
        edges.append([v, rnd.randint(0, v - 1), rnd.randint(1, 20)])
    for _ in range(n_nodes):                         # extra edges
        u, v = rnd.sample(range(n_nodes), 2)
        edges.append([u, v, rnd.randint(1, 20)])
    parcels = [Parcel(i + 1, rnd.randint(1, 10), rnd.randint(1, 100),
                      rnd.randint(1, 48), rnd.randint(1, n_nodes - 1))
               for i in range(n_parcels)]
    capacity = int(0.4 * sum(p.weight for p in parcels))
    return parcels, n_nodes, edges, capacity

if __name__ == "__main__":
    for name, (n, nodes) in {"small": (10, 8), "medium": (100, 40), "large": (500, 150)}.items():
        parcels, nn, edges, cap = make_dataset(n, nodes)
        with open(f"data/{name}.json", "w") as f:
            json.dump({"n_nodes": nn, "edges": edges, "capacity": cap,
                       "parcels": [asdict(p) for p in parcels]}, f, indent=1)
    print("Datasets created in data/")