import en from "./en.json";

// Every user-facing string lives in a messages file, keyed by id. To add a language,
// add e.g. cs.json with the same ids and register it here.
export const MESSAGES = { en };
export const DEFAULT_LOCALE = "en";

export function pickLocale(preferred = navigator.languages ?? [navigator.language]) {
  for (const tag of preferred) {
    const base = tag?.split("-")[0];
    if (base in MESSAGES) return base;
  }
  return DEFAULT_LOCALE;
}
