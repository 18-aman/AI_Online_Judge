The last move onto step `n` is either one step (from `n − 1`) or two (from `n − 2`), so
`ways(n) = ways(n − 1) + ways(n − 2)` with `ways(0) = ways(1) = 1`: the Fibonacci numbers.
Keep only the last two values and reduce modulo 1 000 000 007 at every step, because the true
values grow far beyond 32 bits.

Plain recursion without memoisation repeats work exponentially and times out.

**Complexity:** O(n) time, O(1) space.
