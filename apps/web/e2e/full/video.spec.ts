/**
 * A KYC call through a real LiveKit room, with a real recording (KYC-01, KYC-04, KYC-07, VOI-01).
 * It needs LIVEKIT_URL, LIVEKIT_API_KEY and LIVEKIT_API_SECRET in .env, `make video-up`, and the
 * API restarted. Run it with: E2E_LIVEKIT=1 pnpm e2e video
 */
import { createHash } from "node:crypto";
import { readFileSync } from "node:fs";
import { apply, claim, expect, F1, passAudit, python, startCall, t, test, waitForStep } from "./people";

test.skip(!process.env.E2E_LIVEKIT, "Needs a LiveKit server and recorder. Set E2E_LIVEKIT=1");
test.setTimeout(300_000);

test("KYC-07: a real call is seen, captured, recorded, hashed and audited", async ({
  browser,
  desks,
}) => {
  const applied = await apply(browser, desks.admin, F1);
  await waitForStep(applied.page, t.next.KYC.title);
  const officer = await desks.officer.newPage();
  await claim(officer, applied.id);
  await startCall(officer, applied);
  await expect(officer.getByText("Simulated call")).toHaveCount(0);
  await expect(officer.getByText("Recording", { exact: true })).toBeVisible();

  // The officer sees the applicant's camera and takes both pictures from it.
  const live = officer.getByLabel("Applicant's live video");
  await expect
    .poll(() => live.evaluate((video: HTMLVideoElement) => video.videoWidth), { timeout: 30_000 })
    .toBeGreaterThan(0);
  const capture = officer.getByRole("button", { name: "Capture from video" });
  await capture.first().click();
  await expect(officer.getByText("Captured", { exact: true })).toHaveCount(1);
  await capture.last().click();
  await expect(officer.getByText("Captured", { exact: true })).toHaveCount(2);
  // The recorder needs a while to start, and the officer's page says when it has.
  await expect(officer.getByText("The recording hasn't started yet.")).toHaveCount(0, {
    timeout: 90_000,
  });
  await officer.waitForTimeout(6_000); // a few seconds of call to record
  for (const box of await officer.getByRole("checkbox").all()) await box.check();
  await officer.getByRole("button", { name: "Pass KYC" }).click();
  await expect(officer.getByText("The case is waiting for the auditor.")).toBeVisible();

  // LiveKit finishes the file, and its signed webhook stores the hash.
  const stored = () =>
    python(
      `import sys; from sqlalchemy import text; from app.core.config import get_settings; from app.core.db import engine
with engine().connect() as c:
    key, sha = c.execute(text("SELECT recording_key, recording_sha256 FROM kyc_sessions WHERE application_id = :i"), {"i": sys.argv[1]}).one()
print(get_settings().storage_local_path / key, sha, sep="|")`,
      applied.id,
    )
      .trim()
      .split("|");
  await expect.poll(() => stored()[1], { timeout: 60_000 }).toMatch(/^[0-9a-f]{64}$/);
  const [file, sha] = stored();
  const bytes = readFileSync(file!);
  expect(file).toMatch(/\.mp4$/);
  expect(bytes.subarray(4, 8).toString()).toBe("ftyp"); // an MP4 file
  expect(createHash("sha256").update(bytes).digest("hex")).toBe(sha);

  const auditor = await desks.auditor.newPage();
  await auditor.goto(`/staff/audit/${applied.id}`);
  await auditor.getByRole("button", { name: "Play recording" }).click();
  const player = auditor.getByLabel("KYC call recording");
  await expect
    .poll(() => player.evaluate((video: HTMLVideoElement) => video.duration), { timeout: 20_000 })
    .toBeGreaterThan(3);
  await passAudit(auditor, applied.id);
});
