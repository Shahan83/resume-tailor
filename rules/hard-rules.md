# Hard Rules — Resume Tailor Tool

These rules are enforced on every run, every section, without exception.
The linter (`lib/linter.py`) enforces the mechanical rules.
The verifier enforces the judgment rules.

---

## Mechanical rules (linter-owned)

### Hyphen and em dash prohibition
Controlled by `style.ban_em_dash` and `style.ban_hyphenated_compounds` in my-data/config.json. Ignore the half that is off.
- No em dashes (—) or en dashes (–) in output text, except in number ranges
- No hyphens as connectors
- No hyphenated compound modifiers — specific banned constructions:
  - end-to-end → "end to end", real-time → "real time", cross-functional → "cross functional"
  - Any number-noun hyphen: 6-week → "a 6 week"
  - Any \w+-based, \w+-driven, \w+-led, \w+-focused, \w+-grade, \w+-enabled, \w+-facing

### Skills section
- Number of skills within `style.skills_min` and `style.skills_max`. Prefer adding a grounded JD keyword over dropping a good existing skill. Never pad.
- Keep the master's own skills formatting. No per item bold. apply_ops.py keeps a fully bold line bold
- Banned skill labels: every entry in `banned_skills` in my-data/config.json
- No word listed in `style.banned_words`

### Consecutive verbs
- No two consecutive bullets in a role start with the same verb

### Generic filler phrases (banned outright)
These phrases are brochure-speak regardless of context — no bullet may contain them:
"drive efficiency", "driving efficiency", "best practices", "operational excellence",
"stakeholder alignment", "value-add", "thought leadership", "dynamic environment", "results driven",
"synergy", "synergies", "move the needle", "low hanging fruit", "circle back", "deep dive"
(as a noun/verb, e.g. "did a deep dive").

### Product rules (optional)
- Each product or project listed under `product_rules` in my-data/config.json has sections and banned phrases. The linter rejects those phrases in those sections.

### Summary structure
- Never repeat the CV headline in the summary
- First sentence must not be a list (max 2 commas, max 2 "and"). With more than three employers, group the buckets or use a second sentence
- Scope bullet: must be at position 1 (para_ordinal 1) or deleted — never at position 3+

---

## Judgment rules (verifier LLM-owned)

### No JD mirroring / overfit
- Overfit = the new text asserts a claim, scope, tool, or metric not present in the original bullet. That is what gets dropped (emit no op).
- Rewording an existing, true fact into the JD's own vocabulary is NOT overfit — it is the intended ATS/screener-signal rewrite. Don't reject a rewrite just because its wording resembles the JD; reject it only if it says something new.
- A rewrite may not add an outcome ("reduced costs"), a framing phrase ("nationwide"), a scope or a named tool that is absent from the original bullet AND from KB_FACTS. A tenure length or a JD ask is not evidence. Ground it, route it to the user for first-use confirmation, or drop the phrase.
- Every rewrite must have a JD-grounded reason: ATS signal (including vocabulary match), screener signal, buried signal, tighter framing

### Thematic overlap
- No two bullets in the same role cover the same theme or outcome

### Claim grounding
- Every claim must be traceable to actual experience
- Never invent metrics, tools, scope, or outcomes not in the original resume

### Concreteness (the "1,000 strangers" test)
- A bullet fails if it could describe 1,000 other candidates at 1,000 other companies with zero words changed. If a bullet names no tool, system, channel, client type, team name, artifact, or region AND carries no volume/time/money/team-size scope, it is too generic — flag it.
- Symptom pattern to flag even when no banned phrase matches literally: an abstract process noun ("processes", "practices", "workflows", "insights", "frameworks") paired with an abstract outcome verb ("improve", "drive", "translate", "enable") and nothing concrete in between. E.g. "Improved ward processes to support quality" — flag and ask the Writer to ground it in what was actually built (a checklist, a rota, a form) or, if the Writer cannot ground it without inventing, recommend the orchestrator surface it to the user as a gap needing real input rather than silently keeping the vague version.
- This check applies even when the Writer proposes NO change — an unchanged bullet that fails this test is still worth flagging as a "pre-existing gap" note (not a FAIL, since the Writer didn't introduce it) so the orchestrator can surface it to the user across runs.

### Interview defensibility
- Every bullet must pass: "could the candidate defend this with a 30-second story if asked in an interview?" If the claim is so smoothed-over or corporate-voiced that no real anecdote obviously sits behind it, flag it.

### Summary arc
- Must reflect the full career arc defined in my-data/profile.md
- Never mirror the JD blindly
- One bucket per tenure, ordered by JD relevance (never chronological)
- Never include company names or job titles in the summary

### Top-third coherence
- Title + first summary sentence + the most recent role's first bullet together must read as ONE target role, not a scatter of operations/sales/admin/product framing competing for attention. JD-relevance ordering inside the summary must not accidentally juxtapose two dissimilar functions in the first two lines a reader sees.
- If the title and the summary's opening bucket order don't agree on what role this candidate is going for, flag it — they must tell the same story.

### Bold discipline
- Bold only: key outcomes, numbers, high-signal domain phrases
- Never bold the opening verb or the first clause
- Exception: bold the opening phrase when it names the function or domain owned (e.g. "Redesigned Intake Triage")

### Sentence complexity
- Single idea per sentence
- Fewer than 35 words per sentence
- Fewer than 3 commas per sentence
- No comma before "and" (no Oxford/serial comma), anywhere
- Prefer fewer commas overall — when a sentence needs more commas to stay grammatical, split it into two short sentences within the same bullet instead of adding punctuation
- No participial chains (driving X, resulting in Y, enabling Z)

### Section order (LOCKED)
Summary → Skills → Experience roles in order (most recent first)
Use the order of the master resume. Skip sections it does not have.

---

## Specific constraints

### Candidate and product constraints
- my-data/candidate-rules.md is always passed alongside this file. Its constraints are as binding as these.

### Metric redundancy
- If one job states a metric, no other job repeats it

### Years of experience
- The figure stated in my-data/profile.md, or none if it gives none. Never derive it by arithmetic, never change it
