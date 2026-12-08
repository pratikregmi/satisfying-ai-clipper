import { useSyncExternalStore } from "react";

export const SECTIONS = {
  home: "Home",
  import: "Import",
  library: "Library",
  shorts: "Shorts",
  scenes: "Scenes",
} as const;

export type Section = keyof typeof SECTIONS;

function subscribe(onChange: () => void) {
  window.addEventListener("hashchange", onChange);
  return () => window.removeEventListener("hashchange", onChange);
}

function currentSection(): Section {
  const hash = window.location.hash.slice(1);
  return Object.hasOwn(SECTIONS, hash) ? (hash as Section) : "home";
}

export function goTo(section: Section) {
  window.location.hash = section;
}

/** The page named in the URL hash, so refresh and the Back button work. */
export function useSection(): Section {
  return useSyncExternalStore(subscribe, currentSection);
}
