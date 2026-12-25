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

### `openai/gpt-oss-120b` on groq, 2026-12-26

Sample: 60 transcripts with 93 turns, the same number in each language.

Critical fields, target 95%. Languages are not averaged together:

| Language | Saved correctly | Asked again | Saved a wrong value | No answer |
|---|---:|---:|---:|---:|
| en-IN | 20 of 23 (87%) | 3 | 0 | 0 |
| hi-IN | 19 of 23 (83%) | 4 | 0 | 0 |
| mr-IN | 15 of 23 (65%) | 7 | 1 | 0 |

Every field:

| Field | en-IN | hi-IN | mr-IN |
|---|---:|---:|---:|
| `applicant_name` (critical) | 2 of 2 (100%) | 2 of 2 (100%) | 1 of 2 (50%) |
| `applicant_dob` (critical) | 3 of 4 (75%) | 2 of 2 (100%) | 2 of 2 (100%) |
| `course_name` | 1 of 3 (33%) | 0 of 1 (0%) | 0 of 1 (0%) |
| `institution_name` | 0 of 1 (0%) | 1 of 1 (100%) | 0 of 1 (0%) |
| `course_duration_months` | 0 of 1 (0%) | 1 of 1 (100%) | 1 of 1 (100%) |
| `course_cost_paise` (critical) | 1 of 2 (50%) | 1 of 2 (50%) | 1 of 2 (50%) |
| `requested_amount_paise` (critical) | 4 of 4 (100%) | 4 of 6 (67%) | 3 of 5 (60%) |
| `tenure_months` (critical) | 2 of 2 (100%) | 2 of 2 (100%) | 2 of 3 (67%) |
| `coapplicant_name` (critical) | 2 of 2 (100%) | 2 of 2 (100%) | 2 of 2 (100%) |
| `coapplicant_relation` | 2 of 2 (100%) | 2 of 2 (100%) | 2 of 2 (100%) |
| `coapplicant_employment` | 2 of 2 (100%) | 2 of 2 (100%) | 1 of 2 (50%) |
| `coapplicant_income_monthly_paise` (critical) | 5 of 5 (100%) | 5 of 5 (100%) | 3 of 5 (60%) |
| `coapplicant_obligations_monthly_paise` (critical) | 1 of 2 (50%) | 1 of 2 (50%) | 1 of 2 (50%) |

- Time per call: median 424 ms, p95 779 ms, over 51 calls that did not wait for a rate limit.
- Intent recognised: 88 of 93 turns.
- Values saved from a turn that did not hold them: 0.
- Calls that failed twice: 0.

### `qwen/qwen3.8-27b` on groq, 2026-12-26

Sample: 60 transcripts with 93 turns, the same number in each language.

Critical fields, target 95%. Languages are not averaged together:

| Language | Saved correctly | Asked again | Saved a wrong value | No answer |
|---|---:|---:|---:|---:|
| en-IN | 22 of 23 (96%) | 1 | 0 | 0 |
| hi-IN | 20 of 23 (87%) | 3 | 0 | 0 |
| mr-IN | 19 of 23 (83%) | 4 | 0 | 0 |

Every field:

| Field | en-IN | hi-IN | mr-IN |
|---|---:|---:|---:|
| `applicant_name` (critical) | 2 of 2 (100%) | 2 of 2 (100%) | 2 of 2 (100%) |
| `applicant_dob` (critical) | 4 of 4 (100%) | 2 of 2 (100%) | 2 of 2 (100%) |
| `course_name` | 3 of 3 (100%) | 1 of 1 (100%) | 1 of 1 (100%) |
| `institution_name` | 1 of 1 (100%) | 0 of 1 (0%) | 1 of 1 (100%) |
| `course_duration_months` | 1 of 1 (100%) | 1 of 1 (100%) | 1 of 1 (100%) |
| `course_cost_paise` (critical) | 1 of 2 (50%) | 2 of 2 (100%) | 1 of 2 (50%) |
| `requested_amount_paise` (critical) | 4 of 4 (100%) | 5 of 6 (83%) | 5 of 5 (100%) |
| `tenure_months` (critical) | 2 of 2 (100%) | 2 of 2 (100%) | 2 of 3 (67%) |
| `coapplicant_name` (critical) | 2 of 2 (100%) | 2 of 2 (100%) | 2 of 2 (100%) |
| `coapplicant_relation` | 2 of 2 (100%) | 2 of 2 (100%) | 2 of 2 (100%) |
| `coapplicant_employment` | 2 of 2 (100%) | 2 of 2 (100%) | 2 of 2 (100%) |
| `coapplicant_income_monthly_paise` (critical) | 5 of 5 (100%) | 3 of 5 (60%) | 3 of 5 (60%) |
| `coapplicant_obligations_monthly_paise` (critical) | 2 of 2 (100%) | 2 of 2 (100%) | 2 of 2 (100%) |

- Time per call: median 493 ms, p95 1054 ms, over 45 calls that did not wait for a rate limit.
- Intent recognised: 86 of 93 turns.
- Values saved from a turn that did not hold them: 1; en-17 `course_duration_months`.
- Calls that failed twice: 0.
