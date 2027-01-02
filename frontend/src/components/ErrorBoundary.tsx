import { Component, type ErrorInfo, type ReactNode } from "react";
import { reachable } from "../lib/api";
import { describeCrash, isMissingPart } from "../lib/diagnostics";
import { t } from "../lib/i18n";
import { CopyButton } from "./CopyButton";
import { Empty } from "./Empty";
import { Button } from "./ui";

interface Props {
  children: ReactNode;
  /** Around the whole program, where there is no menu left to go elsewhere with. */
  root?: boolean;
  /** Where the person is. Going somewhere else leaves the error behind. */
  at?: string;
  /** Clears what the view had loaded, in case that is what it tripped over. */
  onReset?: () => void;
}
/** A fault in the view, a part of the program that is gone since an update, or one that cannot be fetched now. */
type Cause = "fault" | "updated" | "away";
interface State {
  /** Null while ScoutOS is asked whether it is there. */
  cause: Cause | null;
  failed: boolean;
  report: string;
}
const FINE: State = { cause: null, failed: false, report: "" };
const TEXT = {
  fault: ["errors.title", "errors.help"],
  updated: ["errors.newTitle", "errors.newHelp"],
  away: ["errors.awayTitle", "errors.unreachable"],
} as const;

/** Shows a way on in place of a view that crashed. One stands around the whole program and one around each page, so a
 *  page that fails leaves the menu usable. */
export class ErrorBoundary extends Component<Props, State> {
  state = FINE;

  static getDerivedStateFromError = (error: unknown): Partial<State> => ({ failed: true, cause: isMissingPart(error) ? null : "fault" });

  componentDidCatch(error: unknown, info: ErrorInfo) {
    this.setState({ report: describeCrash(error, info.componentStack ?? "") });
    if (isMissingPart(error)) void reachable().then((here) => this.setState({ cause: here ? "updated" : "away" }));
  }

  componentDidUpdate(before: Props) {
    if (this.state.failed && before.at !== this.props.at) this.reset();
  }

  private reset() {
    this.props.onReset?.();
    this.setState(FINE);
  }
  /** What could not be fetched once is not asked for again before the page is loaded anew. */
  private reload = () => (this.props.root || this.state.cause !== "fault" ? location.reload() : this.reset());

  render() {
    const { cause, failed, report } = this.state;
    if (!failed) return this.props.children;
    if (!cause) return null;
    const [title, help] = TEXT[cause];
    const card = (
      <div role="alert" className={this.props.root ? "grid min-h-dvh place-content-center px-4" : "rounded-lg border border-line bg-surface"}>
        <Empty
          mark="broken-link"
          title={t(this.props.root && cause === "fault" ? "errors.rootTitle" : title)}
          action={
            <span className="flex flex-wrap justify-center gap-2">
              <Button variant="primary" onClick={this.reload}>
                {t(cause === "updated" ? "errors.latest" : "errors.reload")}
              </Button>
              <Button onClick={() => location.assign("/")}>{t("errors.home")}</Button>
            </span>
          }
          more={
            cause === "fault" && (
              <span className="grid justify-items-center gap-1">
                <CopyButton size="sm" variant="ghost" text={report} label={t("errors.copy")} />
                <span className="text-sm text-ink-secondary">{t("errors.copyHelp")}</span>
              </span>
            )
          }
        >
          {t(help)}
        </Empty>
      </div>
    );
    return this.props.root ? <main>{card}</main> : card;
  }
}
