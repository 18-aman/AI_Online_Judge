"""Fixtures for the similarity heuristic: expected matches and expected non-matches."""
import unittest

from app.services.similarity import CONFIG, candidates, score, tokens

TWO_SUM = """
class Solution:
    def solve(self, nums, target):
        seen = {}
        for index, value in enumerate(nums):
            need = target - value
            if need in seen:
                return [seen[need], index]
            seen[value] = index
        return [-1, -1]
"""

# Same program: renamed variables, comments added, spacing and blank lines changed.
TWO_SUM_DISGUISED = """
class Solution:
    # look up complements
    def solve(self, arr, goal):

        lookup = {}   # value -> position
        for i, x in enumerate(arr):
            want = goal - x
            if want in lookup:
                return [lookup[want], i]
            lookup[x] = i
        return [-1, -1]
"""

# Same task, a different approach with similar Python syntax.
TWO_SUM_BRUTE = """
class Solution:
    def solve(self, nums, target):
        n = len(nums)
        for i in range(n):
            for j in range(i + 1, n):
                if nums[i] + nums[j] == target:
                    return [i, j]
        order = sorted(range(n), key=lambda k: nums[k])
        return [-1, -1] if not order else [-1, -1]
"""

SHORT = "class Solution:\n    def solve(self, a):\n        return a // 2\n"

STARTER_ONLY = "class Solution:\n    def solve(self, a, b) -> int:\n        pass\n"

CPP = """
class Solution {
public:
    int solve(vector<int>& nums, int target) {
        unordered_map<int, int> seen;
        for (int i = 0; i < (int)nums.size(); ++i) {
            int need = target - nums[i];
            if (seen.count(need)) return seen[need] * 1000 + i;
            seen[nums[i]] = i;
        }
        return -1;
    }
};
"""

CPP_REFORMATTED = """
// two-sum, single pass
class Solution { public:
  int solve(vector<int>& a, int t) {
    unordered_map<int,int> m;  /* complement index */
    for (int k = 0; k < (int)a.size(); ++k) { int w = t - a[k];
      if (m.count(w)) return m[w] * 1000 + k;
      m[a[k]] = k; }
    return -1; } };
"""


class SimilarityFixtures(unittest.TestCase):
    def test_formatting_renaming_and_comments_still_match(self):
        value, _ = score(TWO_SUM, TWO_SUM_DISGUISED, "python")
        self.assertGreaterEqual(value, CONFIG["threshold"])
        value, _ = score(CPP, CPP_REFORMATTED, "cpp")
        self.assertGreaterEqual(value, CONFIG["threshold"])

    def test_different_approach_with_similar_syntax_does_not_match(self):
        value, _ = score(TWO_SUM, TWO_SUM_BRUTE, "python")
        self.assertLess(value, CONFIG["threshold"])

    def test_short_programs_and_bare_templates_are_not_compared(self):
        self.assertEqual(score(SHORT, SHORT, "python"), (None, 0))
        self.assertEqual(score(STARTER_ONLY, STARTER_ONLY, "python"), (None, 0))

    def test_lexer_respects_language_syntax(self):
        self.assertIn("/", tokens("x = a // 2", "python"))  # floor division, not a comment
        self.assertNotIn("ID", tokens("// comment only\n/* block */", "cpp"))
        self.assertEqual(tokens('s = "a # not a comment"', "python"), ["ID", "=", "STR"])

    def test_candidates_rank_pairs_and_skip_unrelated(self):
        found = candidates({"a": TWO_SUM, "b": TWO_SUM_DISGUISED, "c": TWO_SUM_BRUTE}, "python")
        self.assertEqual([(x, y) for x, y, *_ in found], [("a", "b")])
        with self.assertRaises(ValueError):
            candidates({str(i): SHORT for i in range(CONFIG["max_players"] + 1)}, "python")


if __name__ == "__main__":
    unittest.main()
