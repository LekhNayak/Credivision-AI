# T1-A: Applicant web

Branch `phase-4-applicant-web`, 2026-12-26. Results are copied from real runs on Windows 11.

## Requirement IDs with passing tests

| Area | IDs |
|---|---|
| Entry and consent | ENT-02, ENT-03, ENT-04, CON-01 to CON-05, LOC-01, LOC-02, COA-01 |
| Interview screens | INT-07, INT-09, INT-13, INT-14, VOI-05, VOI-06, VOI-08, VOI-09 |
| Confirmation and documents | CNF-01 to CNF-03, DOC-01, DOC-04, FAC-05, FAC-06, SC-08 |
| KYC, applicant side | KYC-02, KYC-08 |
| Offer | OFR-01, OFR-02, OFR-03, OFR-08, OFR-09. The PDF link is there, and T1-C tests the PDF |
| Interface | UX-01 to UX-08, THM-01, THM-02, MOC-01, D-12 in the forms |

These are the web side only. The server side of each requirement belongs to the other cards.
The interview screens also say that the applicant talks to an AI and can ask for a person (INT-01), but no test here names that.

## Commands and results

| Command, in `apps/web` | Result |
|---|---|
| `pnpm lint`, `pnpm typecheck`, `pnpm build` | Pass |
| `pnpm test` | 172 passed |
| `pnpm build && pnpm e2e:applicant` | 57 passed in 7.5 min, one worker, Chromium at 360 px |

The browser tests cover both journeys in English, Hindi and Marathi. They also cover each optional consent refused, resume, lost connection, every reject code, the decline, the lower offer, the loading, error and offline states of every screen, and the main journey by keyboard alone. axe (WCAG 2.0 to 2.2, A and AA) and a check for sideways scrolling run on every screen.

Screenshots were looked at in English for every screen, and in Hindi and Marathi for a selection. `SHOTS_DIR=<folder> pnpm e2e:applicant` makes them again.

## Bugs that only the browser showed, now fixed

- Selfie frames were encoded one after another. On a busy machine that took more than five seconds. They are now taken first and encoded together.
- The sticky demo notice covered the focused control when tabbing backwards.
- A call that never connected was reported as "cut off", and an officer's call then couldn't be tried again.

## UNVERIFIED

| Item | Needs |
|---|---|
| The screens against the real API | T2. Everything here ran on typed mocks |
| A real LiveKit call: sound, captions, reconnecting, a language switch in a call | A LiveKit server and the voice worker. The call logic is tested with a fake room, and one browser test covers a server that can't be reached |
| A real phone camera, Safari and Firefox | Devices. The tests used Chromium's fake camera |
| Screen readers | A person with NVDA or TalkBack. axe and focus tests don't replace that |
| Hindi and Marathi wording, above all the consent text | A native speaker's review |

## How it works

- `components/applicant/application.tsx` loads the application once, keeps the person on the page of `next_step`, and shows the loading, error, offline and demo notices for all pages.
- Steps replace each other in the browser history, so Back leaves the application instead of opening a finished step.
- The text under `purpose` in `messages/*.json` is consent version `2026-12-26`. Change `CONSENT_TEXT_VERSION` in `consent.tsx` and `TEXT_VERSION` in the API whenever that wording changes.
- An answer that isn't sent yet stays in `sessionStorage` until it is accepted or the tab closes.

## Changes to shared files

| File | Change |
|---|---|
| `components/ui/states.tsx` | Loading text is centred when it wraps |
| `styles/globals.css` | `scroll-padding-top`, so the demo notice never covers the focus |
| `playwright.config.ts`, `package.json` | `pnpm e2e` skips the applicant tests, which have their own server: `pnpm e2e:applicant` |

## Gaps

What the API doesn't provide is listed in `docs/handoffs.md`, section "Applicant web (T1-A)".
