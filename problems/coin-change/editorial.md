Dynamic programming over amounts. `best[0] = 0`, and for each amount `a` from 1 up,
`best[a] = 1 + min(best[a − c])` over the coins `c ≤ a`. Amounts that cannot be made keep an
"infinity" value; if `best[amount]` is still infinite, return −1.

A greedy choice of the largest coin fails: with coins `[1, 3, 4]`, 6 is `3 + 3` (two coins),
not `4 + 1 + 1`.

**Complexity:** O(amount × coins) time, O(amount) space.
