/** @type {import('tailwindcss').Config} */
export default {
  content: ["./index.html", "./src/**/*.{js,jsx}"],
  theme: {
    extend: {
      colors: {
        // Semantic tokens per UIUX_Design_V1.md §3.1 — swap to brand colors later.
        primary: "#2563eb",
        success: "#16a34a",
        warning: "#d97706",
        danger: "#dc2626",
        info: "#7c3aed",
        neutral: "#6b7280",
      },
    },
  },
  plugins: [],
};
