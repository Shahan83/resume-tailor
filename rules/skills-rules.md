# Skills Section Rules

Load this file only when editing the Skills section.

---

## Format
- Size within `style.skills_min` and `style.skills_max` in my-data/config.json. When a JD names a hard
  keyword you can genuinely ground but the list lacks, ADD it. Never pad to hit a number.
- Keep the master's layout (one line, several lines or categories)
- Keep the master's formatting. Never use set_bold on a skills line
- Keep the master's separator
- Use standard portal terms (LinkedIn style)
- ONE concept per skill, 1 to 3 words. Never stack modifiers (not "Enterprise Network Security Strategy", use "Network Security"). Never write a skill that reads like a bullet (not "Scheduling, Rostering & Cover", use "Scheduling" and "Rostering" as separate skills)
- No "&" in a skill unless it is a standard term that cannot be written without it. "Budgets & Planning" must be split. When in doubt split it

## Content rules
- Use JD terminology only where it maps to existing experience
- A JD keyword may be added only if the resume or KB_FACTS already shows that skill. Never invent a label for one it does not show
- Never fabricate a skill term. If a JD priority has no grounded equivalent, flag the gap — do not invent a term
- Before proposing any new skill term, verify it is grounded in actual experience

## Banned terms
- Every label in `banned_skills` in my-data/config.json (the linter enforces these)
- Every word in `style.banned_words`

## Reorder logic
- Reorder the skills list to put the highest JD-signal terms first
- When a grounded JD keyword is missing from the list, prefer ADDING it (up to style.skills_max) over
  swapping out an existing skill. Only swap or drop when you are already at the maximum, and then drop the
  lowest JD-relevance item.
- Never drop a skill that is genuinely grounded and differentiated

## Current baseline skills (for reference)
The master resume skills section has these — check current state via extract_text.py.
Reorder and swap to best match the JD.
