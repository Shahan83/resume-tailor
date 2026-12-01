"""
linter.py — deterministic rule checker for resume tailor operations

Usage:
  python linter.py --ops <ops.json> [--headline <text>] [--section <key>]

Returns JSON:
  {"pass": true/false, "violations": [...]}

Rules owned by this linter (model tokens NOT spent on these):
  - No em dash
  - No hyphenated compound modifier (only if style.ban_hyphenated_compounds)
  - Skills count (style.skills_min to style.skills_max)
  - No two consecutive bullets in a role start with same verb
  - Product rules: phrases banned per product, per section (my-data/config.json)
  - Headline not repeated in summary
  - Banned skill labels and style.banned_words
  - Scope bullet position 1 or removed (never position 3+)
  - First summary sentence not a list (heuristic)
  - Banned brochure-speak filler phrases (the "1,000 strangers" list)
  - Weak bullet openers ("responsible for", "helped"...) and filler words ("various", ...)
"""
import sys
import json
import re
import argparse
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import kb as kbstore
from config import CONFIG, STYLE

# ── Constants ──────────────────────────────────────────────────────────────────

EM_DASH = "—"
EN_DASH = "–"

# Hyphenated patterns that are banned
HYPHEN_PATTERNS = [
    r"\bend-to-end\b",
    r"\bcross-functional\b",
    r"\breal-time\b",
    r"\bhigh-impact\b",
    r"\bwell-defined\b",
    r"\bfast-paced\b",
    r"\b\d+-[A-Za-z]\w*\b",           # any number-noun hyphen e.g. 6-week
    r"\b\w+-(based|driven|led|focused|grade|enabled|facing|level)\b",
]

# Candidate-specific lists live in my-data/config.json
BANNED_SKILLS = CONFIG.get("banned_skills", [])

# [{"name": ..., "sections": [...], "banned_phrases": [...]}, ...]
PRODUCT_RULES = CONFIG.get("product_rules", [])

# Brochure-speak that's filler regardless of context — the "1,000 strangers" signal.
FILLER_PHRASES = [
    "drive efficiency", "driving efficiency", "best practices", "operational excellence",
    "stakeholder alignment", "value-add", "thought leadership",
    "dynamic environment", "results driven", "synergy", "synergies",
    "move the needle", "low hanging fruit", "circle back", "deep dive",
]

# Weak openers and low-signal filler words. Openers are only flagged at the
# start of a bullet; filler words are flagged anywhere in new text.
WEAK_OPENERS = [
    "responsible for", "helped", "helping", "assisted", "assisting", "worked on",
    "involved in", "participated in", "tasked with", "duties included",
]
FILLER_WORDS = ["various", "successfully", "effectively"]


# ── Helpers ────────────────────────────────────────────────────────────────────

def _new_texts(ops: list) -> list[tuple[int, dict, str]]:
    """Yield (op_index, op, text) for every op that has a 'new' text field."""
    for i, op in enumerate(ops):
        text = op.get("new") or op.get("new_text") or ""
        if text:
            yield i, op, text


def _first_verb(text: str) -> str:
    """Extract the first word (assumed to be the action verb) from a bullet."""
    words = text.strip().split()
    return words[0].lower() if words else ""


def check_em_dash(ops: list) -> list:
    violations = []
    for i, op, text in _new_texts(ops):
        text = re.sub(r"(?<=\d)\s?–\s?(?=\d)", "-", text)   # ranges such as 2019–2021 are fine
        if EM_DASH in text or EN_DASH in text:
            char = EM_DASH if EM_DASH in text else EN_DASH
            violations.append({
                "type": "em_dash",
                "op_index": i,
                "rule": "No em dash or en dash allowed",
                "detail": f"Found '{char}' in: {text[:80]!r}"
            })
    return violations


def check_hyphens(ops: list) -> list:
    violations = []
    for i, op, text in _new_texts(ops):
        for word in STYLE["allowed_hyphens"]:
            text = re.sub(re.escape(word), word.replace("-", " "), text, flags=re.I)
        for pattern in HYPHEN_PATTERNS:
            match = re.search(pattern, text, re.IGNORECASE)
            if match:
                violations.append({
                    "type": "hyphen_compound",
                    "op_index": i,
                    "rule": "No hyphenated compound modifiers",
                    "detail": f"Banned pattern '{match.group()}' in: {text[:80]!r}"
                })
                break  # One violation per op is enough signal
    return violations


def check_skills_count(ops: list) -> list:
    """Skills section size, from style.skills_min and style.skills_max."""
    violations = []
    # Find skills ops — replace_para/replace_text in 'skills' section
    skills_ops = [op for op in ops if op.get("section", "").lower() == "skills"
                  and op.get("op") in ("replace_text", "replace_para")]
    if not skills_ops:
        return violations
    # The skills section is typically one paragraph with dot-separated items
    # Count items in the new text of each skills op
    for op in skills_ops:
        text = op.get("new", "")
        # Dot separator format: "Skill One · Skill Two · ..."
        items = [s.strip() for s in re.split(r"[·•|,;\n]", text) if s.strip()]
        if items and not (STYLE["skills_min"] <= len(items) <= STYLE["skills_max"]):
            violations.append({
                "type": "skills_count",
                "op_index": ops.index(op),
                "rule": f"Skills section must have {STYLE['skills_min']} to {STYLE['skills_max']} items",
                "detail": f"Found {len(items)} items: {items}"
            })
    return violations


def check_consecutive_verbs(ops: list, structured: dict) -> list:
    """No two adjacent bullets in a role start with the same verb, counting unchanged neighbours."""
    violations = []
    reordered = {o.get("section") for o in ops if o.get("op") == "reorder_bullets"}
    for section in {o.get("section") for o in ops if o.get("section")} - reordered:
        if not re.fullmatch(r"role-\d+", section):
            continue
        seq = {float(p["ordinal"]): (p["text"], None)
               for p in structured.get("sections", {}).get(section, []) if p["ordinal"] > 0}
        n = 0
        for i, op in enumerate(ops):
            if op.get("section") != section:
                continue
            if op.get("op") in ("replace_text", "replace_para"):
                seq[float(op.get("para_ordinal", 0))] = (op.get("new", ""), i)
            elif op.get("op") == "delete_bullet":
                seq.pop(float(op.get("para_ordinal", 0)), None)
            elif op.get("op") == "insert_bullet":
                n += 1
                seq[op.get("after_ordinal", 0) + n / 1000] = (op.get("new", ""), i)
        rows = [(k, *seq[k]) for k in sorted(seq) if seq[k][0].strip()]
        for (ka, a, ia), (kb, b, ib) in zip(rows, rows[1:]):
            if ia is None and ib is None or (not structured and kb - ka > 1):
                continue
            if _first_verb(a) == _first_verb(b):
                violations.append({
                    "type": "consecutive_verb",
                    "op_index": ib if ib is not None else ia,
                    "rule": "No two consecutive bullets start with the same verb",
                    "detail": f"Verb '{_first_verb(b)}' used consecutively in section '{section}'"
                })
    return violations


def check_product_rules(ops: list) -> list:
    violations = []
    for i, op, text in _new_texts(ops):
        section = op.get("section", "").lower()
        for rule in PRODUCT_RULES:
            if section not in rule.get("sections", []):
                continue
            for phrase in rule.get("banned_phrases", []):
                if phrase.lower() in text.lower():
                    violations.append({
                        "type": "product_banned_phrase",
                        "op_index": i,
                        "rule": f"{rule.get('name', 'Product')}: banned phrase '{phrase}'",
                        "detail": f"Found in section '{section}': {text[:80]!r}"
                    })
    return violations


def check_filler_phrases(ops: list) -> list:
    violations = []
    for i, op, text in _new_texts(ops):
        for phrase in FILLER_PHRASES:
            if re.search(rf"\b{re.escape(phrase)}\b", text, re.I):
                violations.append({
                    "type": "filler_phrase",
                    "op_index": i,
                    "rule": f"Banned brochure-speak phrase: '{phrase}'",
                    "detail": f"Found in: {text[:80]!r}"
                })
    return violations


def check_weak_language(ops: list) -> list:
    violations = []
    for i, op, text in _new_texts(ops):
        low = text.strip().lower()
        for opener in WEAK_OPENERS:
            if low.startswith(opener):
                violations.append({
                    "type": "weak_opener",
                    "op_index": i,
                    "rule": f"Bullet must lead with a strong action verb, not '{opener}'",
                    "detail": f"Found in: {text[:80]!r}"
                })
                break
        for word in FILLER_WORDS:
            if re.search(rf"\b{word}\b", low):
                violations.append({
                    "type": "filler_word",
                    "op_index": i,
                    "rule": f"Low-signal filler word '{word}' not allowed",
                    "detail": f"Found in: {text[:80]!r}"
                })
    return violations


def check_headline_in_summary(ops: list, headline: str) -> list:
    if not headline:
        return []
    violations = []
    for i, op, text in _new_texts(ops):
        if op.get("section", "").lower() == "summary":
            if headline.lower().strip() in text.lower():
                violations.append({
                    "type": "headline_in_summary",
                    "op_index": i,
                    "rule": "Summary must not repeat the CV headline",
                    "detail": f"Headline '{headline}' found in summary text"
                })
    return violations


def check_banned_skills(ops: list) -> list:
    violations = []
    for i, op, text in _new_texts(ops):
        if op.get("section", "").lower() == "skills":
            items = {s.strip().lower() for s in re.split(r"[·•|,;\n]", text)}
            for banned in BANNED_SKILLS:
                if banned.strip().lower() in items:
                    violations.append({"type": "banned_skill", "op_index": i,
                                       "rule": f"Banned skill label: '{banned}'",
                                       "detail": f"Found in: {text[:80]!r}"})
        for word in STYLE["banned_words"]:
            if re.search(rf"\b{re.escape(word)}\b", text, re.IGNORECASE):
                violations.append({"type": "banned_word", "op_index": i,
                                   "rule": f"Banned word '{word}'",
                                   "detail": f"Found in: {text[:80]!r}"})
    return violations


def check_scope_bullet_position(ops: list) -> list:
    """Scope bullet must be at position 1 (ordinal 1 = second in section, after header) or removed.
    Skip check if a reorder_bullets op exists for the same section — the reorder determines final position."""
    violations = []
    scope_signals = re.compile(
        r"\b(led|oversaw|managed|owned|headed|directed)\b.*\b(teams?|org|organi[sz]ation|department|squad|staff)\b",
        re.IGNORECASE,
    )
    # Sections that have a reorder op — skip scope position check for these
    sections_with_reorder = {op["section"] for op in ops if op.get("op") == "reorder_bullets" and "section" in op}

    for i, op in enumerate(ops):
        if op.get("op") in ("replace_text", "replace_para"):
            section = op.get("section", "")
            if section in sections_with_reorder:
                continue  # reorder determines final position; linter cannot check pre-reorder ordinals
            text = op.get("new", "")
            ordinal = op.get("para_ordinal", 0)
            # Ordinal 0 is the role header, ordinal 1 is first bullet
            if scope_signals.search(text) and ordinal >= 3:  # position 3+ is a violation
                violations.append({
                    "type": "scope_bullet_position",
                    "op_index": i,
                    "rule": "Scope bullet must be in position 1 or removed, never position 3+",
                    "detail": f"Scope bullet at para_ordinal {ordinal}: {text[:80]!r}"
                })
    return violations


def check_summary_first_sentence(ops: list) -> list:
    """First summary sentence must not be a list (heuristic: 3+ commas or 3+ 'and')."""
    violations = []
    for i, op, text in _new_texts(ops):
        if op.get("section", "").lower() == "summary":
            first_sentence = text.split(".")[0] if "." in text else text
            comma_count = first_sentence.count(",")
            and_count = len(re.findall(r"\band\b", first_sentence, re.IGNORECASE))
            if comma_count >= 3 or and_count >= 3:
                violations.append({
                    "type": "summary_first_sentence_list",
                    "op_index": i,
                    "rule": "Summary first sentence must not be a list",
                    "detail": f"{comma_count} commas / {and_count} 'and' in first sentence: {first_sentence[:80]!r}"
                })
    return violations


# ── Main ───────────────────────────────────────────────────────────────────────

def lint(ops: list, headline: str = "", structured: dict = None) -> dict:
    ops = [o if isinstance(o, dict) else {} for o in ops]
    violations = []
    if STYLE["ban_em_dash"]:
        violations += check_em_dash(ops)
    if STYLE["ban_hyphenated_compounds"]:
        violations += check_hyphens(ops)
    violations += check_skills_count(ops)
    violations += check_consecutive_verbs(ops, structured or {})
    violations += check_product_rules(ops)
    for i, op, text in _new_texts(ops):
        term = kbstore.breaks_never_say(text)
        if term:
            violations.append({"type": "never_say", "op_index": i, "rule": f"The user ruled out '{term}'",
                               "detail": f"Found in: {text[:80]!r}"})
    violations += check_filler_phrases(ops)
    violations += check_weak_language(ops)
    violations += check_headline_in_summary(ops, headline)
    violations += check_banned_skills(ops)
    violations += check_scope_bullet_position(ops)
    violations += check_summary_first_sentence(ops)

    return {
        "pass": len(violations) == 0,
        "violation_count": len(violations),
        "violations": violations
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--ops", required=True, help="Path to JSON ops file")
    parser.add_argument("--headline", default="", help="CV headline to check against summary")
    parser.add_argument("--structured", help="extract_text.py --structured output, so unchanged neighbours are checked too")
    args = parser.parse_args()

    with open(args.ops, encoding="utf-8-sig") as f:
        ops = json.load(f)

    structured = json.loads(Path(args.structured).read_text(encoding="utf-8-sig")) if args.structured else {}
    result = lint(ops, headline=args.headline, structured=structured)
    print(json.dumps(result, indent=2, ensure_ascii=False))
    if not result["pass"]:
        sys.exit(1)
