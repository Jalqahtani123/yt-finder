import { t } from "./i18n";
import { toast, toastError } from "./toast";

/** The clipboard API needs HTTPS. A home server is often plain HTTP, where a marked text can still be copied. */
export async function toClipboard(source: string | Promise<string>): Promise<void> {
  if (navigator.clipboard && window.isSecureContext) {
    if (typeof source === "string") return navigator.clipboard.writeText(source);
    // Safari only lets a page copy right after a click, so it is handed the text before the text is there.
    return navigator.clipboard.write([new ClipboardItem({ "text/plain": source.then((text) => new Blob([text], { type: "text/plain" })) })]);
  }
  const text = await source;
  const back = document.activeElement;
  const area = Object.assign(document.createElement("textarea"), { value: text, readOnly: true });
  area.setAttribute("aria-hidden", "true");
  Object.assign(area.style, { position: "fixed", top: "0", opacity: "0" });
  ([...document.querySelectorAll("dialog[open]")].at(-1) ?? document.body).append(area); // behind an open dialog nothing can be marked
  area.select();
  const done = document.execCommand("copy");
  area.remove();
  if (back instanceof HTMLElement) back.focus({ preventScroll: true });
  if (!done) throw new Error(t("common.copyFailed"));
}

export async function copyText(text: string): Promise<void> {
  try {
    await toClipboard(text);
    toast(t("common.copied"));
  } catch (error) {
    toastError(error);
  }
}

/** ISO timestamp <-> the value of a datetime-local input, in the browser's time zone. */
export function toLocalInput(iso: string | null | undefined): string {
  if (!iso) return "";
  const date = new Date(iso);
  return new Date(date.getTime() - date.getTimezoneOffset() * 60_000).toISOString().slice(0, 16);
}
export const fromLocalInput = (value: string) => (value ? new Date(value).toISOString() : null);
