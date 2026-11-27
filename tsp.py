def nearest_neighbor(stops, depot, D):
    route, remaining, cur, total = [depot], set(stops), depot, 0
    while remaining:
        nxt = min(remaining, key=lambda x: D[cur][x])
        total += D[cur][nxt]
        route.append(nxt)
        remaining.remove(nxt)
        cur = nxt
    total += D[cur][depot]
    route.append(depot)
    return route, total