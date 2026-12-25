# Handoffs

Requests between tasks, notices about contract changes, and theme conflicts. Newest at the bottom.

## Theme conflicts with accessibility (THM-05)

`THEME.md` wins on style. WCAG 2.2 AA wins where they clash. Contrast was calculated, not judged by eye.

| `THEME.md` value | Problem | What the tokens use |
|---|---|---|
| Input borders `#E5E7EB` | 1.24:1 on white. Form controls need 3:1 | `#868E9C`, 3.3:1 |
| Focus border `#99A1AF`, or a 25 to 35% ink ring | 2.6:1 and 2.1:1. Focus needs 3:1 | A solid ink outline, 15.3:1 |
| Field labels in `#99A1AF` | 2.6:1. Labels carry meaning and need 4.5:1 | `#6A7282`, 4.8:1 |
| Muted text on the `#EAEAEA` hover fill in `#6A7282` | 4.0:1 | `#4A5565`, 6.3:1 |
| Labels at 11 px and badges at 10 px | Hard to read, above all in Devanagari | 12 px minimum on applicant screens |
| Hover scale and slow motion | No reduced-motion handling in the reference | All motion stops under `prefers-reduced-motion` |

`THEME.md` defines no monospace font. The SDD requires a `font-mono` token, so it uses the system stack, for hashes only.

## Provider change (SC-11) → T1-B, T1-D

Claude and Sarvam are out. Groq and Gnani are in. Use `app/providers/groq.py` for every Groq call: `complete_json(api_key, model, messages, OutputModel)` raises `LLMError` on any failure.
