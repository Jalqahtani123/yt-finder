/** What a message is made of once its placeholders are filled in. */
export type Piece = { text: string } | { name: string; value: string } | { name: string; value: null };

const HOLE = /\{\{\s*(.*?)\s*\}\}/g;

/** Cut a text at its placeholders. One without a value keeps its name, so it can be pointed out. */
export function pieces(text: string, values: Record<string, string>): Piece[] {
  const result: Piece[] = [];
  let at = 0;
  for (const match of text.matchAll(HOLE)) {
    if (match.index > at) result.push({ text: text.slice(at, match.index) });
    result.push({ name: match[1], value: values[match[1]] || null });
    at = match.index + match[0].length;
  }
  if (at < text.length) result.push({ text: text.slice(at) });
  return result;
}

export const resolved = (text: string, values: Record<string, string>): string =>
  pieces(text, values)
    .map((piece) => ("text" in piece ? piece.text : (piece.value ?? `{{${piece.name}}}`)))
    .join("");

/** The placeholders nothing is known for, each once. */
export const holes = (...texts: [values: Record<string, string>, ...string[]]): string[] => {
  const [values, ...rest] = texts;
  return [...new Set(rest.flatMap((text) => pieces(text, values).flatMap((piece) => ("name" in piece && piece.value === null ? [piece.name] : []))))];
};

const WORDS_A_MINUTE = 200;
export const LONG = 150;

export function measure(text: string): { words: number; characters: number; seconds: number } {
  const words = text.trim().split(/\s+/).filter(Boolean).length;
  return { words, characters: [...text.trim()].length, seconds: Math.max(1, Math.round((words / WORDS_A_MINUTE) * 60)) };
}
