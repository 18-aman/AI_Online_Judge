from bisect import bisect_left
from collections import deque

MOD = 1_000_000_007


def is_balanced(s):
    pairs, stack = {")": "(", "]": "[", "}": "{"}, []
    for ch in s:
        if ch in "([{":
            stack.append(ch)
        elif ch in pairs:
            if not stack or stack.pop() != pairs[ch]:
                return False
    return not stack


class Solution:
    def isBalanced(self, s):
        return is_balanced(s)
