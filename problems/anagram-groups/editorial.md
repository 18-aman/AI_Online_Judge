Two words are anagrams exactly when their sorted letters are equal, so sorted letters make a
key. Put every key in a set; the answer is the size of the set.

With lowercase letters only, a 26-entry count of each letter is an alternative key that avoids
sorting.

**Complexity:** O(n × L log L) time for n words of length up to L.
