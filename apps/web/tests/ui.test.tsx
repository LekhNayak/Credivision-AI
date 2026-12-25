import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { NextIntlClientProvider } from "next-intl";
import { describe, expect, it, vi } from "vitest";
import CrashPage from "@/app/error";
import { ApplicantShell } from "@/components/shell/applicant-shell";
import { StaffShell } from "@/components/shell/staff-shell";
import { Button } from "@/components/ui/button";
import { Checkbox, TextField } from "@/components/ui/field";
import { Alert, Badge } from "@/components/ui/status";
import hi from "@/messages/hi.json";

vi.mock("next/navigation", () => ({ usePathname: () => "/staff/queue" }));

describe("UX-07: the demo notice is on every screen", () => {
  const notice = "Demo: use fictional data only";

  it("frames every applicant page", () => {
    render(
      <ApplicantShell notice={notice} skipLabel="Skip">
        page
      </ApplicantShell>,
    );
    expect(screen.getByText(notice)).toBeVisible();
  });

  it("UX-02: stays on a crash page, which offers another try", async () => {
    const reset = vi.fn();
    render(
      <NextIntlClientProvider locale="hi" messages={hi} timeZone="Asia/Kolkata">
        <CrashPage reset={reset} />
      </NextIntlClientProvider>,
    );
    expect(screen.getByText(hi.common.demoNotice)).toBeVisible();
    expect(screen.getByRole("alert")).toHaveTextContent(hi.crash.title);
    await userEvent.click(screen.getByRole("button", { name: hi.common.retry }));
    expect(reset).toHaveBeenCalledOnce();
  });

  it("frames every staff page", () => {
    render(
      <StaffShell nav={[]} user={{ name: "A", role: "Officer" }} onSignOut={vi.fn()} breadcrumb={[]}>
        page
      </StaffShell>,
    );
    expect(screen.getByText(notice)).toBeVisible();
  });
});

describe("UX-03: shared controls are accessible", () => {
  it("links the label, help and error to the input", () => {
    render(<TextField label="Phone" help="10 digits" error="Enter 10 digits" />);
    const input = screen.getByLabelText("Phone");
    expect(input).toBeInvalid();
    expect(input).toHaveAccessibleDescription("10 digits Enter 10 digits");
  });

  it("a loading button keeps its label and ignores a second press", async () => {
    const press = vi.fn();
    render(
      <Button loading onClick={press}>
        Save
      </Button>,
    );
    const button = screen.getByRole("button", { name: "Save" });
    await userEvent.click(button);
    expect(button).toHaveAttribute("aria-busy", "true");
    expect(press).not.toHaveBeenCalled();
  });

  it("CON-02: a checkbox is never ticked by default", () => {
    render(<Checkbox label="I agree">Why we ask</Checkbox>);
    expect(screen.getByRole("checkbox", { name: "I agree" })).not.toBeChecked();
  });

  it("UX-06: status always has words and announces problems", () => {
    render(
      <>
        <Badge tone="danger">Rejected</Badge>
        <Alert tone="danger" title="Upload failed" />
      </>,
    );
    expect(screen.getByText("Rejected")).toBeVisible();
    expect(screen.getByRole("alert")).toHaveTextContent("Upload failed");
  });
});
