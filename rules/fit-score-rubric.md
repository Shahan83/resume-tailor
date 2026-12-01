# Phase 0 Fit Score Rubric

The orchestrator reads this file and scores the role directly. No API call, no script.
Score across 5 dimensions, sum to 100, then write `fit-score.md` to the output folder using the template at the bottom.

---

## Candidate profile

Read `my-data/profile.md` before scoring. It defines FLOOR (compensation floor), RELOCATION_FLOOR,
HOME_LOCATION, TARGET_BAND, DISQUALIFIERS and the functions the candidate has genuinely owned. Do NOT score a function
listed there as owned as a hard-requirement gap on the strength of job title alone.

---

## Scoring Dimensions

### Dimension 1: JD Match — Hard Requirements (30 pts)
| Scenario | Points |
|---|---|
| All hard requirements met | 30 |
| 1 gap, recoverable (reframing can bridge it) | 22 |
| 1 gap, genuine (experience absent, cannot be reframed) | 15 |
| 2+ genuine gaps | 5-10 (use judgment) |
| Disqualifying gap (anything listed under DISQUALIFIERS in profile.md) | 0 |

Hard requirements: years of experience, domain or sector, mandatory tools/platforms, mandatory qualifications.

### Dimension 2: JD Match — Soft Priorities (20 pts)
| Scenario | Points |
|---|---|
| Strong coverage across most soft priorities | 18-20 |
| Good coverage, some gaps | 12-17 |
| Partial coverage, thin in key areas | 6-11 |
| Weak coverage overall | 0-5 |

Soft signals: scope, team size, type of customer or user, strategy vs execution balance, ways of working, tools.

### Dimension 3: Role Level Fit (15 pts)
The target band is TARGET_BAND in my-data/profile.md. Titles below are illustrations.

**Judge real scope, not the title string.** The same title means different things at a 10 person company and a
10,000 person one. Use headcount, team size, budget and reporting line from the JD where stated, infer the
effective level, then score against that.

| Scenario | Points |
|---|---|
| Exact TARGET_BAND match, scope normalized for company stage | 15 |
| One level below or above target | 7 |
| Two or more levels off | 0 |

### Dimension 4: Compensation Fit (20 pts)
Use the salary info gathered (stated in JD, or inferred via web search). Compare against FLOOR. Adjust the percentages to taste.
| Scenario | Points |
|---|---|
| Stated range at or above FLOOR | 20 |
| Stated range 80 to 99% of FLOOR | 10 |
| Stated range below 80% of FLOOR | 0 |
| Not stated, inferred at or above FLOOR | 16 (label: "Inferred, verify before accepting") |
| Not stated, inferred 80 to 99% of FLOOR | 8 (label: "Inferred, verify before accepting") |
| Not stated, inferred below 80% of FLOOR | 0 (label: "Inferred, verify") |
| FLOOR not given in profile.md | 10 (label: "No pay floor set") |
| Unable to infer | 10 (label: "Salary unknown, confirm before applying") |

### Dimension 5: Location Fit (15 pts)
| Scenario | Points |
|---|---|
| HOME_LOCATION or remote | 15 |
| Other city + salary at or above RELOCATION_FLOOR | 15 (relocation threshold met) |
| Other city + salary between FLOOR and RELOCATION_FLOOR | 8 (borderline, flag for the user's call) |
| Other city + salary below FLOOR | 0 |
| Other city + salary unknown | 8 (flag: "Confirm salary before deciding on location") |
| International | 8 by default, flag separately |

---

## Recommendation Bands
| Total Score | Label |
|---|---|
| 80-100 | APPLY |
| 65-79 | APPLY WITH AWARENESS |
| 50-64 | BORDERLINE |
| Below 50 | DO NOT APPLY |

---

## Scoring guidance (honest, no motivational inflation)

- Treat "hard requirement gaps with no possible reframe" (e.g. a sector or market the candidate has never worked in) as capping Dimension 1 low. When 2+ genuine hard-requirement gaps exist, the overall recommendation should not exceed BORDERLINE even if role-level and compensation match strongly. A strong comp/level fit does not rescue a genuine domain mismatch.
- Reasoning must be 3-4 lines, honest, no motivational tone.

---

## Output template — write this to `fit-score.md`

```
## Job Fit Score: <Company> — <Role Title>

| Dimension | Score | Max | Notes |
|---|---|---|---|
| JD Match: Hard Requirements | XX | 30 | <key confirms or gaps> |
| JD Match: Soft Priorities | XX | 20 | <coverage summary> |
| Role Level Fit | XX | 15 | <band match or mismatch> |
| Compensation Fit | XX | 20 | <stated or inferred range vs FLOOR> |
| Location Fit | XX | 15 | <city + relocation logic applied> |
| **Total** | **XX** | 100 | |

**Recommendation: <APPLY / APPLY WITH AWARENESS / BORDERLINE / DO NOT APPLY>**

### Flags
- <salary, location, or level ambiguity that needs resolution before applying, or "None">

### Key Gaps
- <Gap>: <recoverable / genuine gap> — <how to address, or note>

### Reasoning
<3-4 lines. Honest assessment. No motivational tone.>
```
