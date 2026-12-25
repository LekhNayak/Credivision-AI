/**
 * Journey 9 of SDD 16.2, against the real Fabric network. It needs `make fabric-up`,
 * `make fabric-deploy`, and the API and worker running with LEDGER_BACKEND=fabric. It starts and
 * stops the ledger service itself, so don't start that. Run it with: E2E_FABRIC=1 pnpm e2e ledger
 */
import { type ChildProcess, execFileSync, spawn } from "node:child_process";
import path from "node:path";
import { apply, claim, expect, F1, passAudit, passCall, startCall, t, test, waitForStep } from "./people";

const SERVICE = path.resolve(import.meta.dirname, "../../../ledger-service");
const url = process.env.LEDGER_SERVICE_URL ?? "http://127.0.0.1:8200";
const answers = async () => (await fetch(`${url}/health`).catch(() => null))?.ok ?? false;

test.skip(!process.env.E2E_FABRIC, "Needs the Fabric network. Set E2E_FABRIC=1");
test.setTimeout(420_000);

test("journey 9: the journey goes on without the ledger, and events are anchored after recovery", async ({
  browser,
  desks,
}) => {
  expect(await answers(), "Stop the ledger service first. This test starts it.").toBe(false);
  const applied = await apply(browser, desks.admin, F1);
  await waitForStep(applied.page, t.next.KYC.title);
  const officer = await desks.officer.newPage();
  await claim(officer, applied.id);
  await startCall(officer, applied);
  await passCall(officer);
  const auditor = await desks.auditor.newPage();
  await passAudit(auditor, applied.id); // LED-04: the core journey needs no ledger
  await applied.page.goto("/apply/offer");
  await expect(applied.page.getByText("₹5,00,000", { exact: true }).first()).toBeVisible();
  await expect(auditor.getByText("Pending", { exact: true }).first()).toBeVisible();
  await expect(auditor.getByText(/^0 of \d+ events are on the ledger\.$/)).toBeVisible();

  const service: ChildProcess = spawn(process.execPath, ["src/main.ts"], { cwd: SERVICE });
  try {
    await expect.poll(answers, { timeout: 30_000 }).toBe(true);
    // Retries back off after an outage, and each event takes about two seconds.
    await expect(async () => {
      await auditor.reload();
      await expect(auditor.getByText("Verified", { exact: true })).toBeVisible({ timeout: 5_000 });
    }).toPass({ timeout: 300_000, intervals: [5_000] });
    await expect(auditor.getByText("Built-in fake ledger")).toHaveCount(0);
  } finally {
    if (process.platform === "win32") {
      execFileSync("taskkill", ["/PID", String(service.pid), "/T", "/F"], { stdio: "ignore" });
    } else service.kill();
  }
});
