"use client";

import { memo, useMemo, useState } from "react";
import type { ReactNode } from "react";
import ReactMarkdown, { type Components } from "react-markdown";
import rehypeHighlight from "rehype-highlight";
import remarkGfm from "remark-gfm";
import { Check, Copy } from "lucide-react";

function hastText(node: unknown): string {
  if (!node || typeof node !== "object") {
    return "";
  }
  const item = node as { value?: unknown; children?: unknown };
  if (typeof item.value === "string") {
    return item.value;
  }
  if (Array.isArray(item.children)) {
    return item.children.map(hastText).join("");
  }
  return "";
}

function CodeFrame({
  code,
  copyLabel,
  copiedLabel,
  children,
}: {
  code: string;
  copyLabel: string;
  copiedLabel: string;
  children: ReactNode;
}) {
  const [copied, setCopied] = useState(false);

  async function handleCopy() {
    try {
      await navigator.clipboard.writeText(code);
      setCopied(true);
      window.setTimeout(() => setCopied(false), 1600);
    } catch {
      setCopied(false);
    }
  }

  return (
    <div className="code-frame">
      <button
        type="button"
        className="code-copy"
        onClick={() => void handleCopy()}
        aria-label={copied ? copiedLabel : copyLabel}
        title={copied ? copiedLabel : copyLabel}
      >
        {copied ? <Check size={14} /> : <Copy size={14} />}
      </button>
      <pre>{children}</pre>
    </div>
  );
}

function MarkdownImpl({
  content,
  copyLabel = "Copy",
  copiedLabel = "Copied",
}: {
  content: string;
  copyLabel?: string;
  copiedLabel?: string;
}) {
  const components = useMemo<Components>(
    () => ({
      pre({ children, node }) {
        const code = hastText(node).replace(/\n$/, "");
        return (
          <CodeFrame code={code} copyLabel={copyLabel} copiedLabel={copiedLabel}>
            {children}
          </CodeFrame>
        );
      },
      a({ href, children, node: _node, ...rest }) {
        return (
          <a href={href} target="_blank" rel="noopener noreferrer" {...rest}>
            {children}
          </a>
        );
      },
      table({ children, node: _node, ...rest }) {
        return (
          <div className="table-scroll">
            <table {...rest}>{children}</table>
          </div>
        );
      },
    }),
    [copyLabel, copiedLabel],
  );

  return (
    <div className="markdown">
      <ReactMarkdown
        remarkPlugins={[remarkGfm]}
        rehypePlugins={[rehypeHighlight]}
        components={components}
      >
        {content}
      </ReactMarkdown>
    </div>
  );
}

export const Markdown = memo(MarkdownImpl);
