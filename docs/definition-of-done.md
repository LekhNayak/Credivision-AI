# Definition of done (SDD section 18)

Checked on 2026-12-26, on Windows 11, at the end of Phase 8, and updated on 2026-12-29 and 2026-12-31. `PASSED` means it was run and the result was seen. `UNVERIFIED` means nobody has run it yet.

| # | Item | Status | Evidence |
|---|---|---|---|
| 1 | All MUST requirements have passing tests or a recorded manual check | **PASSED, with parts UNVERIFIED** | 118 of 122 requirement IDs are named in a test. The other four are checks: THM-03 no longer applies, THM-04 is enforced by the token tests, THM-05 is recorded in `handoffs.md`, SEC-10 is in `security-review.md`. VOI-02 to VOI-08 passed with stand-ins for real speech, and FAC-04 has no calibration yet |
| 2 | All ten end-to-end journeys pass | **PASSED** | Nine from a clean clone, on the built-in fakes. Journey 9 on the real Fabric network. All ten passed again on 2026-12-29, and the nine without Fabric on 2026-12-31 after the new layout |
| 3 | A clean clone starts using the README | **PASSED** | Fresh clone and empty database: install 24 s, `pnpm setup:all` 62 s including the install, then `pnpm dev`. Windows only |
| 4 | The suite runs without external keys | **PASSED** | In that clone, with no keys: 1,816 API, 200 web, 59 voice agent, 16 ledger service and the Go chaincode tests. Real keys in `.env` are ignored by the tests |
| 5 | One real voice interview in each language | **PARTLY** | Real LiveKit, Gnani and Groq in all three. English and Hindi were spoken by a person. In Hindi the name was saved wrongly, and the course and college had to be typed; the causes are fixed, but no person has repeated the interview. Marathi was spoken by a computer voice: all 13 answers were right the first time, and interrupting the assistant and rejecting an amount both worked. A clear computer voice is easier than a person in a noisy room |
| 6 | Both Fabric organisations endorse records and tampering is detected | **PASSED** | Both endorsements read back from a committed transaction. Records with only one were rejected. Tampering was detected against the real ledger (`progress/T1-E.md`). 28 tests ran on the real network with the final code |
| 7 | No LLM output can directly change state, terms or verdicts | **PASSED** | The decision engine takes only confirmed answers and check results. Python confirms every number in the applicant's own words. 371 false values from a pretend-fooled model were tried and none was saved. A model can end or hand over an interview, as INT-09 asks |
| 8 | No real personal data, secrets or raw sensitive logs in the repo | **PASSED** | `gitleaks` found nothing in the whole history. PANs that could be real are refused. Crash logs hold only the error type and place |
| 9 | `THEME.md` is applied through tokens only | **PASSED** | `tests/theme.test.ts` fails on raw colours, fonts, shadows or radii in any component |
| 10 | Applicant screens pass keyboard, contrast and 360 px checks | **PASSED** | 61 browser tests at 360 px, with axe on every main step and a keyboard-only journey, in Chromium. Of all 82 screen tests, Firefox passes 81 (the other assumes that Tab wraps around the page) and Playwright's WebKit passes 72 (the other 10 need a camera, which it lacks on Windows) |
| 11 | Evaluation results are reported honestly, with sample sizes | **PASSED** | `eval/interview/results/report.md`. The accuracy target itself is **not met**, see below |
| 12 | Simulated services are labelled | **PASSED** | The owner removed the general demo notice (SC-17). Simulated results, calls, recordings, ledger and disbursal are labelled |

## Success measures (SDD 1.7)

| Measure | Target | Result |
|---|---|---|
| Critical-field extraction accuracy | 95% | **Met in English and Hindi, FAILED in Marathi.** Qwen on 2026-12-29: English 26 of 26, Hindi 25 of 25, Marathi 21 of 25 (84%). Every miss was asked again, and no wrong critical value was saved. The number rule changed after that run (SC-18). On the saved answers it gives Marathi 24 of 25 (96%), but the model has not been run again |
| Unconfirmed fields reaching a decision | 0 | 0, tested (CNF-04) |
| Decision fixture accuracy | 100% | 100%, to the paisa |
| Voice reply delay, p95 | 2.5 s | **FAILED.** Typical and slowest: English 2.3 s and 3.2 s, Hindi 2.7 s and 3.7 s, Marathi 3.5 s and 6.2 s. Everything ran on one laptop, and the Marathi run also had the test browser on it. Without any AI call the replies still took 2.4 to 4.1 s |
| Tampered audit events detected | 100% | 100% of the edits tried |
| Full demo journey | No manual database edits | Yes |

## Still open

1. **A person speaking Marathi,** and a repeat of the Hindi interview after its fixes.
2. **Hindi and Marathi wording**, above all the consent text, read by native speakers.
3. **Face and liveness thresholds.** They need the owner's camera and consent (`eval/vision/README.md`).
4. **A real video call on the new layout.** The call screens were rearranged on 2026-12-31. They ran with simulated calls and with a stand-in for LiveKit, not in a real room.
5. **A new Marathi accuracy run, and the reply delay.** SC-18 should fix three of the four Marathi misses. Only a new run on Groq can show it.
6. **Holidays for 2028,** once the government publishes them. The 2027 list is in the policy file.
7. **Never run:** macOS, Linux, the CI workflow, S3 storage, real Safari and phones, and screen readers.
8. **RBI's 2024 circular, Annex B.** The same example in RBI's 2025 draft gives the same APR.
