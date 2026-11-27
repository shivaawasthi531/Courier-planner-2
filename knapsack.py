def knapsack(parcels, capacity):
    n = len(parcels)
    dp = [[0] * (capacity + 1) for _ in range(n + 1)]
    for i in range(1, n + 1):
        p = parcels[i - 1]
        for w in range(capacity + 1):
            dp[i][w] = dp[i - 1][w]
            if p.weight <= w:
                dp[i][w] = max(dp[i][w], dp[i - 1][w - p.weight] + p.priority)
    # backtrack to find chosen parcels
    w, chosen = capacity, []
    for i in range(n, 0, -1):
        if dp[i][w] != dp[i - 1][w]:
            chosen.append(parcels[i - 1])
            w -= parcels[i - 1].weight
    chosen.reverse()
    return dp[n][capacity], chosen, dp

def print_table(dp):
    for i, row in enumerate(dp):
        print(f"i={i:>2} |", " ".join(f"{x:>3}" for x in row))