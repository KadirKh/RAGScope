/** @type {import('tailwindcss').Config} */
export default {
  content: ["./index.html", "./src/**/*.{ts,tsx}"],
  theme: {
    extend: {
      colors: {
        ink: "var(--color-text-primary)",
        muted: "var(--color-text-secondary)",
        canvas: "var(--color-background)",
        surface: "var(--color-surface)",
        "surface-subtle": "var(--color-surface-subtle)",
        border: "var(--color-border)",
        accent: "var(--color-accent)",
        "accent-strong": "var(--color-accent-strong)",
        success: "var(--color-success)",
        warning: "var(--color-warning)",
        error: "var(--color-error)",
        mist: "var(--color-background)",
        violet: "var(--color-accent)",
      },
      boxShadow: { card: "var(--shadow-card)" },
      transitionDuration: { fast: "150ms" },
    },
  },
  plugins: [],
};
