import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { NextIntlClientProvider } from "next-intl";
import { describe, expect, it, vi } from "vitest";
import CrashPage from "@/app/error";
import { Journey } from "@/components/applicant/journey";
import { Button } from "@/components/ui/button";
import { Checkbox, TextField } from "@/components/ui/field";
import { Alert, Badge } from "@/components/ui/status";
import en from "@/messages/en.json";
import hi from "@/messages/hi.json";

describe("UX-02: a crash", () => {
  it("shows a page that offers another try", async () => {
    const reset = vi.fn();
    render(
      <NextIntlClientProvider locale="hi" messages={hi} timeZone="Asia/Kolkata">
        <CrashPage reset={reset} />
      </NextIntlClientProvider>,
    );
    expect(screen.getByRole("alert")).toHaveTextContent(hi.crash.title);
    await userEvent.click(screen.getByRole("button", { name: hi.common.retry }));
    expect(reset).toHaveBeenCalledOnce();
  });
});

describe("UX-03: shared controls are accessible", () => {
  it("links the label, help and error to the input", () => {
    render(<TextField label="Phone" help="10 digits" error="Enter 10 digits" />);
    const input = screen.getByLabelText("Phone");
    expect(input).toBeInvalid();
    expect(input).toHaveAccessibleDescription("10 digits Enter 10 digits");
  });

  it("a button can start loading after the browser has translated its label", () => {
    const { rerender } = render(<Button>Save</Button>);
    const button = screen.getByRole("button");
    const label = document.createTreeWalker(button, NodeFilter.SHOW_TEXT).nextNode() as Text;
    const font = document.createElement("font"); // what Chrome's translator puts in place of text
    label.replaceWith(font);
    font.append("Guardar");
    rerender(<Button loading>Save</Button>);
    expect(button.querySelector("svg")).toBeInTheDocument();
    expect(button).toHaveTextContent("Guardar");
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

describe("the journey beside every page", () => {
  const show = (...done: boolean[]) =>
    render(
      <NextIntlClientProvider locale="en" messages={en} timeZone="Asia/Kolkata">
        <Journey full={false} steps={done.map((d, i) => ({ label: `Step ${"ABC"[i]}`, done: d }))} />
      </NextIntlClientProvider>,
    );

  it.each([
    ["nothing is done", [false, false, false], 1],
    ["a later task was done first", [true, false, true], 2],
    ["everything is done", [true, true, true], 3],
  ])("marks one step when %s", (_name, done, now) => {
    show(...done);
    const current = screen.getAllByRole("listitem").filter((li) => li.hasAttribute("aria-current"));
    expect(current).toHaveLength(1);
    expect(current[0]).toHaveTextContent(`Step ${"ABC"[now - 1]}Now`);
    expect(screen.getByText(`Step ${now} of 3`)).toBeInTheDocument();
  });
});
