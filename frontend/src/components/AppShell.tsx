import type { ReactNode } from "react";
import { useEffect, useState } from "react";
import { Button } from "./ui";

export type ShellSection = "Overview" | "Research" | "Documents" | "Evaluations" | "System" | "Settings";

const sections: ShellSection[] = ["Overview", "Research", "Documents", "Evaluations", "System"];

function readStoredTheme(): "light" | "dark" {
  try {
    const stored = window.localStorage.getItem("ragscope-theme");
    if (stored === "light" || stored === "dark") return stored;
  } catch {
    // Storage may be unavailable in privacy-restricted browsers.
  }
  return window.matchMedia?.("(prefers-color-scheme: dark)").matches ? "dark" : "light";
}

export function useTheme() {
  const [theme, setTheme] = useState<"light" | "dark">(readStoredTheme);
  useEffect(() => {
    document.documentElement.dataset.theme = theme;
    try {
      window.localStorage.setItem("ragscope-theme", theme);
    } catch {
      // The selected theme remains active for this session.
    }
  }, [theme]);
  return { theme, toggleTheme: () => setTheme((value) => value === "light" ? "dark" : "light") };
}

type Props = { children: ReactNode; activeSection?: ShellSection; onNavigate?: (section: ShellSection) => void; onLogout?: () => void; user?: string };

export function AppShell({ children, activeSection = "Research", onNavigate, onLogout, user }: Props) {
  const [menuOpen, setMenuOpen] = useState(false);
  const [active, setActive] = useState(activeSection);
  const { theme, toggleTheme } = useTheme();
  useEffect(() => setActive(activeSection), [activeSection]);
  function navigate(section: ShellSection) {
    setActive(section);
    onNavigate?.(section);
    setMenuOpen(false);
  }
  return (
    <div className="min-h-screen bg-canvas text-ink">
      <a href="#main-content" className="sr-only focus:not-sr-only focus:absolute focus:left-4 focus:top-4 focus:z-50 focus:rounded-md focus:bg-surface focus:px-3 focus:py-2 focus:text-ink">Skip to content</a>
      <header className="sticky top-0 z-30 border-b border-border bg-canvas/95 backdrop-blur">
        <div className="mx-auto flex h-16 w-[calc(100%-2rem)] max-w-[1400px] items-center gap-6 sm:w-[94%] lg:w-[92%]">
          <button type="button" className="flex shrink-0 items-center gap-2 rounded-md text-left focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent/40" onClick={() => navigate("Research")} aria-label="RAGScope home">
            <span className="grid h-8 w-8 place-items-center rounded-md bg-accent text-sm font-bold text-white">R</span>
            <span className="text-base font-bold tracking-tight text-ink">RAGScope</span>
          </button>
          <nav id="primary-navigation" className={`${menuOpen ? "absolute left-4 right-4 top-[4.5rem] flex flex-col rounded-lg border border-border bg-surface p-2 shadow-card sm:static sm:flex sm:flex-row sm:border-0 sm:bg-transparent sm:p-0 sm:shadow-none" : "hidden"} gap-1 sm:flex`} aria-label="Primary navigation">
            {sections.map((section) => (
              <button key={section} type="button" onClick={() => navigate(section)} className={`rounded-md px-3 py-2 text-sm font-medium transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent/40 ${active === section ? "bg-accent/10 text-accent" : "text-muted hover:bg-surface-subtle hover:text-ink"}`} aria-current={active === section ? "page" : undefined}>{section}</button>
            ))}
          </nav>
          <div className="ml-auto flex items-center gap-1">
            {user && <span className="hidden max-w-40 truncate px-2 text-xs text-muted sm:inline">{user}</span>}
            {onLogout && <Button variant="quiet" onClick={onLogout}>Log out</Button>}
            <Button variant="quiet" className="hidden sm:inline-flex" aria-label="Open settings" title="Settings" onClick={() => navigate("Settings")}>Settings</Button>
            <Button variant="quiet" onClick={toggleTheme} aria-label={`Switch to ${theme === "light" ? "dark" : "light"} theme`} title="Toggle theme">{theme === "light" ? "Dark" : "Light"}</Button>
            <button type="button" className="rounded-md p-2 text-muted hover:bg-surface-subtle sm:hidden" onClick={() => setMenuOpen((value) => !value)} aria-expanded={menuOpen} aria-controls="primary-navigation">☰<span className="sr-only">Menu</span></button>
          </div>
        </div>
      </header>
      <main id="main-content" className="mx-auto w-[calc(100%-2rem)] max-w-[1400px] py-8 sm:w-[94%] lg:w-[92%] lg:py-10">{children}</main>
    </div>
  );
}
