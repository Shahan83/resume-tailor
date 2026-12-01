"""
config.py - paths, user settings and shared text checks

Reads my-data/config.json, falling back to templates/my-data/config.json. Importing this module also
switches stdout to UTF-8, so piping output works on Windows consoles that default to cp1252.
"""
import json
import re
import sys
from pathlib import Path

for _s in (sys.stdout, sys.stderr):
    if hasattr(_s, "reconfigure"):
        _s.reconfigure(encoding="utf-8")

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "my-data"
TEMPLATE = ROOT / "templates" / "my-data"
OUTPUT = ROOT / "output"

HISTORY = DATA / "history"
RUNS = HISTORY / "runs"
LEDGER = HISTORY / "used-facts.json"
BANK = DATA / "bank"

STYLE_DEFAULTS = {
    "skills_min": 0,
    "skills_max": 40,
    "max_bullets_per_role": 0,           # 0 = no cap
    "free_bullet_budget": 3,
    "ban_em_dash": True,
    "ban_hyphenated_compounds": False,
    "allowed_hyphens": [],
    "banned_words": [],
}

# Unfilled template tokens and other stand-ins that must never reach a resume
TOKEN = re.compile(
    r"<\s*(?:your name|headline|email,|two or three|job title|earlier job|employer|dates|first bullet|second bullet|"
    r"new text|skill|qualification|level|city|country|lowest pay|pay at|licence|number and|what you did|function or|industries)"
    r"[^<>\n]*>|PLACEHOLDER|\bTBD\b|(?:[$€£₹]|\b(?:by|to|of|from)\s)X{2,}\b|\bX{2,}\s?%|\[X+\]|\{\{[^}\n]*\}\}|\[(?:your|job|company|employer|name|date|dates|metric|number|"
    r"level|title|city|skill|insert|add|bullet|amount|role)\b[^\]\n]*\]", re.I)
_NO_CHANGE = re.compile(
    r"^\W*(?:no changes?(?:\s+(?:is|are))?(?:\s+(?:needed|required|necessary|made))?|no edits?(?: needed)?|unchanged|keep as is|as is|same|none|null|todo|"
    r"n\s*/\s*a|same as (?:original|before|above|current))\W*$", re.I)


def not_resume_text(s) -> bool:
    """True for empty text, a no-change marker or an unfilled stand-in."""
    return not isinstance(s, str) or not s.strip() or not re.search(r"\w", s) or bool(_NO_CHANGE.match(s) or TOKEN.search(s))


def load() -> dict:
    for base in (DATA, TEMPLATE):
        f = base / "config.json"
        if not f.exists():
            continue
        try:
            cfg = json.loads(f.read_text(encoding="utf-8-sig"))
            assert isinstance(cfg, dict), "the file must hold one {...} object"
            style = cfg.get("style", {})
            assert isinstance(style, dict), '"style" must be an object'
            for k, v in style.items():
                assert k in STYLE_DEFAULTS, f'unknown style setting "{k}"'
                assert type(v) is type(STYLE_DEFAULTS[k]), f'style "{k}" should look like {STYLE_DEFAULTS[k]!r}'
            for k in ("product_rules", "banned_skills"):
                assert isinstance(cfg.get(k, []), list), f'"{k}" must be a list'
            name = cfg.get("candidate_file_name", "Tailored_Resume")
            assert isinstance(name, str) and re.fullmatch(r"\w[\w .-]*", name) and ".." not in name, \
                '"candidate_file_name" must be a plain file name without slashes'
            assert isinstance(cfg.get("headline", ""), str), '"headline" must be text'
            return cfg
        except (ValueError, AssertionError) as e:
            sys.exit(f"ERROR in {f.relative_to(ROOT).as_posix()}: {e}")
    return {}


CONFIG = load()
STYLE = {**STYLE_DEFAULTS, **CONFIG.get("style", {})}
