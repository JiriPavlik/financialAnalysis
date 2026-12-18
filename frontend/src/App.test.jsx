// Smoke test: the app boots, the sign-in gate works, and the signed-in screen renders
// with data from the API. The API is stubbed, so no backend is needed.
import { readdirSync, readFileSync } from "node:fs";
import { join } from "node:path";
import { describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen } from "@testing-library/react";
import App from "./App.jsx";
import I18nProvider from "./i18n/I18nProvider.jsx";
import en from "./i18n/en.json";

const TOKEN = "smoke-test-token-0123456789abcdef";

const COMPANIES = [{ ticker: "NWR", name: "Northwind Retail", sector: "Retail", currency: "USD" }];
const FINANCIALS = ["2024-Q1", "2024-Q2", "2024-Q3", "2024-Q4", "2025-Q1"].map((period, i) => ({
  period,
  revenue: 1000 + i * 50,
  gross_profit: 400,
  operating_income: 120,
  net_income: 80,
  total_assets: 5000,
  total_liabilities: 2500,
}));

function stubApi() {
  const fetch = vi.fn(async (url) => {
    const body = url === "/api/companies" ? COMPANIES : url.startsWith("/api/financials/") ? FINANCIALS : {};
    return new Response(JSON.stringify(body), { status: 200, headers: { "Content-Type": "application/json" } });
  });
  vi.stubGlobal("fetch", fetch);
  return fetch;
}

// A missing or broken message id fails the test instead of only logging a warning.
function renderApp() {
  return render(
    <I18nProvider
      locale="en"
      onError={(err) => {
        throw err;
      }}
    >
      <App />
    </I18nProvider>,
  );
}

describe("app smoke test", () => {
  it("shows the sign-in screen when there is no token", () => {
    const fetch = stubApi();
    renderApp();

    expect(screen.getByRole("heading", { name: en["app.title"] })).toBeInTheDocument();
    const button = screen.getByRole("button", { name: en["signIn.submit"] });
    expect(button).toBeDisabled();
    expect(fetch).not.toHaveBeenCalled();

    fireEvent.change(screen.getByLabelText(en["signIn.tokenLabel"]), { target: { value: TOKEN } });
    expect(button).toBeEnabled();
  });

  it("renders the main screen with companies once signed in", async () => {
    sessionStorage.setItem("fa_access_token", TOKEN);
    const fetch = stubApi();
    renderApp();

    expect(screen.getByRole("button", { name: en["ask.submit"] })).toBeDisabled();
    expect(screen.getByRole("button", { name: en["ask.example.grossMargin"] })).toBeEnabled();
    expect(await screen.findByRole("heading", { name: en["overview.heading"] })).toBeInTheDocument();
    expect(await screen.findByText(en["overview.stat.grossMargin"])).toBeInTheDocument();
    expect(screen.getByRole("option", { name: "Northwind Retail (NWR)" })).toBeInTheDocument();

    const [, init] = fetch.mock.calls[0];
    expect(init.headers.Authorization).toBe(`Bearer ${TOKEN}`);
  });

  it("goes back to sign-in when the API rejects the token", async () => {
    sessionStorage.setItem("fa_access_token", TOKEN);
    vi.stubGlobal(
      "fetch",
      vi.fn(async () => new Response("{}", { status: 401 })),
    );
    renderApp();

    expect(await screen.findByText(en["error.signInRequired"])).toBeInTheDocument();
    expect(sessionStorage.getItem("fa_access_token")).toBeNull();
  });
});

describe("translations", () => {
  const sources = readdirSync(join(__dirname), { recursive: true })
    .filter((f) => /\.jsx?$/.test(f) && !f.includes(".test.") && !f.startsWith("test"))
    .map((f) => readFileSync(join(__dirname, f), "utf8"))
    .join("\n");
  const namespaces = [...new Set(Object.keys(en).map((k) => k.split(".")[0]))].join("|");
  const usedIds = new Set(
    [...sources.matchAll(new RegExp(`["'\`]((?:${namespaces})\\.[\\w.]+)["'\`]`, "g"))].map((m) => m[1]),
  );

  it("defines every message id the code uses", () => {
    expect([...usedIds].filter((id) => !(id in en))).toEqual([]);
  });

  it("has no unused messages in en.json", () => {
    expect(Object.keys(en).filter((id) => !usedIds.has(id))).toEqual([]);
  });
});
