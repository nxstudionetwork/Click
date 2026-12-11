import { Fragment, type ReactNode } from 'react';

/** Splits a translated sentence on {name} placeholders and puts the given React nodes (links, bold) in their place. */
export function withParts(text: string, parts: Record<string, ReactNode>): ReactNode {
  return text.split(/(\{\w+\})/).map((chunk, i) => {
    const m = /^\{(\w+)\}$/.exec(chunk);
    return <Fragment key={i}>{m && m[1]! in parts ? parts[m[1]!] : chunk}</Fragment>;
  });
}
