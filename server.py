import json
import mimetypes
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote, urlsplit

from graph import build_graph, distance_matrix, get_path
from knapsack import knapsack
from parcels import load_data
from sorting import merge_sort
from tsp import nearest_neighbor


ROOT = Path(__file__).resolve().parent
WEB_ROOT = ROOT / "web"
DATASETS = {
    "small": ROOT / "data" / "small.json",
    "medium": ROOT / "data" / "medium.json",
    "large": ROOT / "data" / "large.json",
}
MAX_BODY_SIZE = 1_000_000


def load_dataset(name):
    if name not in DATASETS:
        raise ValueError("Choose one of the available datasets: small, medium, or large.")
    parcels, n_nodes, edges, capacity = load_data(DATASETS[name])
    return parcels, n_nodes, edges, capacity


def run_plan(name, capacity_override=None):
    parcels, n_nodes, edges, default_capacity = load_dataset(name)
    capacity = default_capacity if capacity_override is None else capacity_override
    if isinstance(capacity, bool) or not isinstance(capacity, int) or capacity < 0:
        raise ValueError("Capacity must be a non-negative whole number.")
    maximum_capacity = sum(parcel.weight for parcel in parcels)
    if capacity > maximum_capacity:
        raise ValueError(f"Capacity cannot exceed the total parcel weight ({maximum_capacity} kg).")

    started = time.perf_counter()
    sorted_parcels = merge_sort(parcels, key=lambda parcel: (parcel.deadline, -parcel.priority))
    sort_seconds = time.perf_counter() - started

    started = time.perf_counter()
    best_priority, selected, _ = knapsack(sorted_parcels, capacity)
    knapsack_seconds = time.perf_counter() - started

    started = time.perf_counter()
    graph = build_graph(n_nodes, edges)
    stops = sorted({parcel.dest for parcel in selected})
    distances, predecessors = distance_matrix(graph, [0] + stops)
    dijkstra_seconds = time.perf_counter() - started

    started = time.perf_counter()
    route, total_distance = nearest_neighbor(stops, 0, distances)
    tsp_seconds = time.perf_counter() - started

    legs = []
    for origin, destination in zip(route, route[1:]):
        road_path = get_path(predecessors[origin], destination)
        legs.append({
            "from": origin,
            "to": destination,
            "distance": distances[origin][destination],
            "path": road_path,
        })

    return {
        "dataset": name,
        "capacity": capacity,
        "defaultCapacity": default_capacity,
        "nNodes": n_nodes,
        "edgeCount": len(edges),
        "parcels": [
            {
                "id": parcel.id,
                "weight": parcel.weight,
                "priority": parcel.priority,
                "deadline": parcel.deadline,
                "dest": parcel.dest,
                "selected": parcel in selected,
            }
            for parcel in sorted_parcels
        ],
        "selectedIds": [parcel.id for parcel in selected],
        "selectedCount": len(selected),
        "totalParcels": len(parcels),
        "totalWeight": sum(parcel.weight for parcel in selected),
        "bestPriority": best_priority,
        "route": route,
        "totalDistance": total_distance,
        "legs": legs,
        "edges": edges,
        "timings": {
            "sort": sort_seconds,
            "knapsack": knapsack_seconds,
            "dijkstra": dijkstra_seconds,
            "tsp": tsp_seconds,
        },
    }


class PlannerHandler(BaseHTTPRequestHandler):
    server_version = "CourierPlanner/1.0"

    def send_json(self, status, payload):
        body = json.dumps(payload, separators=(",", ":"), allow_nan=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def read_json(self):
        content_length = self.headers.get("Content-Length", "")
        try:
            length = int(content_length)
        except ValueError as error:
            raise ValueError("A valid Content-Length header is required.") from error
        if length < 0 or length > MAX_BODY_SIZE:
            raise ValueError("Request body is too large.")
        try:
            payload = json.loads(self.rfile.read(length))
        except (json.JSONDecodeError, UnicodeDecodeError) as error:
            raise ValueError("Request body must be valid JSON.") from error
        if not isinstance(payload, dict):
            raise ValueError("Request body must be a JSON object.")
        return payload

    def do_GET(self):
        path = unquote(urlsplit(self.path).path)
        if path in ("/health", "/api/health"):
            self.send_json(200, {"status": "ok", "service": "courier-planner"})
            return
        if path == "/api/datasets":
            datasets = []
            for name in DATASETS:
                parcels, n_nodes, edges, capacity = load_dataset(name)
                datasets.append({
                    "id": name,
                    "parcels": len(parcels),
                    "nodes": n_nodes,
                    "roads": len(edges),
                    "capacity": capacity,
                })
            self.send_json(200, {"datasets": datasets})
            return
        if path.startswith("/api/"):
            self.send_json(404, {"error": "API endpoint not found."})
            return
        self.serve_static(path)

    def do_POST(self):
        path = urlsplit(self.path).path
        if path not in ("/api/plan", "/api/benchmark"):
            self.send_json(404, {"error": "API endpoint not found."})
            return
        try:
            payload = self.read_json()
            if path == "/api/plan":
                name = payload.get("dataset", "small")
                if not isinstance(name, str):
                    raise ValueError("Dataset must be a string.")
                capacity = payload.get("capacity")
                result = run_plan(name, capacity)
                self.send_json(200, result)
                return

            results = []
            for name in DATASETS:
                timings = [run_plan(name)["timings"] for _ in range(3)]
                average = {
                    stage: sum(run[stage] for run in timings) / len(timings)
                    for stage in ("sort", "knapsack", "dijkstra", "tsp")
                }
                results.append({
                    "dataset": name,
                    "parcels": len(load_dataset(name)[0]),
                    "timings": average,
                })
            self.send_json(200, {"runs": results})
        except ValueError as error:
            self.send_json(400, {"error": str(error)})

    def serve_static(self, path):
        relative = "index.html" if path in ("/", "") else path.lstrip("/")
        requested = (WEB_ROOT / relative).resolve()
        if WEB_ROOT.resolve() not in requested.parents or not requested.is_file():
            self.send_error(404, "Not found")
            return
        content_type = mimetypes.guess_type(requested.name)[0] or "application/octet-stream"
        body = requested.read_bytes()
        self.send_response(200)
        self.send_header("Content-Type", f"{content_type}; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, format_string, *args):
        super().log_message(format_string, *args)


if __name__ == "__main__":
    from argparse import ArgumentParser

    parser = ArgumentParser(description="Run the Courier Planner web app.")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8000)
    options = parser.parse_args()
    server = ThreadingHTTPServer((options.host, options.port), PlannerHandler)
    print(f"Courier Planner is running at http://{options.host}:{options.port}")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nStopping Courier Planner.")
    finally:
        server.server_close()
