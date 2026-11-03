import { fireEvent, render, screen } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { AppShell } from "./AppShell";

describe("AppShell", () => {
  beforeEach(() => {
    localStorage.clear();
    document.documentElement.dataset.theme = "";
    vi.stubGlobal("matchMedia", vi.fn().mockReturnValue({ matches: false }));
  });

  it("renders navigation and marks Research active by default", () => {
    render(<AppShell><p>Content</p></AppShell>);
    expect(screen.getByRole("navigation", { name: "Primary navigation" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Research", current: "page" })).toBeInTheDocument();
    expect(screen.getByText("Content")).toBeInTheDocument();
  });

  it("changes the active navigation item without replacing content", () => {
    render(<AppShell><p>Content</p></AppShell>);
    fireEvent.click(screen.getByRole("button", { name: "Documents" }));
    expect(screen.getByRole("button", { name: "Documents", current: "page" })).toBeInTheDocument();
    expect(screen.getByText("Content")).toBeInTheDocument();
  });

  it("persists the selected theme", () => {
    render(<AppShell><p>Content</p></AppShell>);
    fireEvent.click(screen.getByRole("button", { name: "Switch to dark theme" }));
    expect(document.documentElement.dataset.theme).toBe("dark");
    expect(localStorage.getItem("ragscope-theme")).toBe("dark");
  });

  it("uses the system preference when no theme is stored", () => {
    vi.stubGlobal("matchMedia", vi.fn().mockReturnValue({ matches: true }));
    render(<AppShell><p>Content</p></AppShell>);
    expect(document.documentElement.dataset.theme).toBe("dark");
  });

  it("opens and closes the mobile navigation", () => {
    render(<AppShell><p>Content</p></AppShell>);
    const menu = screen.getByRole("button", { name: /menu/i });
    expect(menu).toHaveAttribute("aria-expanded", "false");
    fireEvent.click(menu);
    expect(menu).toHaveAttribute("aria-expanded", "true");
    fireEvent.click(screen.getByRole("button", { name: "Overview" }));
    expect(menu).toHaveAttribute("aria-expanded", "false");
  });
});
