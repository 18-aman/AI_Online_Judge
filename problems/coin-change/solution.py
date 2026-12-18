from bisect import bisect_left
from collections import deque

MOD = 1_000_000_007


def min_coins(coins, amount):
    inf = amount + 1
    best = [0] + [inf] * amount
    for a in range(1, amount + 1):
        for c in coins:
            if c <= a and best[a - c] + 1 < best[a]:
                best[a] = best[a - c] + 1
    return best[amount] if best[amount] <= amount else -1


class Solution:
    def minCoins(self, coins, amount):
        return min_coins(coins, amount)
