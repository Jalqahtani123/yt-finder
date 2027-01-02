/* What someone can paste into a bug report. Only facts about the program, with everything that could be personal or
   secret taken out. */

const HIDDEN = "[removed]";
const SECRETS: [RegExp, string][] = [
  [/\b(authorization|cookie|set-cookie)\b\s*[:=][^\n]*/gi, `$1: ${HIDDEN}`],
  [/\b(bearer|basic)\s+[\w.~+/=-]+/gi, `$1 ${HIDDEN}`],
  [/\b([\w-]*(?:password|passwd|secret|token|api[_-]?key|encryption[_-]?key|session|credential)[\w-]*)["']?\s*[:=]\s*["']?[^\s"',;&})]+/gi, `$1=${HIDDEN}`],
  [/\b[A-Z][A-Z0-9]*(?:_[A-Z0-9]+)+\s*=\s*\S+/g, HIDDEN], // a line of an .env file
  [/[\w.+-]+@[\w-]+(?:\.[\w-]+)+/g, HIDDEN],
  [/\b(?:sk|pk|rk|ghp|gho|ghs|github_pat|xox[abprs]|AIza|ya29|gAAAA)[\w.-]{8,}/g, HIDDEN],
  [/\b[\w-]{32,}\b/g, HIDDEN], // whatever else looks like a key
  [/([?#])[^\s)"']*/g, `$1…`], // searches and filters in an address
];

export const scrub = (text: string): string => SECRETS.reduce((left, [pattern, instead]) => left.replace(pattern, instead), text);

/** A file of the program could not be fetched: the server was updated while this tab was open, or is out of reach. */
export const isMissingPart = (error: unknown): boolean =>
  error instanceof Error && /dynamically imported module|Importing a module script failed|Unable to preload CSS|error loading dynamically/i.test(error.message);

const MOST = 1500;
const cut = (text: string) => (text.length > MOST ? `${text.slice(0, MOST)}\n…` : text);

export function describeCrash(error: unknown, componentStack = ""): string {
  const { name, message } = error instanceof Error ? error : { name: typeof error, message: String(error) };
  const { theme, density } = document.documentElement.dataset;
  return [
    `Time: ${new Date().toISOString()}`,
    `Route: ${location.pathname.replace(/^\/b\/.*/, "/b/…")}`, // the address of a shared brief is its key
    `Version: ${__APP_VERSION__}`,
    `Theme: ${theme ?? "?"}, ${density ?? "?"}`,
    `Browser: ${navigator.userAgent}`,
    `Error: ${scrub(cut(`${name}: ${message}`))}`,
    componentStack && `Components:${scrub(cut(componentStack))}`,
  ]
    .filter(Boolean)
    .join("\n");
}
