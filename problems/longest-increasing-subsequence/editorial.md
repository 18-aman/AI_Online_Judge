Keep `tails`, where `tails[i]` is the smallest possible last value of an increasing subsequence
of length `i + 1` seen so far. It is always sorted. For each value, binary-search the first
tail that is at least the value: replace it, or append the value when every tail is smaller.
The length of `tails` is the answer.

`tails` is not itself a valid subsequence; only its length is meaningful. Because the search
uses "at least", equal values never extend a sequence, which keeps it strictly increasing.

The textbook O(n²) dynamic programme is correct but too slow for 20 000 values.

**Complexity:** O(n log n) time, O(n) space.
