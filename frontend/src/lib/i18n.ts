import en from "../locales/en";

/* To add a language: copy locales/en, translate the values, and register it here. */
const LOCALES = { en };
type Messages = typeof en;
type Leaves<T, P extends string = ""> = {
  [K in keyof T & string]: T[K] extends string ? `${P}${K}` : Leaves<T[K], `${P}${K}.`>;
}[keyof T & string];

export type MessageKey = Leaves<Messages>;
type Vars = Record<string, string | number>;

const language = (navigator.language.split("-")[0] in LOCALES ? navigator.language.split("-")[0] : "en") as "en";
document.documentElement.lang = language;

function lookup(key: string): string | undefined {
  let node: unknown = LOCALES[language];
  for (const part of key.split(".")) node = (node as Record<string, unknown> | undefined)?.[part];
  return typeof node === "string" ? node : undefined;
}

const fill = (text: string, vars?: Vars) =>
  vars ? text.replace(/\{(\w+)\}/g, (_, name: string) => String(vars[name] ?? "")) : text;

export const t = (key: MessageKey, vars?: Vars): string => fill(lookup(key) ?? key, vars);

/** Whether there is a text for a key that is put together from parts. */
export const hasText = (key: string): key is MessageKey => lookup(key) !== undefined;

/** For values that come from the server (status codes, reason codes): falls back to readable text. */
export const tCode = (prefix: string, code: string): string =>
  lookup(`${prefix}.${code}`) ?? (code ? code.replace(/_/g, " ").toLowerCase().replace(/^\w/, (c) => c.toUpperCase()) : "");
