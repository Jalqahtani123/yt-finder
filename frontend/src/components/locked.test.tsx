import { fireEvent, render, screen } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import { Locked } from "../lib/locked";
import { MoreMenu } from "./MoreMenu";
import { Popover } from "./Popover";
import { Button, IconButton, Input, Select, Switch, Textarea } from "./ui";

it("switches every control off and lets it say why", () => {
  const act = vi.fn();
  render(
    <Locked value="View-only account">
      <form onSubmit={act}>
        <Button type="submit" onClick={act}>Approve</Button>
        <IconButton label="Delete" onClick={act}>x</IconButton>
        <Switch checked={false} label="On" onChange={act} />
        <MoreMenu label="Skip" items={[{ id: "a", label: "Later", run: act }]} />
        <Popover label="Tag" button="Tag">{() => "inside"}</Popover>
      </form>
      <Input aria-label="words" />
      <Textarea aria-label="more" />
      <Select aria-label="choice" />
    </Locked>,
  );
  for (const control of [...screen.getAllByRole("button"), screen.getByRole("switch")]) {
    expect(control.getAttribute("aria-disabled")).toBe("true");
    expect(control.title).toBe("View-only account");
    fireEvent.click(control);
  }
  expect(act).not.toHaveBeenCalled();
  expect(screen.queryByRole("dialog")).toBeNull();
  for (const name of ["words", "more", "choice"]) expect(screen.getByLabelText<HTMLInputElement>(name).disabled).toBe(true);
});

it("changes nothing for whoever has the role", () => {
  const act = vi.fn();
  render(<Button onClick={act}>Approve</Button>);
  fireEvent.click(screen.getByRole("button"));
  expect(act).toHaveBeenCalledOnce();
  expect(screen.getByRole("button").getAttribute("aria-disabled")).toBeNull();
});
