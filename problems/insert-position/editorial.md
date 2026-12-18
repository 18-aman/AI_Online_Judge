Binary search for the first index whose value is at least `target` (the lower bound). Keep
`lo = 0, hi = n`; while `lo < hi`, look at `mid`: if `nums[mid] < target` the answer is to the
right (`lo = mid + 1`), otherwise it is `mid` or to the left (`hi = mid`). When the loop ends,
`lo` is both the position of `target`, if present, and its insertion point.

**Complexity:** O(log n) time, O(1) space.
