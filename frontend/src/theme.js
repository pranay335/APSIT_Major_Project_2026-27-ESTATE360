import { useCallback, useEffect, useState } from "react";

// Light/dark theme. index.html applies the saved choice before first paint;
// this hook only keeps React in sync and persists toggles.
const THEME_KEY = "estate360_theme";

function currentTheme() {
  return document.documentElement.classList.contains("dark") ? "dark" : "light";
}

export function useTheme() {
  const [theme, setTheme] = useState(currentTheme);

  useEffect(() => {
    const observer = new MutationObserver(() => setTheme(currentTheme()));
    observer.observe(document.documentElement, { attributes: true, attributeFilter: ["class"] });
    return () => observer.disconnect();
  }, []);

  const toggle = useCallback(() => {
    const next = currentTheme() === "dark" ? "light" : "dark";
    document.documentElement.classList.toggle("dark", next === "dark");
    try {
      localStorage.setItem(THEME_KEY, next);
    } catch {
      // Storage unavailable (private mode) — theme still applies for this session.
    }
  }, []);

  return { theme, toggle };
}
