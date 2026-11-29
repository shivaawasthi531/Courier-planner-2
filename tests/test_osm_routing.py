import unittest
from unittest.mock import patch

import server


class OSMRoutingTests(unittest.TestCase):
    def setUp(self):
        server.OSRM_MATRIX_CACHE = None
        server.OSRM_ROUTE_CACHE.clear()

    def matrix_response(self):
        size = len(server.OSM_LOCATIONS)
        return {
            "code": "Ok",
            "distances": [
                [abs(origin - destination) * 1000 for destination in range(size)]
                for origin in range(size)
            ],
        }

    def route_response(self):
        route_length = len(server.OSM_LOCATIONS) + 1
        return {
            "code": "Ok",
            "routes": [{
                "geometry": {
                    "coordinates": [[77.02, 28.45], [77.03, 28.46], [77.04, 28.47]],
                },
                "legs": [{"distance": 1000} for _ in range(route_length - 1)],
            }],
            "waypoints": [
                {"location": [77.02 + index / 1000, 28.45 + index / 1000]}
                for index in range(route_length)
            ],
        }

    def test_osm_plan_uses_matrix_and_returns_real_route_geometry(self):
        with patch(
            "server._fetch_osrm_json",
            side_effect=[self.matrix_response(), self.route_response()],
        ) as fetch:
            plan = server.run_plan(server.OSM_DATASET_ID, 55)

        self.assertEqual(fetch.call_count, 2)
        self.assertEqual(plan["selectedCount"], len(server.OSM_PARCELS))
        self.assertEqual(plan["roadSource"], "OpenStreetMap via OSRM")
        self.assertEqual(len(plan["legs"]), len(plan["route"]) - 1)
        self.assertEqual(plan["totalDistance"], 7.0)
        self.assertEqual(plan["mapGeometry"][0], [77.02, 28.45])
        self.assertIn("0", plan["nodeCoordinates"])

    def test_zero_capacity_does_not_call_osrm(self):
        with patch("server._fetch_osrm_json") as fetch:
            plan = server.run_plan(server.OSM_DATASET_ID, 0)

        fetch.assert_not_called()
        self.assertEqual(plan["route"], [0, 0])
        self.assertEqual(plan["totalDistance"], 0)
        self.assertEqual(plan["mapGeometry"], [])

    def test_osrm_failure_is_reported_instead_of_falling_back(self):
        with patch("server._fetch_osrm_json", side_effect=server.RoutingError("OSRM unavailable")):
            with self.assertRaisesRegex(server.RoutingError, "OSRM unavailable"):
                server.run_plan(server.OSM_DATASET_ID, 55)


if __name__ == "__main__":
    unittest.main()
