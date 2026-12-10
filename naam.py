"""naam: match Pakistani names across spellings, scripts, initials and titles.

    >>> from naam import compare
    >>> compare("Mohd. Hussain s/o Abdur Rehman", "Muhammad Husain S/O Abdul Rahman").decision
    'same'
    >>> compare("Syed Ali Raza", "سید علی رضا").decision
    'same'
    >>> compare("Hamid Khan", "Ahmed Khan").decision
    'different'

Pakistani names reach a database in many spellings (Muhammad / Mohammad /
Mohd / M.), in Roman or Urdu script, with titles (Syed, Ch., Dr., Engr.),
with or without a father's name (s/o, d/o, w/o), and with tokens dropped or
reordered. Edit distance on the raw strings fails both ways: it misses
"Mohd Hussain" = "Muhammad Husain" and it merges "Hamid" with "Ahmed".

`naam` (Urdu: name) reduces each token to a consonant skeleton that is the
same for Roman and Urdu spellings, resolves common names whose skeletons
collide (Hamid / Ahmed, Muhammad / Mahmood) through a dictionary, aligns
tokens regardless of order, and weighs common tokens (Muhammad, Syed, Khan)
less than distinctive ones. Standard library only.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import unicodedata
from dataclasses import dataclass, field
from difflib import SequenceMatcher
from typing import Dict, List, Optional, Sequence, Tuple

__version__ = "0.1.0"

# ---------------------------------------------------------------------------
# Lexicon
# ---------------------------------------------------------------------------

# Dropped entirely: courtesy titles, ranks, professions.
TITLES = {
    "mr", "mrs", "ms", "miss", "dr", "engr", "eng", "prof", "professor", "sir", "madam", "late", "marhoom", "marhooma",
    "retd", "r", "capt", "maj", "col", "gen", "brig", "lt", "adv", "advocate", "barrister", "hon", "janab", "mohtarma",
    "mst", "mosammat", "musammat", "master", "doctor",
    "جناب", "محترمہ", "ڈاکٹر", "مرحوم", "مرحومہ", "مسمات",
}

# Canonical forms for common names. Two jobs: they merge spellings whose skeletons differ
# (Mohd / Muhammad) and they separate names whose skeletons collide (Hamid / Ahmed = "hmd").
# Each entry: canonical -> (regex over a lowercase Roman token, Urdu spellings).
NAMES: Dict[str, Tuple[str, Tuple[str, ...]]] = {
    "muhammad": (r"m[ouo]?h?[ae]?m+[ae]?d|mu?ha?m+[ae]d|mohd|muhd|mhd|md|mohamed|mohammed|muhammed|mohamad|mohammad|muhamad|mohd\.?", ("محمد",)),
    "mahmood": (r"ma?h?m+o+d|mahmud|mehmood|mehmud|mahmoud", ("محمود",)),
    "ahmed": (r"ahm[ae]d|ahmad|ehmed|ahmet", ("احمد",)),
    "hamid": (r"ha+m[ie]e?d", ("حامد",)),
    "hammad": (r"hamm?aa?d", ("حماد",)),
    "hamida": (r"hamee?da|haamida", ("حامدہ",)),
    "hussain": (r"hu?s+[ae]+[iy]n|hossain|hosain|husayn|husein", ("حسین",)),
    "hassan": (r"h[ae]s+[ae]n|hasan|hassaan|hasaan", ("حسن", "حسان")),
    "husna": (r"husna|husnaa", ("حسنی", "حسنہ")),
    "ali": (r"al[iy]|aly|alee", ("علی",)),
    "umar": (r"[ou]m[ae]r", ("عمر",)),
    "amir": (r"aa?m[ie]e?r|ameer", ("عامر", "امیر")),
    "usman": (r"[ou]s+m[ae]a?n|uthman|othman|osman", ("عثمان",)),
    "abdullah": (r"abd[ue]?l+ah?|abdulla", ("عبداللہ",)),
    "fatima": (r"fat[ie]ma[h]?|fatma|fatimah", ("فاطمہ",)),
    "ayesha": (r"a[iy]e?sha[h]?|ayisha|aaisha", ("عائشہ", "عایشہ")),
    "maryam": (r"mar[iy]am|meryem|mariyam", ("مریم",)),
    "zainab": (r"z[ae][iy]na?b|zenab", ("زینب",)),
    "khadija": (r"kh?adee?jah?|khadeeja|khadijah", ("خدیجہ",)),
    "yousuf": (r"y[ou]u?s[aou]u?f|yusuf|yousef|yousaf|yusof", ("یوسف",)),
    "ibrahim": (r"[ie]br[ae]h[ie]e?m", ("ابراہیم", "ابراھیم")),
    "ismail": (r"[ie]sma[ie]e?l|ismael", ("اسماعیل",)),
    "syed": (r"s[ae]?[iy]y?[ie]?d|sayyed|sayyid|saiyid|syyed|sayed|seyed|said", ("سید",)),
    "saeed": (r"sa[ie]e?d|sayeed|saeid", ("سعید",)),
    "sheikh": (r"sh?[ae][iy]kh?|shaikh|shaykh|shk", ("شیخ",)),
    "chaudhry": (r"ch|chaud?h?a?ry|chaudh?ar[iy]|choudh?a?ry|chowdh?ury|chaudhari|chodhry|chohdry", ("چوہدری", "چودھری")),
    "khan": (r"khan|kahn|khaan", ("خان",)),
    "malik": (r"mall?[ie]k", ("ملک",)),
    "mirza": (r"m[ie]rza|mirzaa", ("مرزا",)),
    "qureshi": (r"[qk]ure?sh[iy]|qurashi|kureishi|quraishi", ("قریشی",)),
    "siddiqui": (r"sidd?[ie]q[ui]?[iy]|siddiki|sadiqi|siddeeqi", ("صدیقی",)),
    "rehman": (r"r[ae]h?m[ae]a?n|rahmaan|rehmaan", ("رحمان", "رحمن")),
    "raheem": (r"r[ae]h[ie]e?m|rahim", ("رحیم",)),
    "iqbal": (r"[ie]q?k?bal|ikbal|eqbal", ("اقبال",)),
    "javed": (r"jav[ae]i?e?d|javaid|jawed|javeid", ("جاوید",)),
    "farooq": (r"far[ou]o?q|faruq|farouk|farook", ("فاروق",)),
    "tariq": (r"t[ae]ri?[qk]|tarique", ("طارق",)),
    "zubair": (r"zub[ae][iy]r|zubayr|zuber", ("زبیر",)),
    "haider": (r"h[ae][iy]d[ae]r|hyder|hayder", ("حیدر",)),
    "noor": (r"n[ou]o?r|nur", ("نور",)),
    "ghafoor": (r"gh?af+o+r|ghafur", ("غفور",)),
    "ghaffar": (r"gh?af+a+r", ("غفار",)),
    "bakhsh": (r"ba?u?kh?sh|bux|bakhash|buksh|bukhsh", ("بخش",)),
    "bibi": (r"bibi|bb", ("بی بی",)),
    "begum": (r"beg[ua]m", ("بیگم",)),
}

# Tokens that many unrelated people share: matching them is weak evidence, dropping them is cheap.
COMMON = {"muhammad", "syed", "khan", "malik", "sheikh", "chaudhry", "mirza", "bibi", "begum", "mian", "rana",
          "khawaja", "sardar", "hafiz", "haji", "qazi", "pir", "shah", "ahmed", "ali", "noor"}
COMMON_WEIGHT = 0.35
# Often present in one record and absent from another for the same person.
DROPPABLE = {"muhammad", "syed", "sheikh", "mian", "hafiz", "haji", "bibi", "begum", "chaudhry", "malik", "rana",
             "sardar", "khawaja", "mirza", "qazi", "pir"}

_RELATION = re.compile(
    r"\s+(?:s\s*/\s*o|d\s*/\s*o|w\s*/\s*o|son\s+of|daughter\s+of|wife\s+of|bin|binte?|bint|ibn|walad|ولد|بنت|زوجہ|بن)\s+",
    re.I,
)
_ABD = re.compile(r"\b(?!abdull?ah?\b)(?:abd|abdu|abdul|abdal|abdel|abdur|abdus|abduz|abdun|abdus|abdut|abdush)\s*[- ]?\s*(?:al|el|ul|ur|us)?\s*[- ]?\s*([a-z]{3,})", re.I)
_ABD_UR = re.compile(r"عبد(?!ا?ل?لہ(?:\s|$))\s*ا?ل?\s*(?=\S{2,})")
_NAME_RX = {k: re.compile(r"^(?:" + v[0] + r")\.?$") for k, v in NAMES.items()}
_URDU_NAME = {u: k for k, (_, forms) in NAMES.items() for u in forms}

# ---------------------------------------------------------------------------
# Skeletons
# ---------------------------------------------------------------------------

_UR_MAP = {
    "ب": "b", "پ": "p", "ت": "t", "ٹ": "t", "ط": "t", "ث": "s", "س": "s", "ص": "s", "ج": "j", "چ": "c",
    "ح": "h", "ہ": "h", "ۂ": "h", "ه": "h", "خ": "x", "د": "d", "ڈ": "d", "ذ": "z", "ز": "z", "ض": "z", "ظ": "z",
    "ژ": "z", "ر": "r", "ڑ": "r", "ش": "S", "غ": "G", "ف": "f", "ق": "k", "ک": "k", "ك": "k", "گ": "g", "ل": "l",
    "م": "m", "ن": "n", "ں": "n",
}
_UR_VOWELISH = set("اآأوؤیيئےۓءعھ")

_ROMAN_DIGRAPHS = [("x", "ks"), ("kh", "x"), ("gh", "G"), ("sh", "S"), ("ch", "c"), ("th", "t"), ("dh", "d"), ("bh", "b"),
                   ("ph", "p"), ("jh", "j"), ("zh", "z"), ("ck", "k"), ("q", "k"), ("c", "k"), ("v", "w")]


def _is_urdu(s: str) -> bool:
    return any("\u0600" <= ch <= "\u06ff" for ch in s)


def skeleton(token: str) -> str:
    """Consonant skeleton shared by Roman and Urdu spellings: 'Rizwan', 'رضوان' -> 'rzn'."""
    t = unicodedata.normalize("NFC", token).strip(".-'")
    out: List[str] = []
    if _is_urdu(t):
        t = re.sub(r"[\u064b-\u065f\u0670]", "", t)          # harakat
        for i, ch in enumerate(t):
            if ch in _UR_VOWELISH:
                if i == 0 and ch in "وؤ":
                    out.append("w")
                elif i == 0 and ch in "یي":
                    out.append("y")
                continue
            if ch in "ہۂه" and i == len(t) - 1 and i > 0 and t[i - 1] not in "اآو":
                continue                                        # final -ah vowel: فاطمہ
            out.append(_UR_MAP.get(ch, ""))
    else:
        t = t.lower()
        for a, b in _ROMAN_DIGRAPHS:
            t = t.replace(a, b)
        for i, ch in enumerate(t):
            if ch in "aeiou":
                continue
            if ch in "wy":
                if i == 0:
                    out.append(ch)
                continue
            if ch.isalpha():
                out.append(ch)
    s = "".join(out)
    return re.sub(r"(.)\1+", r"\1", s)


# ---------------------------------------------------------------------------
# Tokens and parsing
# ---------------------------------------------------------------------------

@dataclass
class Token:
    text: str
    key: str            # canonical name ('muhammad') or '~' + skeleton
    weight: float
    initial: bool = False

    @property
    def canonical(self) -> bool:
        return not self.key.startswith("~")


@dataclass
class Name:
    raw: str
    tokens: List[Token]
    father: Optional["Name"] = None

    @property
    def key(self) -> str:
        """Order-free blocking key: the distinctive tokens, sorted."""
        rare = sorted(t.key for t in self.tokens if t.weight == 1.0 and not t.initial)
        return " ".join(rare or sorted(t.key for t in self.tokens))


def _token(text: str) -> Optional[Token]:
    low = text.lower().strip(".-'")
    if not low or low in TITLES:
        return None
    if len(low) == 1 and low.isalpha() and low.isascii():
        return Token(text, "~" + skeleton(low) or low, 0.5, initial=True)
    if low.startswith(("abd ", "عبد ")):
        rest = low.split(" ", 1)[1]
        key = "abd " + _canon(rest)
        return Token(text, key, 1.0)
    key = _canon(low)
    weight = COMMON_WEIGHT if key in COMMON or key.lstrip("~") in COMMON else 1.0
    return Token(text, key, weight)


def _canon(low: str) -> str:
    if low in _URDU_NAME:
        return _URDU_NAME[low]
    if low in COMMON:
        return low
    for k, rx in _NAME_RX.items():
        if rx.match(low):
            return k
    return "~" + skeleton(low)


_COMMON_ROMAN = {"mian": "mian", "miyan": "mian", "rana": "rana", "khawaja": "khawaja", "khwaja": "khawaja",
                 "khuwaja": "khawaja", "sardar": "sardar", "hafiz": "hafiz", "haji": "haji", "hajji": "haji",
                 "qazi": "qazi", "kazi": "qazi", "pir": "pir", "peer": "pir", "shah": "shah", "shaah": "shah",
                 "میاں": "mian", "رانا": "rana", "خواجہ": "khawaja", "سردار": "sardar", "حافظ": "hafiz",
                 "حاجی": "haji", "قاضی": "qazi", "پیر": "pir", "شاہ": "shah"}


def parse(raw: str) -> Name:
    """Split a name into weighted tokens; a father's name after s/o, d/o, w/o, bin… is kept separately."""
    text = unicodedata.normalize("NFC", raw).replace("_", " ").strip()
    parts = _RELATION.split(" " + text + " ", maxsplit=1)
    own, father = parts[0], (parts[1] if len(parts) > 1 else None)
    own = _ABD.sub(lambda m: "abd\u2063" + m.group(1), own)
    own = _ABD_UR.sub("عبد\u2063", own)
    own = re.sub(r"[.,;:()\[\]]", " ", own)
    own = re.sub(r"(?<=[a-z])-(?=[a-z])", " ", own, flags=re.I)
    tokens: List[Token] = []
    for w in own.split():
        w = w.replace("\u2063", " ")
        low = w.lower()
        if low in _COMMON_ROMAN:
            tokens.append(Token(w, _COMMON_ROMAN[low], COMMON_WEIGHT))
            continue
        tok = _token(w)
        if tok:
            tokens.append(tok)
    return Name(raw, tokens, parse(father) if father and father.strip() else None)


# ---------------------------------------------------------------------------
# Comparison
# ---------------------------------------------------------------------------

@dataclass
class Match:
    a: str
    b: str
    score: float
    decision: str                       # "same" | "likely" | "different"
    pairs: List[Tuple[str, str, float]] = field(default_factory=list)
    unmatched_a: List[str] = field(default_factory=list)
    unmatched_b: List[str] = field(default_factory=list)
    reason: str = ""


SAME, LIKELY = 0.88, 0.70


def _sim(x: Token, y: Token) -> float:
    if x.text and x.text.lower() == y.text.lower():
        return 1.0
    if x.initial or y.initial:
        if x.initial and y.initial:
            return 1.0 if x.key == y.key else 0.0
        init, full = (x, y) if x.initial else (y, x)
        first = full.key.lstrip("~")
        if full.canonical:
            first = skeleton(full.key)
        return 0.8 if first[:1] == init.key.lstrip("~")[:1] else 0.0
    if x.canonical or y.canonical:
        if x.canonical and y.canonical:
            return 1.0 if x.key == y.key else 0.0
        canon = x if x.canonical else y
        other = y if x.canonical else x
        if canon.key.startswith("abd ") or other.key.startswith("abd "):
            return 0.0
        sk = skeleton(canon.key)
        if sk in _AMBIGUOUS:
            return 0.0      # 'hmd' could be Ahmed or Hamid: an unknown spelling can't decide which
        return 0.9 if sk == other.key[1:] and len(sk) >= 3 else 0.0
    a, b = x.key, y.key
    if a.startswith("abd ") or b.startswith("abd "):
        if a.startswith("abd ") and b.startswith("abd "):
            return _sim(Token("", a[4:], 1), Token("", b[4:], 1))
        return 0.0
    a, b = a[1:], b[1:]
    if a == b:
        return 1.0 if len(a) >= 3 else 0.85
    if min(len(a), len(b)) < 3:
        return 0.0
    r = SequenceMatcher(None, a, b).ratio()
    return r if r >= 0.8 else 0.0


_SKELETON_OWNERS: Dict[str, set] = {}
for _k in NAMES:
    _SKELETON_OWNERS.setdefault(skeleton(_k), set()).add(_k)
_AMBIGUOUS = {s for s, owners in _SKELETON_OWNERS.items() if len(owners) > 1}


def _align(ta: List[Token], tb: List[Token]):
    cand = sorted(((_sim(x, y), i, j) for i, x in enumerate(ta) for j, y in enumerate(tb)), reverse=True)
    used_a, used_b, pairs = set(), set(), []
    for s, i, j in cand:
        if s <= 0 or i in used_a or j in used_b:
            continue
        used_a.add(i)
        used_b.add(j)
        pairs.append((i, j, s))
    return pairs, used_a, used_b


def _score_tokens(ta: List[Token], tb: List[Token]):
    pairs, ua, ub = _align(ta, tb)
    if not ta or not tb:
        return 0.0, pairs, ua, ub, "empty name"
    wa = sum(t.weight for t in ta)
    wb = sum(t.weight for t in tb)
    ma = sum(ta[i].weight * s for i, j, s in pairs)
    mb = sum(tb[j].weight * s for i, j, s in pairs)
    cov_a, cov_b = ma / wa, mb / wb
    distinctive = any(s >= 0.8 and ta[i].weight == 1.0 and tb[j].weight == 1.0 for i, j, s in pairs)
    rare_a = [t for k, t in enumerate(ta) if k not in ua and t.weight == 1.0 and not t.initial]
    rare_b = [t for k, t in enumerate(tb) if k not in ub and t.weight == 1.0 and not t.initial]
    if rare_a and rare_b:
        # both names keep a distinctive token the other lacks: "Ali Raza" vs "Ali Haider"
        score = 2 * cov_a * cov_b / (cov_a + cov_b) if cov_a + cov_b else 0.0
        score = min(score, 0.6)
        reason = "each name has a distinctive token the other lacks"
    else:
        hi, lo = max(cov_a, cov_b), min(cov_a, cov_b)
        score = hi * (0.75 + 0.25 * lo) if (rare_a or rare_b) else 2 * cov_a * cov_b / (cov_a + cov_b or 1)
        reason = "one name contains the other" if (rare_a or rare_b) else "all tokens aligned"
    left_a = [t for k, t in enumerate(ta) if k not in ua]
    left_b = [t for k, t in enumerate(tb) if k not in ub]
    if left_a and left_b and (rare_a or rare_b):
        score = min(score, 0.65)
        reason = "the names differ on both sides"
    if not distinctive:
        shorter, extra = (ta, left_b) if len(ta) <= len(tb) else (tb, left_a)
        full_common = len(shorter) >= 3 and not (left_a and left_b) and all(t.key in DROPPABLE for t in extra)
        if not full_common:
            score = min(score, 0.6)
            if not (left_a and left_b and (rare_a or rare_b)):
                reason = "only common tokens (Muhammad, Khan, Syed...) matched"
    return score, pairs, ua, ub, reason


def compare(a, b) -> Match:
    """Compare two names. Returns a Match with a score in [0, 1] and decision same / likely / different."""
    na = a if isinstance(a, Name) else parse(a)
    nb = b if isinstance(b, Name) else parse(b)
    score, pairs, ua, ub, reason = _score_tokens(na.tokens, nb.tokens)
    if na.father and nb.father:
        fscore = _score_tokens(na.father.tokens, nb.father.tokens)[0]
        if fscore < LIKELY:
            score = min(score, 0.5)
            reason = "fathers' names differ"
        else:
            score = min(1.0, score + 0.1 * fscore)
            reason += "; fathers' names agree"
    decision = "same" if score >= SAME else "likely" if score >= LIKELY else "different"
    return Match(
        na.raw, nb.raw, round(score, 3), decision,
        [(na.tokens[i].text, nb.tokens[j].text, round(s, 2)) for i, j, s in pairs],
        [t.text for k, t in enumerate(na.tokens) if k not in ua],
        [t.text for k, t in enumerate(nb.tokens) if k not in ub],
        reason,
    )


def dedupe(names: Sequence[str], threshold: float = SAME) -> List[List[int]]:
    """Group indices of names that refer to the same person. Compares only names that share a distinctive token."""
    parsed = [parse(n) for n in names]
    parent = list(range(len(names)))

    def find(i: int) -> int:
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    blocks: Dict[str, List[int]] = {}
    for i, p in enumerate(parsed):
        for t in p.tokens:
            if t.weight == 1.0 and not t.initial:
                blocks.setdefault(t.key[:4], []).append(i)
    seen = set()
    for idx in blocks.values():
        for x in range(len(idx)):
            for y in range(x + 1, len(idx)):
                i, j = idx[x], idx[y]
                if (i, j) in seen:
                    continue
                seen.add((i, j))
                if compare(parsed[i], parsed[j]).score >= threshold:
                    parent[find(i)] = find(j)
    groups: Dict[int, List[int]] = {}
    for i in range(len(names)):
        groups.setdefault(find(i), []).append(i)
    return sorted(groups.values(), key=lambda g: (-len(g), g[0]))


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def _bench(path: str, verbose: bool = True) -> dict:
    rows = [json.loads(ln) for ln in open(path, encoding="utf-8") if ln.strip()]
    tp = fp = fn = tn = 0
    misses = []
    for r in rows:
        m = compare(r["a"], r["b"])
        pred = m.decision != "different"
        if pred and r["same"]:
            tp += 1
        elif pred:
            fp += 1
        elif r["same"]:
            fn += 1
        else:
            tn += 1
        if pred != r["same"]:
            misses.append({"a": r["a"], "b": r["b"], "expected_same": r["same"], "score": m.score, "reason": m.reason})
    p = tp / (tp + fp) if tp + fp else 0.0
    rc = tp / (tp + fn) if tp + fn else 0.0
    res = {"pairs": len(rows), "tp": tp, "fp": fp, "fn": fn, "tn": tn, "precision": round(p, 3), "recall": round(rc, 3),
           "f1": round(2 * p * rc / (p + rc), 3) if p + rc else 0.0, "misses": misses}
    if verbose:
        print(f"{len(rows)} pairs  precision {res['precision']}  recall {res['recall']}  F1 {res['f1']}")
        for m in misses:
            print(f"  MISS expected {'same' if m['expected_same'] else 'different'}, score {m['score']}: {m['a']}  |  {m['b']}")
    return res


def main(argv: Optional[Sequence[str]] = None) -> int:
    ap = argparse.ArgumentParser(prog="naam", description="Match Pakistani names across spellings and scripts.")
    ap.add_argument("names", nargs="*", help="two names to compare")
    ap.add_argument("--dedupe", metavar="FILE", help="group duplicate names in a file (one per line, '-' for stdin)")
    ap.add_argument("--threshold", type=float, default=SAME, help="score needed to merge in --dedupe (default 0.88)")
    ap.add_argument("--bench", metavar="JSONL", help="score labelled pairs {a, b, same}")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--version", action="version", version=f"naam {__version__}")
    args = ap.parse_args(argv)

    if args.bench:
        res = _bench(args.bench)
        return 0 if not res["misses"] else 1
    if args.dedupe:
        fh = sys.stdin if args.dedupe == "-" else open(args.dedupe, encoding="utf-8")
        names = [ln.strip() for ln in fh if ln.strip()]
        groups = dedupe(names, args.threshold)
        if args.json:
            print(json.dumps([[names[i] for i in g] for g in groups], ensure_ascii=False))
        else:
            for g in groups:
                if len(g) > 1:
                    print(" = ".join(names[i] for i in g))
            print(f"{len(names)} names -> {len(groups)} people")
        return 0
    if len(args.names) != 2:
        ap.error("give exactly two names, or use --dedupe / --bench")
    m = compare(*args.names)
    if args.json:
        print(json.dumps(m.__dict__, ensure_ascii=False))
    else:
        print(f"{m.decision.upper()}  score {m.score}  ({m.reason})")
        for x, y, s in m.pairs:
            print(f"  {x:<16} ~ {y:<16} {s}")
        for x in m.unmatched_a:
            print(f"  {x:<16}   (only in first)")
        for y in m.unmatched_b:
            print(f"  {'':<16}   {y}  (only in second)")
    return 0 if m.decision != "different" else 1


if __name__ == "__main__":
    sys.exit(main())
