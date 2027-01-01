import { useKeys } from "./useKeys";

export interface QueueKeys {
  move: (step: 1 | -1) => void;
  approve: (strong: boolean) => void;
  reject: () => void;
  skip: () => void;
  details: () => void;
  write: () => void;
  mark: () => void;
  open: () => void;
}

/** One key for each thing a reviewer does all day. Silent while someone types or a dialog is open. */
export function useQueueShortcuts(keys: QueueKeys, arrows: boolean) {
  useKeys((event) => {
    const onControl = event.target instanceof Element && !!event.target.closest("button, a, input, [role=radiogroup], [role=tablist]");
    switch (event.key) {
      case "ArrowDown":
      case "ArrowUp":
        if (!arrows) return false; // without the list beside the card they scroll the page
        keys.move(event.key === "ArrowDown" ? 1 : -1);
        return true;
      case " ":
        if (onControl) return false;
        keys.open();
        return true;
    }
    switch (event.key.toLowerCase()) {
      case "j":
        keys.move(1);
        return true;
      case "k":
        keys.move(-1);
        return true;
      case "a":
        keys.approve(event.shiftKey);
        return true;
      case "r":
        keys.reject();
        return true;
      case "s":
        keys.skip();
        return true;
      case "d":
        keys.details();
        return true;
      case "e":
        keys.write();
        return true;
      case "x":
        keys.mark();
        return true;
    }
    return false;
  });
}
