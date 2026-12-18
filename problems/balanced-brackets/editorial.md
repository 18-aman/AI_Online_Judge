Scan left to right with a stack. Push each opening bracket. For a closing bracket, the stack
must be non-empty and its top must be the matching opener; pop it. At the end the stack must be
empty, or some opener was never closed.

A counter is not enough: `([)]` has balanced counts but closes in the wrong order.

**Complexity:** O(n) time, O(n) space.
