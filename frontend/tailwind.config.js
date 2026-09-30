/** @type {import('tailwindcss').Config} */

// Every neutral (gray-*, white surfaces, muted text) resolves through a CSS
// variable defined in src/index.css, so one `.dark` class on <html> re-themes
// every page — including pages that were written with plain gray-* utilities
// before the design system existed.
const v = (name) => `rgb(var(--${name}) / <alpha-value>)`;

export default {
  content: ["./index.html", "./src/**/*.{js,jsx}"],
  darkMode: "class",
  theme: {
    extend: {
      fontFamily: {
        sans: ['"Inter Variable"', "Inter", "ui-sans-serif", "system-ui", "-apple-system", "Segoe UI", "sans-serif"],
      },
      colors: {
        // Brand + semantic tokens — design system §3.
        primary: v("primary"),
        accent: v("accent"),
        info: v("violet"),
        success: v("success"),
        warning: v("warning"),
        danger: v("danger"),
        neutral: v("muted"),
        navy: "#0F172A",
        white: v("white"),
        surface: v("surface"),
        canvas: v("canvas"),
        gray: {
          50: v("gray-50"),
          100: v("gray-100"),
          200: v("gray-200"),
          300: v("gray-300"),
          400: v("gray-400"),
          500: v("gray-500"),
          600: v("gray-600"),
          700: v("gray-700"),
          800: v("gray-800"),
          900: v("gray-900"),
          950: v("gray-950"),
        },
      },
      // `white` is a themed surface color above; text-white must stay literal
      // white so labels on filled primary buttons remain readable in dark mode.
      textColor: { white: "#ffffff" },
      borderRadius: {
        xl: "14px",
        "2xl": "18px",
        "3xl": "24px",
      },
      boxShadow: {
        xs: "0 1px 2px 0 rgb(15 23 42 / 0.04)",
        card: "0 1px 2px 0 rgb(15 23 42 / 0.04), 0 1px 3px 0 rgb(15 23 42 / 0.04)",
        lift: "0 8px 24px -8px rgb(15 23 42 / 0.12), 0 2px 6px -2px rgb(15 23 42 / 0.06)",
        glow: "0 8px 30px -6px rgb(37 99 235 / 0.35)",
      },
      keyframes: {
        shimmer: { "100%": { transform: "translateX(100%)" } },
        "pulse-ring": {
          "0%": { transform: "scale(0.9)", opacity: "0.55" },
          "100%": { transform: "scale(1.6)", opacity: "0" },
        },
        shine: { "0%": { transform: "translateX(-120%) skewX(-20deg)" }, "100%": { transform: "translateX(220%) skewX(-20deg)" } },
        "dash-flow": { to: { strokeDashoffset: "-40" } },
      },
      animation: {
        shimmer: "shimmer 1.6s infinite",
        "pulse-ring": "pulse-ring 2.2s cubic-bezier(0.2, 0.6, 0.3, 1) infinite",
        shine: "shine 0.9s ease-out",
        "dash-flow": "dash-flow 1.6s linear infinite",
      },
    },
  },
  plugins: [],
};
