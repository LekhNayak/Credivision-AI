# Security review

Date: 2026-12-26. Scope: the whole repository at the end of Phase 7. It was done by the build itself, not by an outside tester. v1 runs on one machine with fictional data (OD-06).

## Requirements

| ID | Status | Evidence |
|---|---|---|
| SEC-01 role and ownership checks | Pass | `test_staff.py` tries every staff route with every wrong role and with no session. `test_verification.py`, `test_documents.py` and `test_interview.py` try another person's records |
| SEC-02 passwords, sessions, CSRF | Pass | Argon2id. Signed, Secure, HTTP-only cookies. Sign-out ends copied sessions (`test_platform.py`) |
| SEC-03 field encryption | Pass | AES-256-GCM, bound to the field name. A raw database read shows no contact data. TLS is not set up, because v1 is local only |
| SEC-04 clean logs | Pass after a fix | See finding 1 |
| SEC-05 signed file links | Pass | Five minutes, one file, no storage keys in responses |
| SEC-06 rate limits | Pass after a fix | See finding 2 |
| SEC-07 secrets | Pass | `.env` is ignored by git. A test fails if `.env.example` holds a value |
| SEC-08 internal routes | Pass | Service token needed. The web proxy forwards only `/api/v1`, checked against the running app |
| SEC-09 LLM requests | Pass | Contact details and PANs are removed before a turn is stored or sent. Only files made by the project's generator go to the document model |
| SEC-10 scans | Pass, with one note | See below |

## Findings

1. **Crash logs could hold personal data. Fixed.** The web server printed raw tracebacks beside the cleaned log line, and exception text can hold a phone number or a name. It now prints only the error type and place.
2. **Rate limits could be dodged. Fixed.** The API trusted the `X-Forwarded-For` header, and the web server passes on whatever a client sends. 25 of 25 tries got through with faked addresses. The API now ignores such headers (`--no-proxy-headers`), and 25 of 25 were refused. **Before any deployment** behind a real proxy, let that proxy overwrite the header, and trust only that proxy.
3. **Reveal reasons were free text. Fixed before the build.** They would have put personal data into the permanent audit log (SC-14).
4. **An officer could pass a call after recording consent was withdrawn. Fixed.**

5. **The development web server was open to the local network. Fixed.** It now listens on this machine only.
6. **A failed recording left a case waiting forever. Fixed.** The auditor now sees that there is no recording and can only return the case.

## Scans (SEC-10)

| Scan | Result |
|---|---|
| `pnpm audit` | No known vulnerabilities |
| `pip-audit`, voice agent, 75 packages | No known vulnerabilities |
| `pip-audit`, API, 57 packages | One: Pillow 13.0.0, CVE-2026-137940. No fixed version exists yet |
| `gitleaks`, 69 commits | No leaks |

**Pillow:** the flaw is a crash in `ImageMath` with a crafted TIFF. The app never uses `ImageMath`, and it opens uploads as PNG or JPEG only. Update Pillow when a fix is released.

To repeat the scans:

```bash
pnpm audit
cd apps/api && uv export --no-dev --no-hashes --no-emit-project > req.txt && uvx pip-audit -r req.txt --no-deps --disable-pip
docker run --rm -e GIT_CONFIG_COUNT=1 -e GIT_CONFIG_KEY_0=safe.directory -e GIT_CONFIG_VALUE_0='*' -v "$PWD:/repo:ro" ghcr.io/gitleaks/gitleaks:latest git /repo --log-opts=--all
```

## Known limits

- **No Content Security Policy** on the web pages. React escapes text, and no page renders HTML from users. Add one before any deployment.
- **Up to 15 MB of an upload is read before the session is checked.** Larger bodies are cut off.
- **Digits spoken as words** ("nine eight seven...") are not removed from transcripts. Digits are.
- **Location comes from the browser** and can be faked. The IP country is always unknown locally.
- **One person controls both Fabric organisations** here, so the ledger shows the design, not real independence (SDD 12.1).
- **Prompt injection** was tested in three languages against the engine's rules. The live check of an instruction hidden in a document has not run yet (Groq's daily limit).
