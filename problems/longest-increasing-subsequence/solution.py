from bisect import bisect_left
from collections import deque

MOD = 1_000_000_007


def lis_length(nums):
    tails = []
    for x in nums:
        i = bisect_left(tails, x)
        if i == len(tails):
            tails.append(x)
        else:
            tails[i] = x
    return len(tails)


class Solution:
    def lisLength(self, nums):
        return lis_length(nums)
