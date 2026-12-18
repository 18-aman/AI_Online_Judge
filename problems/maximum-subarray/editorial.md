Kadane's algorithm. Let `best_here` be the largest sum of a subarray that ends at the current
element. It is either the element alone or the element added to `best_here` for the previous
position, whichever is larger. The answer is the largest `best_here` seen.

Start from the first element rather than 0, so an array of only negative numbers returns its
largest element instead of 0.

**Complexity:** O(n) time, O(1) space.
