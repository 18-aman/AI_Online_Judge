`grid` is a list of equal-length rows where `.` is open and `#` is a wall. Moving one cell
up, down, left or right, return the number of cells on the shortest path from the top-left
to the bottom-right corner, counting both ends, or −1 if there is none.

**Constraints:** 1 ≤ rows, columns ≤ 300.

**Examples**

- `grid = ["..", ".."]` → `3`
- `grid = [".#", "#."]` → `-1`
