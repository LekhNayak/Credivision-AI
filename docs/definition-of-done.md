# Definition of done (SDD section 18)

Checked on 2026-12-26, on Windows 11, at the end of Phase 8. `PASSED` means it was run and the result was seen. `UNVERIFIED` means nobody has run it yet.

| # | Item | Status | Evidence |
|---|---|---|---|
| 1 | All MUST requirements have passing tests or a recorded manual check | **PASSED, with parts UNVERIFIED** | 118 of 122 requirement IDs are named in a test. The other four are checks: THM-03 no longer applies, THM-04 is enforced by the token tests, THM-05 is recorded in `handoffs.md`, SEC-10 is in `security-review.md`. VOI-02 to VOI-08 passed with stand-ins for real speech, and FAC-04 has no calibration yet |
| 2 | All ten end-to-end journeys pass | **PASSED** | Nine from a clean clone, on the built-in fakes. Journey 9 on the real Fabric network |
| 3 | A clean clone starts using the README | **PASSED** | Fresh clone and empty database: install 24 s, `pnpm setup:all` 62 s including the install, then `pnpm dev`. Windows only |
| 4 | The suite runs without external keys | **PASSED** | In that clone, with no keys: 1,816 API, 200 web, 59 voice agent, 16 ledger service and the Go chaincode tests. Real keys in `.env` are ignored by the tests |
| 5 | One real voice interview in each language | **UNVERIFIED** | Needs a person, a microphone and approval for Gnani use. Checked so far: Gnani spoke and understood one sentence in each language, and the agent joined a local LiveKit room and held a conversation with a stand-in for Gnani |
| 6 | Both Fabric organisations endorse records and tampering is detected | **PASSED** | Both endorsements read back from a committed transaction. Records with only one were rejected. Tampering was detected against the real ledger (`progress/T1-E.md`). 28 tests ran on the real network with the final code |
| 7 | No LLM output can directly change state, terms or verdicts | **PASSED** | The decision engine takes only confirmed answers and check results. Python confirms every number in the applicant's own words. 371 false values from a pretend-fooled model were tried and none was saved. A model can end or hand over an interview, as INT-09 asks |
| 8 | No real personal data, secrets or raw sensitive logs in the repo | **PASSED** | `gitleaks` found nothing in the whole history. PANs that could be real are refused. Crash logs hold only the error type and place |
| 9 | `THEME.md` is applied through tokens only | **PASSED** | `tests/theme.test.ts` fails on raw colours, fonts, shadows or radii in any component |
| 10 | Applicant screens pass keyboard, contrast and 360 px checks | **PASSED** | 57 browser tests at 360 px, with axe on every main step and a keyboard-only journey. Chromium only |
| 11 | Evaluation results are reported honestly, with sample sizes | **PASSED** | `eval/interview/results/report.md`. The accuracy target itself is **not met**, see below |
| 12 | Simulated services and demo-only status are visible | **PASSED** | The demo notice is on every page, and simulated results, calls, recordings, ledger and disbursal are labelled |

## Success measures (SDD 1.7)

| Measure | Target | Result |
|---|---|---|
| Critical-field extraction accuracy | 95% | **FAILED in two of three languages.** Qwen: English 22 of 23 (96%), Hindi 20 of 23 (87%), Marathi 19 of 23 (83%). Every miss was asked again, and no wrong critical value was saved |
| Unconfirmed fields reaching a decision | 0 | 0, tested (CNF-04) |
| Decision fixture accuracy | 100% | 100%, to the paisa |
| Voice reply delay, p95 | 2.5 s | **UNVERIFIED** as a whole. Measured parts: speech to text 0.5 to 0.8 s, extraction 0.5 s (p95 1.1 s), first sound 0.5 to 1.1 s |
| Tampered audit events detected | 100% | 100% of the edits tried |
| Full demo journey | No manual database edits | Yes |

## Still open

1. **A real spoken interview** in English, Hindi and Marathi.
2. **Hindi and Marathi wording**, above all the consent text, read by native speakers.
3. **Face and liveness thresholds.** They need the owner's camera and consent (`eval/vision/README.md`).
4. **Hidden instructions in a document:** the live check stopped at Groq's daily limit. The rules against it are tested.
5. **Extraction accuracy in Hindi and Marathi.** The runner now records what the model returned for each miss.
6. **Movable holidays** in the policy file, from an official list.
7. **Never run:** macOS, Linux, the CI workflow, S3 storage, Safari, Firefox and screen readers.
8. **RBI's 2024 circular, Annex B.** The same example in RBI's 2025 draft gives the same APR.
