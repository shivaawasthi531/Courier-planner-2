import matplotlib.pyplot as plt
from generate_data import make_dataset
from main import run_pipeline

SIZES = [10, 50, 100, 200, 400, 800]
REPEAT = 3
steps = ["sort", "knapsack", "dijkstra", "tsp"]
results = {s: [] for s in steps}

for n in SIZES:
    parcels, nn, edges, cap = make_dataset(n, max(10, n // 2))
    runs = [run_pipeline(parcels, nn, edges, cap) for _ in range(REPEAT)]
    for s in steps:
        results[s].append(sum(r[s] for r in runs) / REPEAT)
    print(f"n={n:<4}", {s: round(results[s][-1], 5) for s in steps})

plt.figure(figsize=(8, 5))
for s in steps:
    plt.plot(SIZES, results[s], marker="o", label=s)
plt.yscale("log")
plt.xlabel("Number of parcels")
plt.ylabel("Time (s, log scale)")
plt.title("Mini-Courier Planner: runtime per step")
plt.legend(); plt.grid(True, alpha=0.3)
plt.savefig("outputs/runtime_chart.png", dpi=150, bbox_inches="tight")
print("Saved outputs/runtime_chart.png")