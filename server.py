import json
import math
import mimetypes
import os
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen
from urllib.parse import unquote, urlsplit

from graph import build_graph, distance_matrix, get_path
from knapsack import knapsack
from parcels import Parcel, load_data
from sorting import merge_sort
from tsp import nearest_neighbor


ROOT = Path(__file__).resolve().parent
WEB_ROOT = ROOT / "web"
OSM_DATASET_ID = "gurugram"
OSM_DEFAULT_CAPACITY = 25
OSRM_BASE_URL = os.environ.get("OSRM_BASE_URL", "https://router.project-osrm.org").rstrip("/")
OSRM_TIMEOUT_SECONDS = 10
OSRM_RESPONSE_LIMIT = 1_000_000
OSM_LOCATIONS = (
    (77.0266, 28.4595),
    (77.0350, 28.4600),
    (77.0200, 28.4660),
    (77.0300, 28.4700),
    (77.0410, 28.4630),
    (77.0180, 28.4540),
    (77.0380, 28.4510),
)
OSM_NODE_LABELS = {
    0: "Depot · Gurugram",
    1: "Drop-off 01 · Gurugram",
    2: "Drop-off 02 · Gurugram",
    3: "Drop-off 03 · Gurugram",
    4: "Drop-off 04 · Gurugram",
    5: "Drop-off 05 · Gurugram",
    6: "Drop-off 06 · Gurugram",
}
OSM_PARCELS = [
    Parcel(1, 4, 88, 4, 1),
    Parcel(2, 7, 82, 3, 2),
    Parcel(3, 3, 48, 14, 3),
    Parcel(4, 8, 92, 9, 4),
    Parcel(5, 5, 65, 6, 2),
    Parcel(6, 6, 80, 7, 5),
    Parcel(7, 4, 58, 11, 6),
    Parcel(8, 9, 98, 5, 1),
    Parcel(9, 3, 44, 14, 4),
    Parcel(10, 6, 76, 8, 3),
]
OSRM_CACHE_LOCK = threading.Lock()
OSRM_MATRIX_CACHE = None
OSRM_ROUTE_CACHE = {}
DATASETS = {
    "small": ROOT / "data" / "small.json",
    "medium": ROOT / "data" / "medium.json",
    "large": ROOT / "data" / "large.json",
}
MAX_BODY_SIZE = 1_000_000


class RoutingError(Exception):
    pass


def load_dataset(name):
    if name not in DATASETS:
        raise ValueError("Choose one of the available datasets: small, medium, or large.")
    parcels, n_nodes, edges, capacity = load_data(DATASETS[name])
    return parcels, n_nodes, edges, capacity


def run_plan(name, capacity_override=None):
    if name == OSM_DATASET_ID:
        return run_osm_plan(capacity_override)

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


def run_osm_plan(capacity_override=None):
    parcels = OSM_PARCELS
    default_capacity = OSM_DEFAULT_CAPACITY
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
    stops = sorted({parcel.dest for parcel in selected})
    if stops:
        road_distances = _get_osrm_matrix()
        route_nodes = [0] + stops
        distances = {
            origin: {destination: road_distances[origin][destination] / 1000 for destination in route_nodes}
            for origin in route_nodes
        }
    else:
        distances = {0: {0: 0}}
    matrix_seconds = time.perf_counter() - started

    started = time.perf_counter()
    route, _ = nearest_neighbor(stops, 0, distances)
    tsp_seconds = time.perf_counter() - started

    started = time.perf_counter()
    if stops:
        road_route = _get_osrm_route(route)
        node_coordinates = road_route["nodeCoordinates"]
        map_geometry = road_route["geometry"]
        legs = [
            {
                "from": origin,
                "to": destination,
                "distance": round(distance / 1000, 2),
                "path": [origin, destination],
            }
            for (origin, destination), distance in zip(
                zip(route, route[1:]),
                road_route["legDistances"],
            )
        ]
    else:
        node_coordinates = {"0": list(OSM_LOCATIONS[0])}
        map_geometry = []
        legs = []
    routing_seconds = matrix_seconds + time.perf_counter() - started
    total_distance = round(sum(leg["distance"] for leg in legs), 2)

    return {
        "dataset": OSM_DATASET_ID,
        "capacity": capacity,
        "defaultCapacity": default_capacity,
        "nNodes": len(OSM_LOCATIONS),
        "edgeCount": 0,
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
        "edges": [],
        "mapGeometry": map_geometry,
        "nodeCoordinates": node_coordinates,
        "nodeLabels": {str(node): label for node, label in OSM_NODE_LABELS.items()},
        "roadSource": "OpenStreetMap via OSRM",
        "mapSummary": "Gurugram OSM · demo stops",
        "timings": {
            "sort": sort_seconds,
            "knapsack": knapsack_seconds,
            "dijkstra": routing_seconds,
            "tsp": tsp_seconds,
        },
    }


def _osrm_coordinates(nodes):
    return ";".join(
        f"{OSM_LOCATIONS[node][0]:.6f},{OSM_LOCATIONS[node][1]:.6f}"
        for node in nodes
    )


def _fetch_osrm_json(service, nodes, query=""):
    if not OSRM_BASE_URL.startswith(("http://", "https://")):
        raise RoutingError("OSRM_BASE_URL must use HTTP or HTTPS.")
    url = f"{OSRM_BASE_URL}/{service}/v1/driving/{_osrm_coordinates(nodes)}"
    if query:
        url = f"{url}?{query}"
    request = Request(
        url,
        headers={
            "Accept": "application/json",
            "User-Agent": "CourierPlanner/1.0 (Gurugram route planning demo)",
        },
    )
    try:
        with urlopen(request, timeout=OSRM_TIMEOUT_SECONDS) as response:
            body = response.read(OSRM_RESPONSE_LIMIT + 1)
    except HTTPError as error:
        raise RoutingError(f"OSRM returned HTTP {error.code}.") from error
    except (TimeoutError, URLError) as error:
        raise RoutingError("OSRM road routing is temporarily unavailable.") from error

    if len(body) > OSRM_RESPONSE_LIMIT:
        raise RoutingError("OSRM response exceeded the size limit.")
    try:
        payload = json.loads(body.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as error:
        raise RoutingError("OSRM returned an invalid response.") from error
    if not isinstance(payload, dict) or payload.get("code") != "Ok":
        message = payload.get("message") if isinstance(payload, dict) else None
        raise RoutingError(message or "OSRM could not find a valid road route.")
    return payload


def _get_osrm_matrix():
    global OSRM_MATRIX_CACHE
    with OSRM_CACHE_LOCK:
        if OSRM_MATRIX_CACHE is not None:
            return OSRM_MATRIX_CACHE

        payload = _fetch_osrm_json(
            "table",
            list(range(len(OSM_LOCATIONS))),
            "annotations=distance",
        )
        rows = payload.get("distances")
        if not isinstance(rows, list) or len(rows) != len(OSM_LOCATIONS):
            raise RoutingError("OSRM returned an incomplete road-distance matrix.")

        matrix = {}
        for origin, row in enumerate(rows):
            if not isinstance(row, list) or len(row) != len(OSM_LOCATIONS):
                raise RoutingError("OSRM returned an invalid road-distance matrix.")
            matrix[origin] = {}
            for destination, distance in enumerate(row):
                if (
                    isinstance(distance, bool)
                    or not isinstance(distance, (int, float))
                    or not math.isfinite(distance)
                    or distance < 0
                ):
                    raise RoutingError("OSRM could not route between all Gurugram demo stops.")
                matrix[origin][destination] = float(distance)

        OSRM_MATRIX_CACHE = matrix
        return OSRM_MATRIX_CACHE


def _get_osrm_route(route):
    route_key = tuple(route)
    with OSRM_CACHE_LOCK:
        cached = OSRM_ROUTE_CACHE.get(route_key)
        if cached is not None:
            return cached

        payload = _fetch_osrm_json("route", route_key, "overview=full&geometries=geojson&steps=false")
        routes = payload.get("routes")
        waypoints = payload.get("waypoints")
        if not isinstance(routes, list) or not routes or not isinstance(waypoints, list):
            raise RoutingError("OSRM returned an incomplete route.")
        if len(waypoints) != len(route):
            raise RoutingError("OSRM returned an invalid route waypoint list.")

        route_data = routes[0]
        if not isinstance(route_data, dict):
            raise RoutingError("OSRM returned an invalid route.")
        route_geometry = route_data.get("geometry")
        geometry = route_geometry.get("coordinates") if isinstance(route_geometry, dict) else None
        route_legs = route_data.get("legs")
        if (
            not isinstance(geometry, list)
            or len(geometry) > 100_000
            or not isinstance(route_legs, list)
            or len(route_legs) != len(route) - 1
        ):
            raise RoutingError("OSRM returned invalid route geometry.")

        clean_geometry = []
        for coordinate in geometry:
            if (
                not isinstance(coordinate, list)
                or len(coordinate) < 2
                or any(
                    isinstance(value, bool)
                    or not isinstance(value, (int, float))
                    or not math.isfinite(value)
                    for value in coordinate[:2]
                )
            ):
                raise RoutingError("OSRM returned invalid route coordinates.")
            clean_geometry.append([float(coordinate[0]), float(coordinate[1])])

        node_coordinates = {}
        for node, waypoint in zip(route, waypoints):
            location = waypoint.get("location") if isinstance(waypoint, dict) else None
            if (
                not isinstance(location, list)
                or len(location) != 2
                or any(
                    isinstance(value, bool)
                    or not isinstance(value, (int, float))
                    or not math.isfinite(value)
                    for value in location
                )
            ):
                raise RoutingError("OSRM returned invalid snapped stop coordinates.")
            node_coordinates[str(node)] = [float(location[0]), float(location[1])]

        leg_distances = []
        for leg in route_legs:
            distance = leg.get("distance") if isinstance(leg, dict) else None
            if (
                isinstance(distance, bool)
                or not isinstance(distance, (int, float))
                or not math.isfinite(distance)
                or distance < 0
            ):
                raise RoutingError("OSRM returned an invalid route distance.")
            leg_distances.append(float(distance))

        result = {
            "geometry": clean_geometry,
            "nodeCoordinates": node_coordinates,
            "legDistances": leg_distances,
        }
        if len(OSRM_ROUTE_CACHE) >= 32:
            OSRM_ROUTE_CACHE.pop(next(iter(OSRM_ROUTE_CACHE)))
        OSRM_ROUTE_CACHE[route_key] = result
        return result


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
            datasets.append({
                "id": OSM_DATASET_ID,
                "parcels": len(OSM_PARCELS),
                "nodes": len(OSM_LOCATIONS),
                "roads": "OpenStreetMap",
                "capacity": OSM_DEFAULT_CAPACITY,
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
        except RoutingError as error:
            self.send_json(502, {"error": str(error)})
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
