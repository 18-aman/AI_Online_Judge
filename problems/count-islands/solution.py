from bisect import bisect_left
from collections import deque

MOD = 1_000_000_007


def count_islands(grid):
    rows, cols = len(grid), len(grid[0]) if grid else 0
    seen, count = set(), 0
    for r in range(rows):
        for c in range(cols):
            if grid[r][c] == "1" and (r, c) not in seen:
                count += 1
                todo = [(r, c)]
                seen.add((r, c))
                while todo:
                    y, x = todo.pop()
                    for ny, nx in ((y + 1, x), (y - 1, x), (y, x + 1), (y, x - 1)):
                        if 0 <= ny < rows and 0 <= nx < cols and grid[ny][nx] == "1" and (ny, nx) not in seen:
                            seen.add((ny, nx))
                            todo.append((ny, nx))
    return count


class Solution:
    def countIslands(self, grid):
        return count_islands(grid)
