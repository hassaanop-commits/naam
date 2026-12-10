# naam

**Match Pakistani names across spellings, scripts, initials, titles and father's names.** Built for KYC, customer dedup and record linkage. Deterministic, zero dependencies.

The same person shows up in a database as *Muhammad Hussain*, *Mohd. Husain*, *M. Hussain* and *محمد حسین*. Plain string similarity can't merge those without also merging different people, such as *Hamid Khan* and *Ahmed Khan*, or *Muhammad Hussain* and *Mahmood Hussain*. Screening vendors call this out as the core pain of South Asian and Arabic name matching. There is academic work on phonetic matching of Pakistani names, but there was no open-source library for it. `naam` (Urdu: *name*) is that library.

```text
$ naam "Mohd. Hussain s/o Abdur Rehman" "Muhammad Husain S/O Abdul Rahman"
SAME  score 1.0  (all tokens aligned; fathers' names agree)
  Hussain          ~ Husain           1.0
  Mohd             ~ Muhammad         1.0

$ naam "Syed Ali Raza" "سید علی رضا"
SAME  score 0.912  (all tokens aligned)

$ naam "Hamid Khan" "Ahmed Khan"
DIFFERENT  score 0.407  (the names differ on both sides)
```

## Results

On 45 held-out pairs (25 same person, 20 different people), written after development and **not tuned on**:

| Method | Precision | Recall | F1 |
|---|---:|---:|---:|
| difflib ratio on the full string (threshold tuned on dev) | 0.500 | 0.800 | 0.615 |
| difflib on sorted tokens (threshold tuned on dev) | 0.528 | 0.760 | 0.623 |
| **naam** (`same` or `likely` counted as a match) | **0.962** | **1.000** | **0.980** |

The dev set ([`dev_pairs.jsonl`](examples/dev_pairs.jsonl), 65 pairs) scores 1.000, but it was used during development, so the held-out number is the one to trust. To reproduce the table, run `python benchmarks/baseline.py`.

The one held-out miss is *Kamran Khan* vs *Imran Khan*. The consonant skeletons `kmrn` and `mrn` are close enough to pass, so `naam` calls them `likely` when they are different people. Very short names that differ only by one added consonant are a known weak spot.

Speed is about 11,000 comparisons per second on one core. `dedupe()` only compares names that share a distinctive token, so it doesn't compare every name against every other.

## How it works

1. **Clean up.** Titles (`Mr`, `Dr`, `Engr.`, `Mst.`, `جناب`…) are dropped. A father's or husband's name after `s/o`, `d/o`, `w/o`, `bin`, `ولد`, `بنت` is split off and compared separately. `Abdul / Abdur / Abdus / Abd al- + X` and `عبدال + X` become one token, so *Abdur-Rehman* = *Abdul Rahman* = *عبدالرحمن*. *Abdullah* is kept as its own name.
2. **Consonant skeleton.** Urdu script mostly doesn't write short vowels, so each token is reduced to consonants with one shared mapping for both scripts: `ث س ص` and `s` → `s`, `ذ ز ض ظ` and `z` → `z`, `kh`/`خ` → `x`, `q`/`ق` → `k`, and so on. *Rizwan* and *رضوان* both become `rzn`. *Khurram* and *خرم* both become `xrm`.
3. **Common-name dictionary.** Skeletons collide for some very common names: *Hamid / Ahmed / Hammad* are all `hmd`, *Muhammad / Mahmood* are both `mhmd`, *Syed / Saeed* are both `sd`. About 45 frequent names and family names are matched by an explicit spelling pattern plus their Urdu forms. A spelling the dictionary doesn't know is never matched to an ambiguous skeleton.
4. **Order-free alignment.** Tokens are paired one-to-one by similarity, so *Khan Imran* = *Imran Khan*. Initials match a full name that starts with the same letter, at reduced confidence (*M. Usman* ~ *Muhammad Osman*).
5. **Weighted decision.** Tokens many unrelated people share (*Muhammad, Syed, Khan, Ali, Ahmed, Malik, Sheikh, Chaudhry, Bibi*…) carry 0.35 weight. The rules:
   - A match needs at least one distinctive token in common.
   - A name that contains the other (*Shahid Afridi* ⊂ *Shahid Khan Afridi*) scores high.
   - Names that each have a distinctive token the other lacks (*Ali Raza* vs *Ali Haider*) are capped low.
   - Different fathers' names override everything.

Every result explains itself. You get the aligned pairs with their similarities, the tokens left over on each side, and a one-line reason.

## Install

```bash
pip install git+https://github.com/hassaanop-commits/naam.git
```

It needs no dependencies (Python ≥ 3.10). You can also copy `naam.py`.

## Usage

```python
from naam import compare, dedupe, skeleton

m = compare("Ch. Javed Iqbal", "Chaudhry Javaid Iqbal")
m.decision, m.score        # ('same', 1.0)
m.pairs                    # [('Iqbal', 'Iqbal', 1.0), ('Javed', 'Javaid', 1.0), ('Ch', 'Chaudhry', 1.0)]
m.reason                   # 'all tokens aligned'

compare("Fatima Bibi w/o Aslam", "Fatima Bibi w/o Akram").reason   # "fathers' names differ"

names = ["Muhammad Hussain", "Mohd Husain", "محمد حسین", "Mahmood Hussain", "Ayesha Khan", "Aisha Khan"]
[[names[i] for i in g] for g in dedupe(names)]
# [['Muhammad Hussain', 'Mohd Husain', 'محمد حسین'], ['Ayesha Khan', 'Aisha Khan'], ['Mahmood Hussain']]

skeleton("Shahzad"), skeleton("شہزاد")     # ('Shzd', 'Shzd')
```

```bash
naam "M. Usman Khan" "Muhammad Osman Khan"          # compare two names, exit 1 if different
naam --dedupe customers.txt                          # group duplicates, one name per line
naam --dedupe customers.txt --json --threshold 0.8   # looser merge, JSON groups
naam --bench my_pairs.jsonl                          # score your own labelled pairs {a, b, same}
```

Decisions: `same` (score ≥ 0.88), `likely` (≥ 0.70) and `different`. For screening where a miss is expensive, treat `likely` as a match that needs review. For automatic merging, use `same` only.

## Limits

- Names that differ only by a long vowel lose that difference in the skeleton. *Ghafoor / Ghaffar* and *Hassan / Husna* are handled by the dictionary, but rarer pairs like these are not.
- The dictionary covers common Muslim Pakistani names. Rare names fall back to skeleton similarity, which is weaker for very short names (see the held-out miss).
- It matches names, not identities. For real KYC decisions, combine it with CNIC, date of birth or phone number.
- The dev and held-out pairs use name strings only, with no other personal data. Many held-out names are public figures, so others can check the labels.

## License

MIT
