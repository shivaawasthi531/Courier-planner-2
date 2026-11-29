# 🚚 Courier Planner

<div align="center">
  <img src="assets/courier-planner-3d.svg" alt="Isometric 3D-style city map showing an optimized courier route, delivery van, and route metrics" width="100%">
  <p><strong>Design & Analysis of Algorithms capstone · Python 3 · Gurugram, India</strong></p>
  <p>
    <a href="https://courier-planner.onrender.com/">Live dashboard</a>
    · <a href="https://courier-planner.onrender.com/#/planner">Route studio</a>
    · <a href="https://courier-planner.onrender.com/api/health">API health</a>
  </p>
  <p><strong>Sort the queue</strong> · <strong>Pack the van</strong> · <strong>Route every stop</strong></p>
</div>

Courier Planner turns a parcel queue into a capacity-aware delivery plan. Explore classic algorithms on reproducible datasets, or try the Gurugram demo using OpenStreetMap-based road distances and route geometry.

---

## Table of Contents
1. [Problem Statement](#1-problem-statement)
2. [System Design](#2-system-design)
3. [Data Design](#3-data-design)
4. [Algorithms Used](#4-algorithms-used)
5. [Project Structure](#5-project-structure)
6. [Installation and Execution](#6-installation-and-execution)
7. [Sample Output and Screenshots](#7-sample-output-and-screenshots)
8. [Performance Testing](#8-performance-testing)
9. [Correctness and Edge Cases](#9-correctness-and-edge-cases)
10. [Limitations](#10-limitations)
11. [Future Optimizations](#11-future-optimizations)
12. [Phase-wise Mapping](#12-phase-wise-mapping)

---

## 1. Problem Statement
A courier van starts at a depot with limited carrying capacity. There are more parcels waiting than the van can carry. Each parcel has a weight, an importance (priority) and a deadline, and must be delivered to a specific location on a road network.

The system answers three questions:
1. **Which parcels** should be loaded to maximize total priority within the weight limit?
2. **What are the shortest paths** between the depot and the delivery points?
3. **In what order** should the stops be visited so that the total travel distance stays low?

---

## 2. System Design

```
 ┌──────────────┐   ┌──────────────┐   ┌───────────────┐   ┌──────────────┐   ┌─────────────┐
 │ Load dataset │──▶│  Merge Sort  │──▶│ 0/1 Knapsack  │──▶│   Dijkstra   │──▶│ Nearest     │
 │ (JSON)       │   │ deadline,    │   │ (DP + back-   │   │ depot + stops│   │ Neighbor    │
 │              │   │ priority     │   │  tracking)    │   │ distance map │   │ TSP route   │
 └──────────────┘   └──────────────┘   └───────────────┘   └──────────────┘   └─────────────┘
                                                                                      │
                                                         Runtime of every stage ◀─────┘
```

**How the stages connect**
| Stage | Input | Output |
|---|---|---|
| Sorting | All parcels | Parcels ordered by earliest deadline, ties by higher priority |
| Knapsack | Sorted parcels, van capacity | Selected parcel list + max total priority |
| Dijkstra / OSRM | Synthetic graph or Gurugram road matrix | Shortest distance between selected stops and route geometry |
| Nearest-Neighbor | Distance matrix | Delivery order starting and ending at the depot, total length |

**Why this order?** The knapsack output decides *which destinations matter*, so graph processing and routing run only on the selected parcels' stops, not the whole city.

---

## 3. Data Design

### Parcel
| Field | Meaning |
|---|---|
| `id` | Unique parcel number |
| `weight` | Weight in kg (integer, used as knapsack weight) |
| `priority` | Importance 1–100 (used as knapsack value) |
| `deadline` | Hours until it must be delivered (used for sorting) |
| `dest` | Node number of the delivery point in the graph |

### Graph
- The `small`, `medium`, and `large` datasets use an **undirected, weighted** adjacency list (`dict: node -> [(neighbor, weight)]`).
- **Node 0 is the depot.** Other nodes are delivery locations.
- Synthetic edge weights represent road distance (1–20 km). The generator builds a spanning tree, then adds roads to create alternative routes.
- The `gurugram` option uses fixed demo stops with OSRM's OpenStreetMap-based road distance matrix and route geometry; no city graph is bundled.

### Datasets (`data/`)
| Dataset | Parcels | Locations | Purpose |
|---|---|---|---|
| `small.json` | 10 | 8 | Manual tracing, DP table evidence |
| `medium.json` | 100 | 40 | Moderate-size testing |
| `large.json` | 500 | 150 | Scalability check |
| `gurugram` | 10 | 7 | OSM road routing with demo parcel orders |

- Synthetic JSON datasets use a fixed seed (`42`), so results are **reproducible**. Gurugram parcel weights, priorities, and deadlines are fixed demo values.
- Van capacity is set to **40% of the total parcel weight**, so the knapsack has to leave some parcels behind.

Dataset format:
```json
{
  "n_nodes": 8,
  "capacity": 22,
  "edges": [[1, 0, 7], [2, 1, 12]],
  "parcels": [{"id": 1, "weight": 4, "priority": 60, "deadline": 12, "dest": 3}]
}
```

---

## 4. Algorithms Used

### 4.1 Merge Sort: parcel prioritization
- **Key:** `(deadline, -priority)` → earliest deadline first, higher priority wins ties.
- **Why Merge Sort:** guaranteed O(n log n) in every case and **stable**, so equal keys keep their original order. Quick Sort can degrade to O(n²) on bad pivots.
- **Time:** O(n log n) | **Space:** O(n)

### 4.2 0/1 Knapsack (Dynamic Programming): box filling
- **Item** = parcel, **weight** = parcel weight, **value** = parcel priority, **capacity** = van limit.
- `dp[i][w]` = best total priority using the first `i` parcels with capacity `w`.
- **Recurrence:**
  ```
  dp[i][w] = dp[i-1][w]                                   if weight_i > w
  dp[i][w] = max(dp[i-1][w], dp[i-1][w-weight_i] + value_i)   otherwise
  ```
- **Backtracking:** starting from `dp[n][W]`, if `dp[i][w] != dp[i-1][w]`, parcel `i` was taken, so reduce `w` by its weight and continue upward. This reconstructs the actual parcel list.
- **Why DP and not greedy:** a greedy pick (e.g. highest priority first) can fill the van with a few heavy parcels and miss a better combination. DP guarantees the **optimal** set.
- **Time:** O(n·W) | **Space:** O(n·W)
- **Note:** sorting does not change the optimal value of the knapsack. It gives a clean, deadline-ordered view of the parcels, and decides which of several equally optimal sets is returned.

### 4.3 Dijkstra's Algorithm: shortest paths
- Used by the bundled synthetic datasets. It uses a **min-heap** (`heapq`) for the priority queue and skips stale heap entries.
- Runs once from the depot and once from every delivery stop, building a **distance matrix** and a `prev` map for reconstructing the real road path.
- Works because all edge weights are non-negative.
- **Time:** O((V + E) log V) per source | **Space:** O(V)
- The Gurugram option instead requests an OSM-based distance matrix and route geometry from OSRM; it does not report those provider results as local Dijkstra runs.

### 4.3.1 Why Dijkstra before TSP
For bundled datasets, the selected stops are not directly connected. Dijkstra converts the road network into a **complete graph of shortest distances** between stops, which is exactly what the TSP heuristic needs. The Gurugram option supplies that matrix through OSRM.

### 4.4 Nearest-Neighbor TSP: route planning
1. Start at the depot.
2. Repeatedly move to the **closest unvisited stop**.
3. After the last stop, return to the depot.
- **Time:** O(k²) for k stops | **Space:** O(k)
- **Approximation:** TSP is NP-hard; exact solutions are exponential (O(k!) brute force, O(k²·2ᵏ) Held-Karp). Nearest-Neighbor is a fast greedy heuristic. It is **not guaranteed optimal**, and on general graphs it can be noticeably worse than the best tour, but it is simple and fast.

### Complexity Summary
| Stage | Algorithm | Time | Space |
|---|---|---|---|
| Sort | Merge Sort | O(n log n) | O(n) |
| Pack | 0/1 Knapsack | O(n·W) | O(n·W) |
| Shortest paths | Dijkstra (heap) | O(k · (V+E) log V) | O(V + k²) |
| Route | Nearest Neighbor | O(k²) | O(k) |

These complexity figures describe the local algorithm pipeline. OSRM request latency depends on network conditions and the configured routing service.

---

## 5. Project Structure
```
courier-planner/
├── README.md             # this file
├── assets/               # isometric README illustration
├── main.py               # runs the full pipeline, times each stage
├── parcels.py            # Parcel dataclass + dataset loader
├── sorting.py            # merge sort
├── knapsack.py           # DP table, backtracking, table printer
├── graph.py              # graph builder, Dijkstra, distance matrix, path rebuild
├── tsp.py                # nearest-neighbor heuristic
├── benchmark.py          # multi-size runtime test + chart
├── server.py             # web frontend and JSON API
├── tests/                # focused OSM routing tests
├── web/                  # inline HTML, CSS, and JavaScript
├── generate_data.py      # creates small/medium/large datasets
├── data/                 # JSON datasets
└── outputs/              # screenshots and runtime_chart.png
```

---

## 6. Installation and Execution

**Requirements:** Python 3.8+ and `matplotlib` (only for the runtime chart).

```bash
# 1. Install dependency
pip install matplotlib

# 2. Generate datasets
python generate_data.py

# 3. Run the full pipeline on a dataset
python main.py data/small.json
python main.py data/medium.json
python main.py data/large.json

# 4. Run the benchmark (creates outputs/runtime_chart.png)
python benchmark.py
```

`main.py` prints: sorted parcels → DP table (for small inputs) → selected parcels and total weight → delivery order and route length → full road path → runtime of each stage.

### Web app

The project also includes a responsive dispatch dashboard backed by the same Python algorithms. It visualizes the road network and optimized itinerary, compares algorithm timings, and includes an animated WebGL liquid background (with reduced-motion support).

```bash
python server.py
```

Open [http://127.0.0.1:8000](http://127.0.0.1:8000). The app provides Overview, Route studio, Algorithms, and Benchmarks views. Select a bundled dataset or Gurugram OSM routing and set the van capacity. The backend returns the selected load, route, and per-stage timings. The complete frontend markup, styling, and JavaScript are contained in `web/index.html`; use the theme button to switch between light and dark modes.

The local JSON API is served by the same process:

| Method | Endpoint | Purpose |
|---|---|---|
| `GET` | `/health` | Deployment health check |
| `GET` | `/api/health` | Backend health |
| `GET` | `/api/datasets` | Available dataset summaries, including Gurugram OSM routing |
| `POST` | `/api/plan` | Plan a dataset (`{"dataset":"small","capacity":20}` or `{"dataset":"gurugram"}`) |
| `POST` | `/api/benchmark` | Average three runs per dataset |

No separate frontend build or third-party Python web framework is required.

### Gurugram OpenStreetMap routing

The Route studio includes a Gurugram option. Its parcel weights, priorities, deadlines, and six delivery stops are clearly labeled demo data; the fixed stop coordinates are sent to OSRM for OSM-based road distances and route geometry. Sorting, knapsack selection, and nearest-neighbor stop ordering still run in this Python backend. This is road-network routing, not live traffic or address geocoding.

The server caches the road-distance matrix and up to 32 ordered routes in memory. By default it uses the public OSRM demo server, which is not an availability guarantee. For production traffic, configure `OSRM_BASE_URL` to an OSRM instance you operate or have permission to use. The map credits © OpenStreetMap contributors; OSM data is available under the [Open Database License](https://www.openstreetmap.org/copyright).

While the dashboard is open, the browser checks the frontend (`/`) and backend (`/api/health`) every five minutes and displays their health in the sidebar. This heartbeat stops when the browser page is closed or suspended; it does not guarantee an always-on Render free service. Render free web services can spin down after 15 minutes without inbound traffic. Use an always-on paid instance if the service must remain available when nobody has the dashboard open.

### Deploy on Render

The root `render.yaml` defines one Python web service for both the frontend and backend. In Render, choose **New → Blueprint**, connect this repository, and apply the `courier-planner` service. The Blueprint uses Render's `PORT`, exposes `/health` for deployment checks, and selects the free plan. After deployment, verify `/`, `/health`, and `/api/health` on the generated `onrender.com` URL. The free plan can sleep when idle.

---

## 7. Sample Output and Screenshots

### Small dataset: full trace
![Small run](outputs/01_small_run.png)

### Large dataset
![Large run](outputs/02_large_run.png)

### Benchmark run
![Benchmark](outputs/03_benchmark_run.png)

---

## 8. Performance Testing

**Method**
- Parcel counts: `10, 50, 100, 200, 400, 800`; graph nodes = `max(10, n/2)`.
- Each size is run **3 times** and the average is taken, using `time.perf_counter()`.
- Stages timed separately: sort, knapsack, Dijkstra, TSP.
- The benchmark covers the local synthetic pipeline and excludes network-dependent OSRM timings.

![Runtime chart](outputs/runtime_chart.png)

Run `python benchmark.py` to regenerate the chart for your machine.

**Observations**
- **Knapsack dominates** the runtime as input grows, matching O(n·W): both the parcel count and the capacity (which scales with total weight) increase.
- **Merge sort stays small** and grows close to n log n.
- **Dijkstra** grows with the number of selected stops, since it runs once per stop on a larger graph.
- **Nearest-Neighbor** is negligible here, but its O(k²) cost would matter for thousands of stops.
- The chart uses a **log scale** because the stage times differ by orders of magnitude.

---

## 9. Correctness and Edge Cases
- **DP verification:** the DP table for the small dataset was checked by hand; the selected parcels' weights sum to ≤ capacity and their priorities sum to `dp[n][W]`.
- **Route verification:** bundled route length equals the sum of Dijkstra shortest distances between consecutive stops. Gurugram leg distances come from OSRM.
- **Connected graph:** the generator guarantees every node is reachable, so Dijkstra never returns infinity for a valid stop.
- **Multiple parcels, same destination:** destinations are de-duplicated, so a stop is visited once.
- **Parcel heavier than capacity:** skipped automatically by the DP recurrence.
- **Reproducibility:** fixed random seed gives the same datasets on every run.

---

## 10. Limitations
- Nearest-Neighbor does not guarantee the shortest tour.
- Only **one trip** is planned; leftover parcels are not scheduled.
- Deadlines are used for ordering only; the route does not check that each deadline is actually met.
- Knapsack needs integer weights and uses O(n·W) memory.
- The bundled synthetic graph is undirected and static. OSM routing does not include live traffic or address geocoding.

---

## 11. Future Optimizations
1. **1D knapsack array:** reduces space from O(n·W) to O(W) when only the optimal value is needed.
2. **2-opt local search** on the NN route to remove crossing paths and shorten the tour.
3. **Held-Karp DP** for exact TSP when the number of stops is small (≤ 15).
4. **Cache Dijkstra results** and avoid recomputing for repeated depot queries.
5. **Multi-trip planning:** repeat knapsack on the remaining parcels until all are delivered.
6. **Deadline-aware routing:** penalize or reorder stops that would miss a deadline.
7. **A\* search** with a heuristic when coordinates are available.

---

## 12. Phase-wise Mapping
| Phase | Marks | Where it is covered |
|---|---|---|
| 1. Problem design and planning | 20 | Sections 1, 2, 3, 4 |
| 2. Prioritization and box filling | 20 | 4.1, 4.2, `sorting.py`, `knapsack.py`, small-run screenshot |
| 3. Route maker and graph processing | 20 | 4.3, 4.4, `graph.py`, `tsp.py`, route output |
| 4. Performance testing and optimization | 20 | Sections 8, 11, `benchmark.py`, runtime chart |
| 5. Report and demonstration | 20 | This README, screenshots, execution steps |

---

## Author
**Shiva Awasthi**, B.Tech CSE, K.R. Mangalam University, Gurugram
Faculty: Dr. Shweta Agarwal