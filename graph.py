import heapq

def build_graph(n, edges):
    g = {i: [] for i in range(n)}
    for u, v, w in edges:
        g[u].append((v, w))
        g[v].append((u, w))
    return g

def dijkstra(g, src):
    dist = {n: float("inf") for n in g}
    prev = {n: None for n in g}
    dist[src] = 0
    pq = [(0, src)]
    while pq:
        d, u = heapq.heappop(pq)
        if d > dist[u]:
            continue
        for v, w in g[u]:
            nd = d + w
            if nd < dist[v]:
                dist[v], prev[v] = nd, u
                heapq.heappush(pq, (nd, v))
    return dist, prev

def distance_matrix(g, nodes):
    D, P = {}, {}
    for n in nodes:
        D[n], P[n] = dijkstra(g, n)
    return D, P

def get_path(prev, target):
    path = []
    while target is not None:
        path.append(target)
        target = prev[target]
    return path[::-1]