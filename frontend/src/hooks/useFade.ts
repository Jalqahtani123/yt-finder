import { useEffect, useRef, useState } from "react";

/** Fades the edge of a strip that scrolls sideways, on the side where there is more to see. */
export function useFade<T extends HTMLElement>(items = 0) {
  const ref = useRef<T>(null);
  const [more, setMore] = useState({ left: false, right: false });
  useEffect(() => {
    const node = ref.current;
    if (!node) return;
    const measure = () => {
      const left = node.scrollLeft > 2;
      const right = node.scrollLeft + node.clientWidth < node.scrollWidth - 2;
      setMore((was) => (was.left === left && was.right === right ? was : { left, right }));
    };
    const sizes = new ResizeObserver(measure);
    for (const item of [node, ...node.children]) sizes.observe(item);
    node.addEventListener("scroll", measure, { passive: true });
    return () => {
      sizes.disconnect();
      node.removeEventListener("scroll", measure);
    };
  }, [items]);
  const mask = `linear-gradient(to right, ${more.left ? "transparent, #000 2.5rem" : "#000 0"}, ${more.right ? "#000 calc(100% - 2.5rem), transparent" : "#000 100%"})`;
  return { ref, style: more.left || more.right ? { maskImage: mask } : undefined };
}
