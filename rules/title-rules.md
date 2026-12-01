# Title / Headline Rules

Load this file only when editing the `title` section (the CV headline paragraph).

---

## What this section is
- Present only if the user set "headline" in my-data/config.json. Keep the existing headline and adopt the JD's term where it is true.
- Single paragraph, para_ordinal 0 within the `title` section key. Use `replace_para`.
- It sits directly under the name, above the summary. It is the first thing a recruiter reads.

## Rewrite criteria
- Rewrite when the JD's own title or seniority language would land harder here than the current headline — same standard as bullets: stronger ATS/screener signal, not cosmetic preference.
- The headline may adopt one term from the JD's title, provided the level is grounded in scope actually held.
- Do not invent a title or level not grounded in actual scope. If the JD's title implies a level meaningfully above what's grounded, keep the grounded framing — do not chase the JD's exact title at the cost of an ungrounded level claim.
- If the current headline already fits the JD well, output `[]`. Don't rewrite for variety.

## Mechanical constraints (also linter-enforced where noted)
- No em dash / en dash (global rule)
- No hyphenated compound modifiers (global rule)
- Keep it a single line — no periods, no lists, under ~8 words
- Never repeat verbatim in the Summary section (cross-checked by the summary linter rule; if you rewrite the title, flag in `why` if the summary may now need a matching pass)
- All caps to match existing formatting convention, unless the source paragraph is not all caps (match whatever case the current headline uses)

## Top-third coherence
The title is the reader's first signal of what role this candidate is going for. It must agree with the summary's opening bucket order and the most recent role's framing — don't let the title point at one function while the summary's JD-relevance ordering points at another.

## Overfit check
Same standard as bullets: a title change that asserts a role/scope/domain not grounded in actual experience is overfit — output `[]` instead. A title change that simply reframes existing grounded scope in the JD's vocabulary is not overfit — ship it.
