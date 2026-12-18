from bisect import bisect_left
from collections import deque

MOD = 1_000_000_007


def anagram_groups(words):
    return len({"".join(sorted(w)) for w in words})


class Solution:
    def anagramGroups(self, words):
        return anagram_groups(words)
