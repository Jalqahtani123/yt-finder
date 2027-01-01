import { useSyncExternalStore } from "react";

export const useMedia = (query: string): boolean =>
  useSyncExternalStore(
    (notify) => {
      const media = matchMedia(query);
      media.addEventListener("change", notify);
      return () => media.removeEventListener("change", notify);
    },
    () => matchMedia(query).matches,
  );

/** Below this width the app is used with a thumb: tab bar, sheets and large targets. */
export const usePhone = () => useMedia("(max-width: 47.99rem)");
