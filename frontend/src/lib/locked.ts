import { createContext, useContext } from "react";

/** Why the controls in this part of the page cannot be used, or null if they can. */
export const Locked = createContext<string | null>(null);
export const useLocked = () => useContext(Locked);
