/** @vitest-environment jsdom */
import { afterEach, expect, it } from "vitest";
import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { http, HttpResponse } from "msw";
import { server } from "../src/mocks/server";
import { AppShell } from "../src/components/Layout";
import App from "../src/App";

afterEach(cleanup);

function renderWorkspace() {
  window.history.pushState({}, "", "/campaigns/moonfall/session-prep");
  render(
    <AppShell activePage="session-prep" campaignName="Moonfall" onBackToCampaigns={() => {}} onNavigate={() => {}}>
      <p>Workspace page</p>
    </AppShell>,
  );
}

it("sends a feature request from the workspace sidebar to the team inbox endpoint", async () => {
  let received: unknown;
  server.use(http.post("*/v1/feature-requests", async ({ request }) => {
    received = await request.json();
    return HttpResponse.json({ data: { id: "feature_1", status: "received" } }, { status: 201 });
  }));
  renderWorkspace();
  fireEvent.click(within(screen.getByRole("complementary")).getByRole("button", { name: "Request a feature" }));

  const dialog = screen.getByRole("dialog", { name: "Request a feature" });
  const idea = within(dialog).getByLabelText("Your idea");
  expect(document.activeElement).toBe(idea);
  const send = within(dialog).getByRole("button", { name: "Send request" }) as HTMLButtonElement;
  expect(send.disabled).toBe(true);
  fireEvent.change(idea, { target: { value: "   " } });
  expect(send.disabled).toBe(true);

  fireEvent.change(idea, { target: { value: "  Initiative tracker for combat  " } });
  expect(within(dialog).getByText("33/4000")).toBeTruthy();
  fireEvent.click(send);

  expect(await within(dialog).findByRole("status")).toHaveProperty("textContent", expect.stringContaining("on its way to the team"));
  expect(received).toEqual({ message: "Initiative tracker for combat", page: "/campaigns/moonfall/session-prep" });
  expect(document.activeElement).toBe(within(dialog).getByRole("button", { name: "Done" }));

  fireEvent.click(within(dialog).getByRole("button", { name: "Send another" }));
  expect((within(dialog).getByLabelText("Your idea") as HTMLTextAreaElement).value).toBe("");
  fireEvent.click(within(dialog).getByRole("button", { name: "Cancel" }));
  expect(screen.queryByRole("dialog")).toBeNull();
});

it("keeps the idea and explains the problem when the request is refused", async () => {
  server.use(http.post("*/v1/feature-requests", () => HttpResponse.json(
    { error: { code: "feature_request_rate_limited", message: "You have sent several requests in a short time. Please try again in a few minutes." } },
    { status: 429 },
  )));
  renderWorkspace();
  fireEvent.click(screen.getByRole("button", { name: "Request a feature" }));
  const dialog = screen.getByRole("dialog", { name: "Request a feature" });
  fireEvent.change(within(dialog).getByLabelText("Your idea"), { target: { value: "Map uploads" } });
  fireEvent.click(within(dialog).getByRole("button", { name: "Send request" }));

  expect((await within(dialog).findByRole("alert")).textContent).toMatch(/try again in a few minutes/i);
  expect((within(dialog).getByLabelText("Your idea") as HTMLTextAreaElement).value).toBe("Map uploads");
  expect(within(dialog).queryByRole("status")).toBeNull();
  fireEvent.keyDown(document, { key: "Escape" });
  expect(screen.queryByRole("dialog")).toBeNull();
});

it("offers the request box on the campaign dashboard", async () => {
  window.history.pushState({}, "", "/campaigns?preview=dashboard");
  render(<App />);
  fireEvent.click(await screen.findByRole("button", { name: "Request a feature" }));
  expect(screen.getByRole("dialog", { name: "Request a feature" })).toBeTruthy();
});
