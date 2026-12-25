import { expect, test } from "@playwright/test";
import {
  coapplicantTasks,
  confirmAnswers,
  F1,
  inviteCoapplicant,
  newPerson,
  openAndConsent,
  sendDocuments,
  Staff,
  startChat,
  t,
  talk,
} from "./people";

test("16.2 journey 1, applicant part: F1 in chat, from the link to the officer's queue", async ({
  browser,
}) => {
  const admin = await Staff.signIn("admin@demo.example");
  const created = await admin.post<{ id: string; link: { url: string } }>("/staff/applications", {
    scenario_id: F1.scenario,
  });
  const applicant = await newPerson(browser);
  await openAndConsent(applicant, created.link.url);
  await startChat(applicant);
  await talk(applicant, F1);
  await confirmAnswers(applicant);
  await sendDocuments(applicant, F1);
  const invitation = await inviteCoapplicant(applicant);
  await coapplicantTasks(await newPerson(browser), invitation);

  // The worker runs the checks and the rules, then the case waits for the officer's call.
  await applicant.goto("/apply/status");
  await expect(applicant.getByRole("heading", { name: t.next.KYC.title })).toBeVisible();
});
