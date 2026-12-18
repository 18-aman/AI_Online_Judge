from bisect import bisect_left
from collections import deque

MOD = 1_000_000_007


def max_subarray(nums):
    best = cur = nums[0]
    for x in nums[1:]:
        cur = max(x, cur + x)
        best = max(best, cur)
    return best


class Solution:
    def maxSubarray(self, nums):
        return max_subarray(nums)
