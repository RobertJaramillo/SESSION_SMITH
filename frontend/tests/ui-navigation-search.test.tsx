/** @vitest-environment jsdom */
import { afterEach, expect, it } from "vitest";
import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { http, HttpResponse } from "msw";
import { server } from "../src/mocks/server";
import { CanonBrowserPage } from "../src/features/workspace/CanonBrowserPage";
import App from "../src/App";

afterEach(cleanup);

it("submits canon searches by button and Enter and groups matching information", async () => {
  server.use(http.get("*/v1/campaigns/:id/canon-events", () => HttpResponse.json({ data: [
    { id: "1", category: "people", summary: "Silver knight" },
    { id: "2", category: "places", summary: "Silver tower" },
    { id: "3", category: "people", summary: "Forest ranger" },
  ] })));
  render(<CanonBrowserPage campaignId="test" />);
  await screen.findByText("Forest ranger");
  fireEvent.change(screen.getByLabelText("Search canon"), { target: { value: "Silver" } });
  fireEvent.click(screen.getByRole("button", { name: "Search" }));
  expect(screen.queryByText("Forest ranger")).toBeNull();
  expect(within(screen.getByRole("region", { name: "people" })).getByText("Silver knight")).toBeTruthy();
  expect(within(screen.getByRole("region", { name: "places" })).getByText("Silver tower")).toBeTruthy();
  fireEvent.change(screen.getByLabelText("Search canon"), { target: { value: "ranger" } });
  fireEvent.submit(screen.getByRole("search"));
  expect(screen.getByText("Forest ranger")).toBeTruthy();
  expect(screen.queryByText("Silver knight")).toBeNull();
  fireEvent.change(screen.getByLabelText("Search canon"), { target: { value: "silver" } });
  fireEvent.click(screen.getByRole("button", { name: "Search" }));
  expect(screen.queryByText("Forest ranger")).toBeNull();
  expect(within(screen.getByRole("region", { name: "people" })).getByText("Silver knight")).toBeTruthy();
  expect(within(screen.getByRole("region", { name: "places" })).getByText("Silver tower")).toBeTruthy();
  fireEvent.change(screen.getByLabelText("Search canon"), { target: { value: "forest" } });
  fireEvent.submit(screen.getByRole("search"));
  expect(screen.getByText("Forest ranger")).toBeTruthy();
  expect(screen.queryByText("Silver tower")).toBeNull();
});

it("returns from account editing and AI setup to settings", async () => {
  window.history.pushState({}, "", "/campaigns?preview=dashboard");
  render(<App />);
  fireEvent.click(await screen.findByRole("button", { name: "Open profile menu" }));
  fireEvent.click(screen.getByRole("menuitem", { name: "Settings" }));
  fireEvent.click(within(screen.getByLabelText("User name actions")).getByRole("button", { name: "Update" }));
  fireEvent.click(screen.getByRole("button", { name: "Back to settings" }));
  expect(screen.queryByRole("dialog", { name: "Update User name" })).toBeNull();
  fireEvent.click(screen.getByRole("button", { name: "Manage" }));
  fireEvent.click(screen.getByRole("button", { name: /use my openai api key/i }));
  expect(screen.queryByRole("button", { name: "Back to settings" })).toBeNull();
  fireEvent.click(screen.getByRole("button", { name: "Back to AI options" }));
  expect(screen.getByRole("button", { name: /use my openai api key/i })).toBeTruthy();
  fireEvent.click(screen.getByRole("button", { name: "Back to settings" }));
  expect(screen.queryByRole("dialog", { name: /choose how to power/i })).toBeNull();
  expect(screen.getByRole("dialog", { name: "Settings" })).toBeTruthy();
});
