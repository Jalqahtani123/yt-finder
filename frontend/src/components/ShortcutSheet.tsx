import { Fragment } from "react";
import { NAV } from "../app/nav";
import { useKeys } from "../hooks/useKeys";
import { t, type MessageKey } from "../lib/i18n";
import { Modal } from "./Dialog";
import { Kbd } from "./ui";

const mac = /Mac|iP/.test(navigator.userAgent);
export const COMMAND_KEY = mac ? "⌘ K" : "Ctrl K";

type Name = Exclude<Extract<MessageKey, `shortcuts.${string}`> extends `shortcuts.${infer N}` ? N : never, `groups.${string}` | "title" | "note" | "click" | "then">;
/** Each inner list is one way to do it, its keys pressed together. */
const GROUPS: { id: "navigation" | "queue" | "bulk" | "general"; items: [Name, string[][]][] }[] = [
  {
    id: "navigation",
    items: [
      ["next", [["J"], ["↓"]]],
      ["previous", [["K"], ["↑"]]],
      ["search", [["/"]]],
      ["palette", [[COMMAND_KEY]]],
    ],
  },
  {
    id: "queue",
    items: [
      ["approve", [["A"]]],
      ["strong", [["Shift", "A"]]],
      ["reject", [["R"]]],
      ["skip", [["S"]]],
      ["details", [["D"]]],
      ["write", [["E"]]],
      ["open", [["Space"]]],
    ],
  },
  {
    id: "bulk",
    items: [
      ["mark", [["X"]]],
      ["stretch", [["Shift", t("shortcuts.click")]]],
      ["clear", [["Esc"]]],
    ],
  },
  {
    id: "general",
    items: [
      ["help", [["?"]]],
      ["sidebar", [["["]]],
      ["close", [["Esc"]]],
    ],
  },
];

/** Every key in one place. Escape or another ? closes it. */
export function ShortcutSheet({ onClose }: { onClose: () => void }) {
  useKeys((event) => {
    if (event.key !== "?") return false;
    onClose();
    return true;
  }, "shortcuts");
  return (
    <Modal open wide reading onClose={onClose} title={t("shortcuts.title")}>
      <div id="shortcuts" className="grid gap-x-10 gap-y-6 sm:grid-cols-2">
        {GROUPS.map((group) => (
          <section key={group.id} aria-labelledby={`keys-${group.id}`}>
            <h3 id={`keys-${group.id}`} className="mb-1.5 text-sm font-semibold">
              {t(`shortcuts.groups.${group.id}`)}
            </h3>
            <dl className="divide-y divide-line">
              {group.items.map(([name, ways]) => (
                <div key={name} className="flex items-center justify-between gap-4 py-1.5">
                  <dt className="text-sm">{t(`shortcuts.${name}`)}</dt>
                  <dd className="flex shrink-0 items-center gap-1.5">
                    {ways.map((keys, index) => (
                      <Fragment key={keys.join()}>
                        {index > 0 && <span className="text-xs text-ink-muted">{t("common.or")}</span>}
                        <span className="flex gap-1">
                          {keys.map((key) => (
                            <Kbd key={key}>{key}</Kbd>
                          ))}
                        </span>
                      </Fragment>
                    ))}
                  </dd>
                </div>
              ))}
            </dl>
          </section>
        ))}
        <section aria-labelledby="keys-go" className="sm:col-span-full">
          <h3 id="keys-go" className="mb-1.5 text-sm font-semibold">
            {t("shortcuts.groups.go")}
          </h3>
          <dl className="grid gap-x-10 sm:grid-cols-2">
            {NAV.map((item) => (
              <div key={item.to} className="flex items-center justify-between gap-4 border-b border-line py-1.5">
                <dt className="text-sm">{t(item.label)}</dt>
                <dd className="flex shrink-0 items-center gap-1.5">
                  <Kbd>G</Kbd> <span className="text-xs text-ink-muted">{t("shortcuts.then")}</span> <Kbd>{item.chord.toUpperCase()}</Kbd>
                </dd>
              </div>
            ))}
          </dl>
        </section>
      </div>
      <p className="mt-5 text-sm text-ink-secondary">{t("shortcuts.note")}</p>
    </Modal>
  );
}
