import { expect, test } from "vitest";
import { measure } from "./message";
import { TONES, withTone } from "./tone";

const EMAIL = `Hello Sam,

Your recent video “A day at sea” is what made me write. I hope you are doing well.

Lantern Hollow is a cozy mystery about a lighthouse town. I am part of a team of two and we are making it in our evenings. It is out this spring.

I just wanted to ask about a sponsored video, and we would love to pay your usual rate. Would you be open to that? Please let me know what you charge.

Best regards,
Ada`;

test("casual relaxes the words and leaves the meaning", () => {
  const text = withTone(EMAIL, "casual");
  expect(text.startsWith("Hey Sam,\n\n")).toBe(true);
  expect(text).toContain("I'm part of a team of two and we're making it");
  expect(text).toContain("Would you be up for that?");
  expect(text.endsWith("Cheers,\nAda")).toBe(true);
  expect(text).toContain("A day at sea");
});

test("direct starts with the offer and drops the padding", () => {
  const text = withTone(EMAIL, "direct");
  const [hello, first] = text.split("\n\n");
  expect(hello).toBe("Hi Sam,");
  expect(first).toContain("your usual rate");
  expect(text).not.toMatch(/hope you are|just wanted/);
});

test("warm opens with what connects them, once", () => {
  const tie = "Your lighthouse map stayed with me.";
  const once = withTone(EMAIL, "warm", tie);
  expect(once.split("\n\n")[1]).toBe(tie);
  expect(withTone(once, "warm", tie)).toBe(once);
  expect(withTone(EMAIL, "warm", "A day at sea").split("\n\n")[1]).toContain("A day at sea");
});

test("short keeps the opening, the offer, the question and the name", () => {
  const text = withTone(EMAIL, "short");
  expect(text).toBe(`Hello Sam,

Your recent video “A day at sea” is what made me write.

I just wanted to ask about a sponsored video, and we would love to pay your usual rate.

Would you be open to that?

Best regards,
Ada`);
  expect(measure(text).words).toBeLessThan(45);
});

test.each(TONES)("%s settles, keeps placeholders and never loses a whole message", (tone) => {
  const text = `Hi {{first_name}},\n\n{{hook}}\n\nUse {{tracking_code}} for a paid spot. Is that fine?\n\nAda`;
  const once = withTone(text, tone, "");
  expect(withTone(once, tone, "")).toBe(once);
  for (const name of ["{{first_name}}", "{{hook}}", "{{tracking_code}}"]) expect(once).toContain(name);
  for (const odd of ["", "   ", "Hi", "One line without an end", "- a\n- b", "{{x}}"]) expect(typeof withTone(odd, tone)).toBe("string");
  expect(withTone("Just one plain sentence here.", tone)).toMatch(/one plain sentence here\./i);
});
