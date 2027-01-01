/* Small, predictable changes to the tone of an email. They need no AI, and the same text always gives the same result. */

export const TONES = ["casual", "direct", "warm", "short"] as const;
export type ToneId = (typeof TONES)[number];

interface Parts {
  /** "Hi Sam," without its comma. */
  hello: string;
  name: string;
  body: string[];
  end: string;
}

const HELLO = /^(hi there|hi|hello there|hello|hey there|hey|dear|good (?:morning|afternoon|evening))\b[ ,]*(.*?)[,.!:]*$/i;
const ASK = /\?/;
const TERMS = /\b(pay|paid|sponsor\w*|budget|offer|fee|price|rate|charge|cost|partner\w*|collab\w*)\b|[$€£¥]\s?\d/i;

const paragraphs = (text: string) =>
  text
    .replace(/\r/g, "")
    .split(/\n\s*\n/)
    .map((part) => part.trim())
    .filter(Boolean);

/** The first line if it greets, the last lines if they sign off, and what is between. */
function parse(text: string): Parts {
  const body = paragraphs(text);
  let hello = "";
  let name = "";
  const [first = "", ...rest] = (body[0] ?? "").split("\n");
  const match = first.length <= 60 ? HELLO.exec(first.trim()) : null;
  if (match) {
    [, hello, name] = match;
    const left = rest.join("\n").trim();
    if (left) body[0] = left;
    else body.shift();
  }
  const last = body.at(-1) ?? "";
  const lines = last.split("\n");
  const signs = body.length > 1 && lines.length <= 4 && !ASK.test(last) && lines.every((line) => line.trim().split(/\s+/).length <= 5 && line.length <= 50);
  const end = signs ? body.pop()! : "";
  return { hello, name, body, end };
}

function join({ hello, name, body, end }: Parts): string {
  return [hello && `${[hello, name].filter(Boolean).join(" ")},`, ...body, end].filter(Boolean).join("\n\n");
}

type Swap = [RegExp, string];
/** Swap phrases and keep a capital at the start. */
const swap = (text: string, swaps: Swap[]) => swaps.reduce((now, [from, to]) => now.replace(from, (found) => (/^\p{Lu}/u.test(found) && to ? to[0].toUpperCase() + to.slice(1) : to)), text);
const tidy = (text: string) =>
  text
    .replace(/[ \t]{2,}/g, " ")
    .replace(/ +([,.!?])/g, "$1")
    .replace(/(^|[.!?]\s+|\n)(\p{Ll})/gu, (_, before: string, letter: string) => before + letter.toUpperCase())
    .trim();

const LOOSE: Swap[] = [
  [/\bwe would love\b/gi, "we'd love"],
  [/\bI would love\b/gi, "I'd love"],
  [/\bI would like\b/gi, "I'd like"],
  [/\bwe would like\b/gi, "we'd like"],
  [/\bI am\b/g, "I'm"],
  [/\bwe are\b/gi, "we're"],
  [/\bI have been\b/gi, "I've been"],
  [/\bit is\b/gi, "it's"],
  [/\bthat is\b/gi, "that's"],
  [/\bdo not\b/gi, "don't"],
  [/\bdoes not\b/gi, "doesn't"],
  [/\bcannot\b/gi, "can't"],
  [/\bwould you be (?:open to|interested in)\b/gi, "would you be up for"],
  [/\bplease let me know\b/gi, "let me know"],
];
const SOFT: Swap[] = [
  [/\bI hope (?:this (?:email|message)?\s*finds you well|you(?:'re| are) (?:doing )?well)[.!]?\s*/gi, ""],
  [/\bI just wanted to\b/gi, "I want to"],
  [/\bI was wondering if\b/gi, "I'd like to know if"],
  [/\b(?:perhaps|maybe|possibly|a little|kind of|sort of|just|really|very)\s+/gi, ""],
  [/\bI think (?:that )?/gi, ""],
];
const CLOSERS = /^(?:best(?: regards)?|kind regards|warm regards|regards|sincerely|cheers|thanks|thank you|all the best)\b(?=\s*[,!.]?\s*(?:\n|$))/i;

const sentences = (text: string) => text.match(/[^.!?\n]+(?:[.!?]+(?=\s|$)|\n|$)["”’)]*/g)?.map((one) => one.trim()).filter(Boolean) ?? [];
const toFront = (body: string[], index: number) => (index > 0 ? [body[index], ...body.slice(0, index), ...body.slice(index + 1)] : body);

const CHANGE: Record<ToneId, (parts: Parts, tie: string) => Parts> = {
  casual: ({ name, body, end }) => ({ hello: "Hey", name, body: body.map((part) => tidy(swap(part, LOOSE))), end: end.replace(CLOSERS, "Cheers") }),
  direct: ({ name, body, end }) => {
    const plain = body.map((part) => tidy(swap(part, SOFT))).filter(Boolean);
    return { hello: "Hi", name, body: toFront(plain, plain.findIndex((part) => TERMS.test(part))), end };
  },
  warm: ({ name, body, end }, tie) => {
    const at = tie ? body.findIndex((part) => part.includes(tie)) : -1;
    return { hello: "Hi", name, body: tie && at < 0 ? [tie, ...body] : toFront(body, at), end };
  },
  short: ({ hello, name, body, end }) => {
    const all = body.flatMap(sentences);
    const first = all[0] ?? "";
    const offer = all.find((one) => one !== first && TERMS.test(one) && !ASK.test(one));
    const ask = all.filter((one) => ASK.test(one)).at(-1);
    return { hello, name, body: [...new Set([first, offer, ask].filter((one): one is string => !!one))], end };
  },
};

/** `tie` is what connects this person to the offer: the hook, or their latest video. */
export const withTone = (text: string, tone: ToneId, tie = ""): string => join(CHANGE[tone](parse(text), tie.trim()));
