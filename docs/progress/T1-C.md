# T1-C: Decision and offer (2026-12-26)

**Requirement IDs with passing tests:** DEC-01 to DEC-05, OFR-01 to OFR-06, OFR-08, UX-05 and UX-08 (server text), sections 3.1 (decision and offer states), 10.2 to 10.7 and 14.3 (no amounts or names in audit payloads). OFR-07: the window is configurable, at least one day, and the default is three. OFR-09: the API and the PDF say "simulated". The web wording belongs to T1-A.

**Gate**

| Check | Result |
|---|---|
| Fixtures F1 to F4 | Match to the paisa |
| Scores 649, 650, 699, 700, 749, 750 | Pass |
| KFS PDF and cooling-off tests | Pass |

**Commands and results** (Windows 11, no API keys)

| Command | Result |
|---|---|
| `uv run ruff check app tests` and `ruff format --check app tests` | Exit 0 |
| `uv run mypy app` | Exit 0, 64 files |
| `uv run pytest -n 2` | 822 passed in 131 s, 203 of them from this task |
| Eight deliberate bugs, one at a time (lock removed, `>` for `>=`, skipped acknowledgement, and so on) | Each one made a test fail |

**Looked at by eye:** page 1 in Hindi and Marathi and the schedule pages, rendered to PNG. The first render showed broken Devanagari on lines that start with "APR". This is fixed and has a test.

## APR against RBI's illustration (section 10.6)

The method reproduces RBI's published example: ₹20,000, 24 months, 15% fixed, ₹400 charges, ₹19,600 net, instalment ₹969.73, interest ₹3,274, **APR 17.07%**.

- **Source:** RBI's draft NBFC Responsible Business Conduct Directions, 2025 (`rbi.org.in/scripts/BS_ViewREwiseDraftDirections.aspx?id=228`), which reprint the example. `UNVERIFIED`: Annex B of the 2024 circular itself. Its PDF is behind a CAPTCHA and was not opened.
- **Conventions:** RBI's 17.07% uses the exact instalment of ₹969.73. With the rounded ₹970 shown in RBI's schedule, the result is 17.10%. RBI's row is labelled "effective annualized", but the figure is 12 times the monthly rate, as in this project. The compounded rate would be 18.47%.
- One matching example is not proof of compliance. The app makes no such claim (section 14.4).

## Choices where the SDD left room

1. **Any PAN or document check that is not `OK`** refers the case, including "unavailable" and "not run".
2. **A bureau or income value counts only if its own check is `OK`.** Without a bureau record there is nothing to compare, so `OBLIGATION_MISMATCH` does not apply.
3. **Below 650** the 14.00% rate is used only to see whether `OFFER_BELOW_MIN` applies too. A declined case has no terms.
4. **Working days** are Monday to Friday without the policy's holidays. The list holds only fixed-date holidays for 2026 to 2028. Movable ones must be added from an official list.
5. **An offer and a cooling-off window end** at 23:59:59 India time on their last day. Cooling-off counts calendar days.
6. **Days used** are calendar dates in India. The day of disbursal counts and the day of exit does not. Leaving on the same day costs only the principal. F1 after one day: ₹5,00,157.81.
7. **`OFFER_ROUNDED_DOWN`** is a fourth reason for a lower offer. A request of ₹3,33,333 becomes ₹3,33,000.
8. **The PDF follows the applicant's current language.** The stored statement keeps the language it was issued in.
9. **The loan row** is created by the worker together with `DISBURSED`, so an accepted offer shows `loan: null` for about two seconds.

## Gaps

- `UNVERIFIED`: a native Hindi and a native Marathi speaker should read `reasons.yaml` and `kfs_labels.yaml`.
- `decide` was tested with check results made by the tests, because `run_checks` belongs to T1-D.
- A PDF takes 2 to 3 seconds to create.
