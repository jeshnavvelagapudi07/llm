import {
  AlertCircle,
  Clock,
  FileText,
  Globe,
  ImageIcon,
  LoaderCircle,
} from "lucide-react";
import type { ToolTrace } from "@/lib/types";
import { toolLabel, toolSummary, type UiStrings } from "@/lib/i18n";

export function ToolChips({
  tools,
  uiLang,
  strings,
}: {
  tools: ToolTrace[];
  uiLang: "en" | "ja";
  strings: UiStrings;
}) {
  if (!tools.length) {
    return null;
  }

  return (
    <div className="tool-chips">
      {tools.map((tool) => {
        const failed = tool.status === "error";
        const running = tool.status === "running";
        const label = toolLabel(tool.name, strings, running, failed);
        const Icon = failed
          ? AlertCircle
          : running
            ? LoaderCircle
            : tool.name === "search_documents"
              ? FileText
              : tool.name === "web_search"
                ? Globe
                : tool.name === "generate_image"
                  ? ImageIcon
                  : Clock;
        const query =
          typeof tool.input?.query === "string"
            ? tool.input.query
            : typeof tool.input?.prompt === "string"
              ? tool.input.prompt
              : undefined;
        const summary = tool.status === "done" ? toolSummary(tool, uiLang) : undefined;

        return (
          <span
            key={tool.id}
            className={`tool-chip ${tool.status}`}
            title={query || summary || label}
          >
            <Icon size={14} className={running ? "spin" : ""} aria-hidden="true" />
            <span className="tool-chip-label">{label}</span>
            {summary ? <span className="tool-chip-summary">· {summary}</span> : null}
          </span>
        );
      })}
    </div>
  );
}
