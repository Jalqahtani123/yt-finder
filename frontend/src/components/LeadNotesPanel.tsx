import { useQuery, useQueryClient, type QueryClient } from "@tanstack/react-query";
import clsx from "clsx";
import { Check, LoaderCircle, Pencil, Pin, PinOff, Trash2, TriangleAlert } from "lucide-react";
import { useLayoutEffect, useRef, useState } from "react";
import { api, ApiError } from "../lib/api";
import { useAutosave, type Phase, type Saved } from "../lib/autosave";
import { ago, dateTime } from "../lib/format";
import { t } from "../lib/i18n";
import { idOf, pathOf } from "../lib/lead";
import { useLocked } from "../lib/locked";
import { useCan } from "../lib/session";
import { toastError } from "../lib/toast";
import type { LeadNote } from "../lib/types";
import { useUndoable } from "../lib/undo";
import { LoadError } from "./Empty";
import { Button, IconButton, Skeleton } from "./ui";
import { Needs } from "./Needs";

const field = (ref: string) => (pathOf(ref) === "creators" ? "creator_id" : "entity_id");
const listOf = (ref: string) => `/notes?${field(ref)}=${idOf(ref)}`;
const draftsOf = (ref: string) => `scoutos.noteDraft.${pathOf(ref) === "creators" ? "creator" : "entity"}.${idOf(ref)}`;

/** The list itself is put right at once. Everything that shows a lead's pinned note or finds its words reads again. */
function put(client: QueryClient, ref: string, change: (notes: LeadNote[]) => LeadNote[]) {
  client.setQueryData<LeadNote[]>(["notes", ref], (old) => old && change(old));
  for (const key of [["notes", ref], [pathOf(ref)], ["search"]]) void client.invalidateQueries({ queryKey: key });
}

/** The pinned note of a lead, right under its name. */
export function Takeaway({ text, className }: { text: string; className?: string }) {
  const [whole, setWhole] = useState(false);
  if (!text.trim()) return null;
  const long = text.length > 220 || text.split("\n").length > 3;
  return (
    <div data-part="takeaway" className={clsx("border-s-2 border-accent ps-3 text-base", className)}>
      <span className="sr-only">{t("notes.pinned")}: </span>
      <p className={clsx("[overflow-wrap:anywhere] whitespace-pre-wrap", long && !whole && "line-clamp-3")}>{text}</p>
      {long && !whole && (
        <button type="button" className="tap text-sm text-accent hover:underline" onClick={() => setWhole(true)}>
          {t("notes.more")}
        </button>
      )}
    </div>
  );
}

function State({ phase, retry, mine, theirs }: { phase: Phase; retry: () => void; mine: () => void; theirs: () => void }) {
  if (phase === "conflict")
    return (
      <p role="alert" className="flex flex-wrap items-center gap-x-3 gap-y-1 text-sm">
        <span className="text-warning">{t("notes.conflict")}</span>
        <Button size="sm" onClick={mine}>
          {t("notes.keepMine")}
        </Button>
        <Button size="sm" variant="ghost" onClick={theirs}>
          {t("notes.useTheirs")}
        </Button>
      </p>
    );
  if (phase === "failed")
    return (
      <p role="alert" className="flex flex-wrap items-center gap-x-3 gap-y-1 text-sm">
        <span className="inline-flex items-center gap-1.5 text-danger">
          <TriangleAlert className="size-3.5" aria-hidden /> {t("notes.failed")}
        </span>
        <span className="text-ink-secondary">{t("notes.kept")}</span>
        <Button size="sm" onClick={retry}>
          {t("common.retry")}
        </Button>
      </p>
    );
  return (
    <p aria-live="polite" className="flex min-h-5 items-center gap-1.5 text-sm text-ink-secondary">
      {phase === "saving" && <LoaderCircle className="size-3.5 animate-spin" aria-hidden />}
      {phase === "saved" && <Check className="size-3.5 text-positive" aria-hidden />}
      {phase !== "still" && t(`notes.${phase}`)}
    </p>
  );
}

/** One note being written. A new one is created with its first words, and from then on it is that note. */
function Editor({ lead, note, onCreated, onLeave }: { lead: string; note?: LeadNote; onCreated?: (id: number) => void; onLeave: () => void }) {
  const client = useQueryClient();
  const area = useRef<HTMLTextAreaElement>(null);
  const locked = useLocked();
  const store = async (body: string, before: Saved, over: boolean): Promise<Saved> => {
    const create = () => api.post<{ note: LeadNote }>("/notes", { [field(lead)]: Number(idOf(lead)), body });
    if (!before.id && !body.trim()) return { ...before, body }; // nothing worth keeping yet
    const request = before.id
      ? api.patch<{ note: LeadNote }>(`/notes/${before.id}`, { body, expected_version: over ? undefined : before.version }).catch((error: unknown) => {
          if (error instanceof ApiError && error.status === 404) return create(); // somebody deleted it while it was being written
          throw error;
        })
      : create();
    const { note: saved } = await request;
    if (saved.id !== before.id) onCreated?.(saved.id);
    put(client, lead, (notes) => (notes.some((item) => item.id === saved.id) ? notes.map((item) => (item.id === saved.id ? saved : item)) : [saved, ...notes]));
    return saved;
  };
  const load = async (before: Saved): Promise<Saved> => {
    const { notes } = await api.get<{ notes: LeadNote[] }>(listOf(lead));
    return notes.find((item) => item.id === before.id) ?? { version: 0, body: "" };
  };
  const { text, phase, change, save, takeTheirs } = useAutosave({ key: draftsOf(lead), slot: String(note?.id ?? "new"), saved: note ?? { version: 0, body: "" }, store, load });
  /** The button that was pressed disappears, so go on in the text. */
  const back = (work: Promise<void>) => void work.catch(toastError).then(() => area.current?.focus());
  useLayoutEffect(() => {
    const node = area.current;
    if (!node) return;
    node.style.height = "auto";
    node.style.height = `${node.scrollHeight + 2}px`;
  }, [text]);
  return (
    <div
      className="grid gap-1"
      onBlur={(event) => {
        // Done with it. Trouble stays visible until someone has decided.
        if (event.currentTarget.contains(event.relatedTarget) || !text.trim() || phase === "failed" || phase === "conflict") return;
        void save().then(onLeave);
      }}
    >
      <textarea
        ref={area}
        rows={note ? 2 : 1}
        maxLength={20_000}
        autoFocus={!!note}
        aria-label={t(note ? "notes.edit" : "notes.add")}
        placeholder={t("notes.placeholder")}
        value={text}
        disabled={!!locked}
        onChange={(event) => change(event.target.value)}
        className="control reading-surface max-w-none resize-none overflow-hidden max-md:min-h-11"
      />
      {phase !== "still" && <State phase={phase} retry={() => back(save())} mine={() => back(save(true))} theirs={() => back(takeTheirs())} />}
    </div>
  );
}

function Note({ lead, note }: { lead: string; note: LeadNote }) {
  const client = useQueryClient();
  const undoable = useUndoable("notes", pathOf(lead), "search");
  const [editing, setEditing] = useState(false);
  const pin = () =>
    void api
      .patch<{ note: LeadNote }>(`/notes/${note.id}`, { pinned: !note.pinned })
      .then(({ note: saved }) => put(client, lead, (notes) => notes.map((item) => (item.id === saved.id ? saved : item))))
      .catch(toastError);
  const remove = () =>
    void undoable({
      run: () => api.delete(`/notes/${note.id}`),
      undo: () => api.post("/notes", { [field(lead)]: Number(idOf(lead)), body: note.body, pinned: note.pinned }),
      message: t("notes.deleted"),
    });
  if (editing) return <li className="py-2"><Editor lead={lead} note={note} onLeave={() => setEditing(false)} /></li>;
  const edited = note.version > 1;
  return (
    <li className={clsx("py-2.5", note.pinned && "border-s-2 border-accent ps-3")}>
      <p className="reading-surface [overflow-wrap:anywhere] whitespace-pre-wrap">{note.body}</p>
      <div className="mt-0.5 flex items-center justify-between gap-2">
        <time dateTime={note.updated_at} title={dateTime(note.updated_at)} className="text-sm text-ink-secondary">
          {t(edited ? "notes.byEdited" : "notes.by", { name: note.author_name, when: ago(edited ? note.updated_at : note.created_at) })}
        </time>
        <Needs role="REVIEWER">
          <span className="-me-2 flex">
            <IconButton small label={t(note.pinned ? "notes.unpin" : "notes.pin")} aria-pressed={note.pinned} onClick={pin}>
              {note.pinned ? <PinOff className="size-3.5" /> : <Pin className="size-3.5" />}
            </IconButton>
            <IconButton small label={t("notes.edit")} onClick={() => setEditing(true)}>
              <Pencil className="size-3.5" />
            </IconButton>
            <IconButton small label={t("notes.delete")} onClick={remove}>
              <Trash2 className="size-3.5" />
            </IconButton>
          </span>
        </Needs>
      </div>
    </li>
  );
}

/** Plain-text notes about one lead. They save themselves and can be found from the search. */
export function LeadNotesPanel({ lead }: { lead: string }) {
  const canEdit = useCan("REVIEWER");
  const { data, error, refetch } = useQuery({ queryKey: ["notes", lead], queryFn: () => api.get<{ notes: LeadNote[] }>(listOf(lead)).then((answer) => answer.notes) });
  const [fresh, setFresh] = useState(0); // a new, empty field after each note
  const [writing, setWriting] = useState<number | null>(null); // the note in that field, which is not listed as well
  if (error && !data) return <LoadError error={error} retry={() => void refetch()} />;
  const notes = (data ?? []).filter((note) => note.id !== writing && note.body.trim());
  return (
    <div data-part="notes" className="grid gap-1">
      <Needs role="REVIEWER">
        <Editor
          key={fresh}
          lead={lead}
          onCreated={setWriting}
          onLeave={() => {
            setWriting(null);
            setFresh((count) => count + 1);
          }}
        />
      </Needs>
      {!data ? <Skeleton className="h-12" /> : notes.length ? <ul className="divide-y divide-line">{notes.map((note) => <Note key={note.id} lead={lead} note={note} />)}</ul> : !canEdit && <p className="text-sm text-ink-secondary">{t("notes.none")}</p>}
    </div>
  );
}
