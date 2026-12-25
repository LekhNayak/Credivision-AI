# T1-D: Verification

Branch `phase-2-verification`, 2026-12-26. Results are copied from real runs on Windows 11.

## Requirement IDs with passing tests

| Area | IDs |
|---|---|
| Confirmation | CNF-01 to CNF-05 |
| Documents | DOC-01 to DOC-07, SC-08 (a PAN that could be real is dropped) |
| Face and liveness | FAC-01 to FAC-06, CON-03 (no face consent, no model) |
| Providers | MOC-01 to MOC-04, COA-01, CON-05, SC-07 (income link) |
| Security | SEC-01, SEC-03 (extracted PAN), SEC-04, SEC-06 (uploads), SEC-09, upload attacks, prompt text in documents |
| Evaluation | Section 16.4 arithmetic only. The evaluation itself has not been run |

DEC-04 is covered from this side: `CheckResults` has no face data, and face results don't change it.

## Commands and results

| Command | Result |
|---|---|
| `uv run ruff check app tests`, `ruff format --check` | Pass |
| `uv run mypy app` | Pass, 70 files |
| `uv run pytest -n 2`, full suite | 885 passed in 305 s, on a machine other agents were using. 255 of them are new in this task |
| Streaming 300 MB at a running server | 413, and server memory stayed at 136 to 137 MB |

### Real face models: ran once, outside the repo

`uv` installed InsightFace 2.2, ONNX Runtime 1.32.0 and uniface 4.7.0 from wheels, with no compiler. The weights are about 290 MB (`buffalo_l`, RetinaFace, MiniFASNet V2). The adapters in `app/providers/vision.py` ran on the CPU with NASA's public-domain astronaut portrait and drawn cartoons:

| Input | Result |
|---|---|
| The portrait against itself: cropped, flipped and darkened, or pasted on a specimen card | `MATCH`, 0.95 to 0.99, about 2 s each |
| Two faces, no face, or a cartoon as the selfie | `MULTIPLE_FACES`, `NO_FACE`, `NO_FACE` |
| Portrait against a card with a cartoon face | `REVIEW` |
| Liveness: the portrait file | 0.91, `LIKELY_LIVE`. It is a file, not a live person, so this is not a correct answer |
| Liveness: the same portrait on a specimen card | 0.0009, `LIKELY_SPOOF` |

This shows that the adapters work. It says nothing about accuracy: it is one person and one photo.

## UNVERIFIED, and what the owner must supply

| Item | Needs |
|---|---|
| Groq document reading | Three paid requests with `GROQ_API_KEY`. The owner approved them, and the lead runs them after the merge. In `apps/api`: `uv run python ../../eval/vision/read_documents.py`. Groq documents strict JSON output for this model, and images for this model, but shows no example with both |
| Face and liveness accuracy | A camera, consent, and captures as described in `eval/vision/README.md`. Until then every threshold is labelled uncalibrated |
| Blur and light limits on real webcams | The same captures. Today's limits were measured on drawn documents and one photo |
| The vision extra in the main environment | `uv sync --extra vision`, then `FACE_BACKEND=insightface` and `LIVENESS_BACKEND=minifasnet`. The first start downloads the weights. InsightFace's weights are for non-commercial research only |

## Fictional documents for the demo and the journeys

```sh
cd apps/api
# The applicant: PAN card, selfie stand-in and admission letter
uv run python -m app.verification.synthetic --name "Asha Rao" --dob 2004-05-14 --pan ABCZE1234F \
  --institution "Sahyadri Institute of Technology" --course "M.Tech Computer Science" \
  --fee 800000 --out ../../.data/demo/applicant
# The co-applicant: only the PAN card is needed
uv run python -m app.verification.synthetic --name "Ravi Rao" --dob 1972-03-09 --pan ABCZR5678K \
  --out ../../.data/demo/coapplicant
```

- From Python: `synthetic.pan_card(...)`, `admission_letter(...)` and `selfie()` return bytes.
- For a clean match, use the same name, date of birth, institution, course and fee as the confirmed answers, and the same PAN as the contact form. `--fee` is in rupees.
- The facts are embedded as metadata, and the fake reader looks them up. A screenshot or photo of a file loses them. It is then accepted with empty fields, which sends the case to an officer.
- Names must use Latin letters. The built-in font has no Devanagari.
- With the real face models, the cartoon selfie is rejected with `NO_FACE`. Use a camera for that demo.

## How it behaves

- **What is stored:** images are decoded and drawn again, and PDFs are rebuilt. The SHA-256 is that of the stored file. A rejected file is never stored.
- **Only synthetic files go to Groq.** The reader sends a file only if it carries the generator's metadata, and it never sends the metadata itself. Any other file goes to an officer.
- **Reader or model failures** never block or reject an upload.
- **Retries:** two more attempts, after 0.5 s and 1 s. Then the check is `UNAVAILABLE` and never a mismatch.
- **Officer retry:** all checks run again. Old rows stay.
- **Names:** "A. K. Sharma" and "A K Sharma" match. "A. Sharma" and "Anil Sharma" go to an officer.

## Gaps

- The request body, up to 15 MB, is read before the session is checked. That is how FastAPI handles forms.
- A PDF page is not rendered, so blur is checked only on scans inside a PDF.
- Face match is not tested with a second person.
- `make lint` does not cover `eval/`. Ruff passes there when run by hand.
- This branch was tested before `main` gained T1-C, so nothing here ran against the real decision engine.
- The co-applicant's date of birth is never asked for (section 7.1), so it can't be compared.
