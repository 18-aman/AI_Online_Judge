from bisect import bisect_left
from collections import deque

MOD = 1_000_000_007


def stair_ways(n):
    a, b = 1, 1
    for _ in range(n):
        a, b = b, (a + b) % MOD
    return a


class Solution:
    def stairWays(self, n):
        return stair_ways(n)
