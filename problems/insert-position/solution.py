from bisect import bisect_left
from collections import deque

MOD = 1_000_000_007


def insert_position(nums, target):
    return bisect_left(nums, target)


class Solution:
    def insertPosition(self, nums, target):
        return insert_position(nums, target)
