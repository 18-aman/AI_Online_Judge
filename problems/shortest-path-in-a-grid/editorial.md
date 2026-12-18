Every move costs the same, so breadth-first search finds shortest paths. Start from the
top-left cell with distance 1 (the path counts both ends), expand to open neighbours that have
not been visited, and stop when the bottom-right cell is taken from the queue. If the queue
empties first, or either corner is a wall, there is no path: return −1.

Mark a cell as visited when it is added to the queue, not when it is removed; otherwise one
cell can be queued many times.

**Complexity:** O(rows × columns) time and space.
