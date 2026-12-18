from bisect import bisect_left
from collections import deque

MOD = 1_000_000_007


def longest_unique(s):
    seen, start, best = {}, 0, 0
    for i, ch in enumerate(s):
        if seen.get(ch, -1) >= start:
            start = seen[ch] + 1
        seen[ch] = i
        best = max(best, i - start + 1)
    return best


class Solution:
    def longestUnique(self, s):
        return longest_unique(s)
