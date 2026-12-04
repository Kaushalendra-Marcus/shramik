import { Fragment } from "react";

function inline(line) {
  const parts = String(line).split(/(\*[^*\n]+\*|https?:\/\/[^\s<]+)/g);
  return parts.map((part, index) => {
    if (!part) return null;
    if (part.startsWith("*") && part.endsWith("*") && part.length > 2) {
      return <strong key={index}>{part.slice(1, -1)}</strong>;
    }
    if (/^https?:\/\//.test(part)) {
      return (
        <a key={index} href={part} target="_blank" rel="noopener noreferrer">
          {part}
        </a>
      );
    }
    return <Fragment key={index}>{part}</Fragment>;
  });
}

export default function RichText({ text }) {
  const lines = String(text || "").split("\n");
  return lines.map((line, index) => (
    <Fragment key={index}>
      {index > 0 ? <br /> : null}
      {inline(line)}
    </Fragment>
  ));
}
