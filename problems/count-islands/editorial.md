Visit every cell. When you find land that has not been visited, that is a new island: count it,
then flood-fill from it (depth-first with an explicit stack, or breadth-first with a queue) to
mark every land cell connected to it horizontally or vertically.

Use an explicit stack rather than recursion: a 200 × 200 island is 40 000 cells deep and would
overflow the default recursion limit in several languages.

**Complexity:** O(rows × columns) time and space.
