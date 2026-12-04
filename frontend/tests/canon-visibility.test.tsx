/** @vitest-environment jsdom */
import { VisibilityToggle } from "../src/components/VisibilityToggle";
import { afterEach, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { http, HttpResponse } from "msw";
import { server } from "../src/mocks/server";
import { CanonBrowserPage } from "../src/features/workspace/CanonBrowserPage";
import { ProposalCard } from "../src/features/workspace/ReviewQueuePage";

const proposal = { id: "p1", title: "Hidden passage", category: "Places", confidence: "High" as const, summary: "A hidden passage leads to the keep.", status: "pending" as const };
afterEach(cleanup);

it("defaults approval to private and allows explicit sharing on approval or edit", () => {
  const review = vi.fn();
  render(<ProposalCard proposal={proposal} onReview={review} />);
  const visibility = screen.getByLabelText("Visibility for Hidden passage") as HTMLButtonElement;
  expect(visibility.getAttribute("aria-checked")).toBe("false");
  fireEvent.click(screen.getByRole("button", { name: "Approve" }));
  expect(review).toHaveBeenLastCalledWith("p1", "approve", undefined, "private");
  fireEvent.click(visibility);
  fireEvent.click(screen.getByRole("button", { name: "Edit" }));
  fireEvent.change(screen.getByLabelText("Edited canon summary"), { target: { value: "The keep has a public entrance." } });
  fireEvent.click(screen.getByRole("button", { name: "Save & approve" }));
  expect(review).toHaveBeenLastCalledWith("p1", "edit_approve", "The keep has a public entrance.", "shared");
});

it("lets the owner change canon visibility and preserves the saved value on failure", async () => {
  let fail = false;
  const patches: unknown[] = [];
  server.use(
    http.get("*/v1/campaigns/test/canon-events", () => HttpResponse.json({ data: [{ id: "c1", category: "Places", summary: "A secret", visibility: "private" }] })),
    http.patch("*/v1/campaigns/test/canon-events/c1", async ({ request }) => {
      const body = await request.json(); patches.push(body);
      return fail ? HttpResponse.json({ error: { message: "Unavailable" } }, { status: 503 }) : HttpResponse.json({ data: { id: "c1", visibility: "shared" } });
    }),
  );
  render(<CanonBrowserPage campaignId="test" canManageVisibility />);
  const select = await screen.findByLabelText("Visibility for A secret") as HTMLButtonElement;
  expect(select.getAttribute("aria-checked")).toBe("false");
  fireEvent.click(select);
  await waitFor(() => expect(select.getAttribute("aria-checked")).toBe("true"));
  expect(patches).toEqual([{ visibility: "shared" }]);
  fail = true;
  fireEvent.click(select);
  await screen.findByRole("alert");
  expect(select.getAttribute("aria-checked")).toBe("true");
});

it("does not show visibility controls to players", async () => {
  server.use(http.get("*/v1/campaigns/test/canon-events", () => HttpResponse.json({ data: [] })));
  render(<CanonBrowserPage campaignId="test" />);
  await screen.findByText("No canon has been shared with players yet.");
  expect(screen.queryByRole("switch")).toBeNull();
});

it("supports swiping without toggling twice on the resulting click", () => {
  const change = vi.fn();
  const view = render(<VisibilityToggle label="Test visibility" value="private" onChange={change} />);
  const toggle = screen.getByRole("switch", { name: "Test visibility" });
  fireEvent.pointerDown(toggle, { clientX: 10, pointerId: 1 });
  fireEvent.pointerUp(toggle, { clientX: 60, pointerId: 1 });
  fireEvent.click(toggle, { detail: 1 });
  expect(change).toHaveBeenCalledExactlyOnceWith("shared");
  view.rerender(<VisibilityToggle label="Test visibility" value="shared" onChange={change} />);
  fireEvent.pointerDown(toggle, { clientX: 60, pointerId: 2 });
  fireEvent.pointerUp(toggle, { clientX: 10, pointerId: 2 });
  fireEvent.click(toggle, { detail: 1 });
  expect(change).toHaveBeenLastCalledWith("private");
  expect(change).toHaveBeenCalledTimes(2);
});

it("keeps other canon toggles unchanged and independently usable while saving", async () => {
  const releases = new Map<string, () => void>();
  server.use(
    http.get("*/v1/campaigns/test/canon-events", () => HttpResponse.json({ data: [
      { id: "c1", category: "Places", summary: "First secret", visibility: "private" },
      { id: "c2", category: "Places", summary: "Second secret", visibility: "private" },
    ] })),
    http.patch("*/v1/campaigns/test/canon-events/:id", async ({ params }) => {
      await new Promise<void>((resolve) => releases.set(String(params.id), resolve));
      return HttpResponse.json({ data: { id: params.id, visibility: "shared" } });
    }),
  );
  render(<CanonBrowserPage campaignId="test" canManageVisibility />);
  const first = await screen.findByRole("switch", { name: "Visibility for First secret" });
  const second = screen.getByRole("switch", { name: "Visibility for Second secret" });
  fireEvent.click(first);
  expect(first.hasAttribute("disabled")).toBe(true);
  expect(second.hasAttribute("disabled")).toBe(false);
  expect(second.getAttribute("aria-busy")).toBe("false");
  expect(second.getAttribute("aria-checked")).toBe("false");
  fireEvent.click(second);
  await waitFor(() => expect(releases.size).toBe(2));
  releases.get("c1")!();
  await waitFor(() => expect(first.getAttribute("aria-checked")).toBe("true"));
  expect(second.hasAttribute("disabled")).toBe(true);
  expect(second.getAttribute("aria-checked")).toBe("false");
  releases.get("c2")!();
  await waitFor(() => expect(second.getAttribute("aria-checked")).toBe("true"));
  expect(second.hasAttribute("disabled")).toBe(false);
});
