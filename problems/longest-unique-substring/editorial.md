Sliding window. Move the right end one character at a time and remember the last index of
every character. If the new character was last seen inside the current window, move the left
end just past that earlier occurrence. The window then never contains a repeat, and its
largest width is the answer.

The left end only moves forward, so each character enters and leaves the window once.

**Complexity:** O(n) time, O(alphabet) space.
