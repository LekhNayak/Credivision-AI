import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import { Button } from "@/components/ui/button";
import { Checkbox, TextField } from "@/components/ui/field";
import { Alert, Badge } from "@/components/ui/status";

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
