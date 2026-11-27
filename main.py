import sys, time
from parcels import load_data
from sorting import merge_sort
from knapsack import knapsack, print_table
from graph import build_graph, distance_matrix, get_path
from tsp import nearest_neighbor

DEPOT = 0

def run_pipeline(parcels, n_nodes, edges, capacity, verbose=False):
    t = {}

    s = time.perf_counter()
    sorted_p = merge_sort(parcels, key=lambda p: (p.deadline, -p.priority))
    t["sort"] = time.perf_counter() - s

    s = time.perf_counter()
    best, chosen, dp = knapsack(sorted_p, capacity)
    t["knapsack"] = time.perf_counter() - s

    s = time.perf_counter()
    g = build_graph(n_nodes, edges)
    stops = sorted({p.dest for p in chosen})
    D, P = distance_matrix(g, [DEPOT] + stops)
    t["dijkstra"] = time.perf_counter() - s

    s = time.perf_counter()
    route, total = nearest_neighbor(stops, DEPOT, D)
    t["tsp"] = time.perf_counter() - s

    if verbose:
        print("=== Sorted parcels (deadline, priority desc) ===")
        for p in sorted_p[:10]:
            print(p)
        print(f"\n=== Knapsack (capacity={capacity}) ===")
        if len(dp) <= 15 and capacity <= 40:
            print_table(dp)
        print("Best total priority:", best)
        print("Selected parcel IDs:", [p.id for p in chosen],
              "| total weight:", sum(p.weight for p in chosen))
        print("\n=== Route ===")
        print("Delivery order:", route)
        print("Total route length:", total)
        full = [DEPOT]
        for a, b in zip(route, route[1:]):
            full += get_path(P[a], b)[1:]
        print("Full road path:", full)
        print("\n=== Runtime (s) ===")
        for k, v in t.items():
            print(f"{k:<10} {v:.6f}")
    return t

if __name__ == "__main__":
    path = sys.argv[1] if len(sys.argv) > 1 else "data/small.json"
    parcels, n_nodes, edges, cap = load_data(path)
    run_pipeline(parcels, n_nodes, edges, cap, verbose=True)