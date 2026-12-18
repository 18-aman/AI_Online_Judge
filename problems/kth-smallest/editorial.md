Sorting and taking index `k − 1` is simple and fast enough here: O(n log n).

To do better, Quickselect partitions around a pivot like Quicksort but recurses only into the
side that contains position `k − 1`, which is O(n) on average. A max-heap of size `k` gives
O(n log k) and suits streams where the data does not fit in memory.

Duplicates count separately, so `[2, 2, 2]` with `k = 3` is 2.
