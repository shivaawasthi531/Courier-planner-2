import json
from dataclasses import dataclass

@dataclass
class Parcel:
    id: int
    weight: int
    priority: int   # value for knapsack (higher = more important)
    deadline: int   # hours
    dest: int       # graph node

def load_data(path):
    with open(path) as f:
        d = json.load(f)
    parcels = [Parcel(**p) for p in d["parcels"]]
    return parcels, d["n_nodes"], d["edges"], d["capacity"]