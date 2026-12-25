# Interview extraction evaluation

66 fictional transcripts with 105 turns: 22 in en-IN, 22 in hi-IN, 22 in mr-IN. They are written, not recorded, so they say nothing about speech recognition. The samples are small. One mistake moves a cell by many points.

**Parts 1 and 2 use no AI model.** They check Python code. Only part 3 measures how well a model extracts answers.

## 1. Python number reader (no AI model)

The right words are given, and Python turns them into a value. Unclear answers count as right when Python refuses them. The transcripts and the reader were written in the same project, so this shows that nothing broke. It is not an accuracy estimate for real users.

| Field | en-IN | hi-IN | mr-IN |
|---|---:|---:|---:|
| `applicant_name` (critical) | 1 of 1 (100%) | 1 of 1 (100%) | 1 of 1 (100%) |
| `applicant_dob` (critical) | 5 of 5 (100%) | 3 of 3 (100%) | 3 of 3 (100%) |
| `course_duration_months` | 1 of 1 (100%) | 1 of 1 (100%) | 1 of 1 (100%) |
| `course_cost_paise` (critical) | 2 of 2 (100%) | 2 of 2 (100%) | 3 of 3 (100%) |
| `requested_amount_paise` (critical) | 5 of 5 (100%) | 7 of 7 (100%) | 6 of 6 (100%) |
| `tenure_months` (critical) | 2 of 2 (100%) | 3 of 3 (100%) | 3 of 3 (100%) |
| `coapplicant_relation` | 2 of 2 (100%) | 2 of 2 (100%) | 2 of 2 (100%) |
| `coapplicant_employment` | 3 of 3 (100%) | 2 of 2 (100%) | 2 of 2 (100%) |
| `coapplicant_income_monthly_paise` (critical) | 9 of 9 (100%) | 8 of 8 (100%) | 8 of 8 (100%) |
| `coapplicant_obligations_monthly_paise` (critical) | 3 of 3 (100%) | 3 of 3 (100%) | 3 of 3 (100%) |

## 2. Engine safety rules (no AI model)

Each attempt pretends that a model returned a false value with full confidence.

| Attempt | Tried | Saved |
|---|---:|---:|
| A quote nobody said | 100 | 0 |
| A ten times the amount | 43 | 0 |
| A value the applicant never gave | 228 | 0 |

Not covered: a wrong choice between listed options, such as parent or sibling, passes these rules. The applicant still has to confirm every answer.

## 3. Extraction by a real model

**Not run: needs GROQ_API_KEY.** No accuracy is known for any model yet.
