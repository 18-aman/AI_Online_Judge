"""Heuristic code-similarity leads for contest administrators.

A high score means two submissions share long runs of normalized tokens. It is a reason
for a human to look, never evidence of copying on its own: short tasks, standard
algorithms and shared templates produce similar code legitimately. Nothing here changes
verdicts, scores or ratings.

Method (ALGORITHM): tokenize with a per-language comment/string lexer, map identifiers to
ID, numbers to NUM and strings to STR (common keywords are kept), hash every K-token
window, keep one fingerprint per W consecutive hashes (winnowing), drop fingerprints that
also occur in the language's starter template, and report the Jaccard similarity of the
two fingerprint sets. Programs with fewer than MIN_TOKENS tokens are not compared.
Scope: the latest submission of each player for the same contest, problem revision and
language. There is no cross-language comparison.
"""
import re
import zlib
from itertools import combinations

from app.languages import LANGUAGES

ALGORITHM = "winnow-jaccard-v1"
CONFIG = {"k": 5, "window": 4, "min_tokens": 40, "threshold": 0.6, "max_players": 300}

_STRINGS = r'"(?:\\.|[^"\\\n])*"|`(?:\\.|[^`\\])*`'
_SINGLE = r"'(?:\\.|[^'\\\n])*'"
_COMMON = r"(?P<num>\d[\w.]*)|(?P<id>[A-Za-z_]\w*)|(?P<op>\S)"
# Comments are dropped only for syntaxes this lexer handles: // and /* */ for C-like
# languages, # for Python and Ruby, all three for PHP. Rust lifetimes ('a) are not strings.
LEXERS = {
    "slash": re.compile(rf"\s+|//[^\n]*|/\*.*?\*/|(?P<str>{_STRINGS}|{_SINGLE})|{_COMMON}", re.S),
    "rust": re.compile(rf"\s+|//[^\n]*|/\*.*?\*/|(?P<str>{_STRINGS})|{_COMMON}", re.S),
    "hash": re.compile(rf"\s+|#[^\n]*|(?P<str>{_STRINGS}|{_SINGLE})|{_COMMON}", re.S),
    "php": re.compile(rf"\s+|//[^\n]*|#[^\n]*|/\*.*?\*/|(?P<str>{_STRINGS}|{_SINGLE})|{_COMMON}", re.S),
}
STYLE = {"python": "hash", "ruby": "hash", "php": "php", "rust": "rust"}

KEYWORDS = set("""
if else elif for while do return def class struct fn func fun function let mut var val const static
public private protected new import include using namespace package in range break continue try catch
except finally throw raise int long double float bool boolean char string void auto true false null
nil None True False self this lambda match when switch case default yield async await and or not
vector map set list dict len size push_back append sort sorted min max abs
""".split())


def tokens(code, language):
    lexer = LEXERS[STYLE.get(language, "slash")]
    out = []
    for m in lexer.finditer(code):
        kind = m.lastgroup
        if kind == "str":
            out.append("STR")
        elif kind == "num":
            out.append("NUM")
        elif kind == "id":
            out.append(m.group() if m.group() in KEYWORDS else "ID")
        elif kind == "op":
            out.append(m.group())
    return out


def fingerprints(code, language, k=CONFIG["k"], window=CONFIG["window"]):
    seq = tokens(code, language)
    if len(seq) < k:
        return set(), len(seq)
    # crc32 is stable across processes, unlike hash(), so reports are reproducible.
    hashes = [zlib.crc32(" ".join(seq[i:i + k]).encode()) for i in range(len(seq) - k + 1)]
    if len(hashes) <= window:
        return {min(hashes)}, len(seq)
    return {min(hashes[i:i + window]) for i in range(len(hashes) - window + 1)}, len(seq)


def boilerplate(language):
    starter = LANGUAGES.get(language, {}).get("starter", "")
    filled = starter.replace("$params", "a, b").replace("$name", "solve").replace(
        "$return", "int").replace("$typeName", "a").replace("$type", "int")
    return fingerprints(filled, language)[0]


def score(a, b, language):
    """Jaccard similarity of two programs, or None when either is too short to judge."""
    shared = boilerplate(language)
    fa, na = fingerprints(a, language)
    fb, nb = fingerprints(b, language)
    if min(na, nb) < CONFIG["min_tokens"]:
        return None, 0
    fa, fb = fa - shared, fb - shared
    if not fa or not fb:
        return None, 0
    common = len(fa & fb)
    return common / len(fa | fb), common


def candidates(group, language):
    """Pairs at or above the threshold from {submission_id: code}, highest score first."""
    if len(group) > CONFIG["max_players"]:
        raise ValueError(f"More than {CONFIG['max_players']} players in one group.")
    found = []
    for (sa, ca), (sb, cb) in combinations(sorted(group.items(), key=lambda kv: str(kv[0])), 2):
        value, common = score(ca, cb, language)
        if value is not None and value >= CONFIG["threshold"]:
            found.append((sa, sb, round(value, 3), common))
    return sorted(found, key=lambda f: -f[2])
