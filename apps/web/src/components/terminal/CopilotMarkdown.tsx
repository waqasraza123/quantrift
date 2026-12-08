import { Fragment, type ReactNode } from "react";

function inline(text: string): ReactNode[] {
  return text
    .split(/(\*\*[^*\n]+\*\*|`[^`\n]+`|\[[^\]\n]+\]\([^\s)]+\))/g)
    .map((part, index) => {
      if (part.startsWith("**") && part.endsWith("**"))
        return <strong key={index}>{part.slice(2, -2)}</strong>;
      if (part.startsWith("`") && part.endsWith("`"))
        return <code key={index}>{part.slice(1, -1)}</code>;
      const link = /^\[([^\]]+)\]\(([^)]+)\)$/.exec(part);
      if (link) {
        try {
          const url = new URL(link[2]);
          if (
            ["https:", "http:"].includes(url.protocol) &&
            !url.username &&
            !url.password
          )
            return (
              <a
                key={index}
                href={url.href}
                target="_blank"
                rel="noopener noreferrer nofollow"
              >
                {link[1]} ({url.hostname})
              </a>
            );
        } catch {
          return <Fragment key={index}>{part}</Fragment>;
        }
      }
      return <Fragment key={index}>{part}</Fragment>;
    });
}

export function CopilotMarkdown({ text }: { text: string }) {
  const paragraphs = text.split(/\n\s*\n/);
  return (
    <>
      {paragraphs.map((paragraph, index) => {
        const lines = paragraph.split("\n");
        if (lines.every((line) => /^[-*] /.test(line)))
          return (
            <ul key={index}>
              {lines.map((line, item) => (
                <li key={item}>{inline(line.slice(2))}</li>
              ))}
            </ul>
          );
        if (lines.every((line) => /^\d+\. /.test(line)))
          return (
            <ol key={index}>
              {lines.map((line, item) => (
                <li key={item}>{inline(line.replace(/^\d+\. /, ""))}</li>
              ))}
            </ol>
          );
        return (
          <p key={index}>
            {lines.map((line, item) => (
              <Fragment key={item}>
                {item > 0 && <br />}
                {inline(line)}
              </Fragment>
            ))}
          </p>
        );
      })}
    </>
  );
}
