import { ExternalLink } from "lucide-react";
import type { Source } from "@/lib/types";
import type { UiStrings } from "@/lib/i18n";

export function SourceList({ sources, strings }: { sources: Source[]; strings: UiStrings }) {
  const unique = Array.from(new Map(sources.map((source) => [source.id, source])).values());
  if (!unique.length) {
    return null;
  }

  return (
    <div className="sources-block" aria-label={strings.sourcesTitle}>
      <div className="sources-heading">
        <span>{strings.sourcesTitle}</span>
        <span className="sources-count">{unique.length}</span>
      </div>
      <div className="source-chips">
        {unique.map((source) => {
          const label =
            source.kind === "document"
              ? `${source.title}${source.page ? ` · ${strings.sourcePage} ${source.page}` : ""}`
              : source.title;
          const badge = <span className={`source-badge ${source.kind}`}>{source.id}</span>;
          if (source.kind === "web" && source.url) {
            return (
              <a
                key={source.id}
                className="source-chip"
                href={source.url}
                target="_blank"
                rel="noopener noreferrer"
                title={source.snippet || label}
              >
                {badge}
                <span className="source-chip-title">{label}</span>
                <ExternalLink size={12} aria-hidden="true" />
                <span className="sr-only">{strings.openSource}</span>
              </a>
            );
          }
          return (
            <span key={source.id} className="source-chip" title={source.snippet || label}>
              {badge}
              <span className="source-chip-title">{label}</span>
            </span>
          );
        })}
      </div>
    </div>
  );
}
