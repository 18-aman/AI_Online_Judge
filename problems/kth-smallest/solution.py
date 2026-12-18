from bisect import bisect_left
from collections import deque

MOD = 1_000_000_007


def kth_smallest(nums, k):
    return sorted(nums)[k - 1]


class Solution:
    def kthSmallest(self, nums, k):
        return kth_smallest(nums, k)
