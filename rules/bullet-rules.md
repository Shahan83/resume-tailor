# Experience Bullet Rules

Load this file only when editing Experience role bullets.

---

## Bullet structure
- Format: [Action verb] + [What] + [Outcome/Scale]
- Every bullet must be easy to read in one pass
- No long compound sentences
- Single idea per sentence — if two outcomes, write two short sentences within the same bullet
- Fewer than 35 words per sentence, fewer than 3 commas

## Rewrite criteria
- Rewrite when it materially improves JD alignment:
  - Stronger ATS signal — including matching the JD's own term for something the bullet already describes (e.g. JD says "onboarding", bullet says "new starter training" for the same activity: rewriting to the JD's term is correct, not echo)
  - Better screener scan signal
  - Tighter framing of existing content
  - Surfacing a buried or mislabeled signal
- Never rewrite for purely cosmetic or tonal reasons that carry no JD-alignment value (e.g. swapping one adjective for a near-synonym with no keyword or scan benefit)
- "JD echo" means the rewrite ADDS a claim, scope, tool, or metric not in the original — not that the new phrasing happens to overlap with JD language. A same-fact reword into the JD's vocabulary is not echo; ship it. Emit no op when the rewrite would add something untrue of the original.
- If a KB fact is genuinely absent from every existing bullet (not a rewrite target, an actual gap), use `insert_bullet` instead of forcing an unrelated bullet to cover it.

## Consecutive verb rule
- No two consecutive bullets in a role start with the same verb
- Check the full delivery sequence, not just adjacent pairs

## Thematic overlap
- No two bullets in the same role cover the same theme or outcome
- Resolve before outputting, not in QA

## Bold discipline
- Bold only: key outcomes, numbers, high-signal domain phrases within each bullet
- Never bold the opening verb or the first clause
- Exception: bold the opening phrase when it names the function or domain owned
  - Correct: "**Redesigned Intake Triage**, a checklist..."
  - Wrong: "**Managed** the weekly rota..."
- Correct: "...cut waiting time **from 9 days to 4**"

## Scope bullet
- Position: para_ordinal 1 (first bullet after role header) or removed
- Never at position 3 or later
- Scope bullets: sentences that state team size, direct reports, or org scope

## Section-specific rules

Role-specific and product-specific constraints live in `my-data/candidate-rules.md`. Two apply to everyone:
- Do not repeat the same metric in two jobs. State it once and reframe the other around different activities.
- Frame each role as the function it was. Do not relabel one function's work as another's to match a JD.

## What NOT to change
- Job titles
- Company names
- Dates
- Degrees, institutions, certifications
- Any metric not in the original resume

## Overfit check
If a rewrite is only JD echo with no grounding in actual experience:
Emit no op for that bullet. Never write "No change needed" as `new` text.

---

## Projects section (SECTION_KEY: projects, only if the resume has one)

Project entries are prose descriptions, not verb-first bullets, so the consecutive-verb and scope-bullet rules do not apply. Everything else does.

- Product rules in `my-data/candidate-rules.md` apply here exactly as they do to role bullets.
- **No client names** anywhere in a project description. Keep it capability and architecture focused.
- Hyphen and em dash rules apply to prose exactly as they do to bullets.
- Only rewrite a project description when it materially improves JD alignment (surfaces a JD-relevant capability the current text buries). If the JD's domain is disjoint from the projects, return `[]`.
- Do not invent capabilities. Do not add new ones to chase the JD.
