"use client";

import { useEffect, useRef } from "react";
import Image from "next/image";
import {
  AlertTriangle,
  ArrowUpRight,
  Download,
  FileText,
  ImageIcon,
  LoaderCircle,
  RotateCcw,
  Scale,
  Sparkles,
} from "lucide-react";
import type { LucideIcon } from "lucide-react";
import type { Message } from "@/lib/types";
import type { UiStrings } from "@/lib/i18n";
import { Markdown } from "./Markdown";
import { SourceList } from "./SourceList";
import { ToolChips } from "./ToolChips";

interface ChatViewProps {
  messages: Message[];
  strings: UiStrings;
  uiLang: "en" | "ja";
  loading: boolean;
  loadingConversation: boolean;
  canRetry: boolean;
  onSuggestion: (prompt: string) => void;
  onRetry: () => void;
}

interface Suggestion {
  icon: LucideIcon;
  title: string;
  prompt: string;
}

export function ChatView({
  messages,
  strings,
  uiLang,
  loading,
  loadingConversation,
  canRetry,
  onSuggestion,
  onRetry,
}: ChatViewProps) {
  const scrollRef = useRef<HTMLDivElement | null>(null);
  const stickToBottom = useRef(true);

  useEffect(() => {
    const container = scrollRef.current;
    if (!container) {
      return;
    }
    if (messages.length === 0) {
      stickToBottom.current = true;
      container.scrollTo({ top: 0, behavior: "instant" });
      return;
    }
    const lastMessage = messages[messages.length - 1];
    if (lastMessage.role === "user") {
      stickToBottom.current = true;
    }
    if (!stickToBottom.current) {
      return;
    }
    container.scrollTo({
      top: container.scrollHeight,
      behavior: loading ? "instant" : "smooth",
    });
  }, [messages, loading]);

  function handleScroll() {
    const container = scrollRef.current;
    if (!container) {
      return;
    }
    const distance = container.scrollHeight - container.scrollTop - container.clientHeight;
    stickToBottom.current = distance < 160;
  }

  const suggestions: Suggestion[] = [
    {
      icon: Sparkles,
      title: strings.suggestionExplainTitle,
      prompt: strings.suggestionExplainPrompt,
    },
    {
      icon: Scale,
      title: strings.suggestionCompareTitle,
      prompt: strings.suggestionComparePrompt,
    },
    {
      icon: FileText,
      title: strings.suggestionSummarizeTitle,
      prompt: strings.suggestionSummarizePrompt,
    },
    {
      icon: ImageIcon,
      title: strings.suggestionImageTitle,
      prompt: strings.suggestionImagePrompt,
    },
  ];

  return (
    <div className="chat-scroll" ref={scrollRef} onScroll={handleScroll}>
      {loadingConversation ? (
        <div className="chat-loading" role="status">
          <LoaderCircle className="spin" size={22} aria-hidden="true" />
        </div>
      ) : messages.length === 0 ? (
        <section className="empty-state" aria-labelledby="empty-title">
          <div className="empty-art" aria-hidden="true">
            <Image
              src="/generated/ruri-enso.jpg"
              alt=""
              width={240}
              height={240}
              priority
              sizes="(max-width: 640px) 170px, 240px"
            />
          </div>
          <p className="eyebrow">{strings.emptyEyebrow}</p>
          <h1 className="empty-title" id="empty-title">
            {strings.emptyTitle}
          </h1>
          <p className="empty-subtitle">{strings.emptySubtitle}</p>

          <div className="suggestions">
            {suggestions.map(({ icon: Icon, title, prompt }) => (
              <button
                key={title}
                type="button"
                className="suggestion-card"
                onClick={() => onSuggestion(prompt)}
                disabled={loading}
              >
                <span className="suggestion-icon" aria-hidden="true">
                  <Icon size={18} />
                </span>
                <span className="suggestion-copy">
                  <span className="suggestion-title">{title}</span>
                  <span className="suggestion-prompt">{prompt}</span>
                </span>
                <ArrowUpRight className="suggestion-arrow" size={17} aria-hidden="true" />
              </button>
            ))}
          </div>

          <p className="empty-note">{strings.emptyNote}</p>
        </section>
      ) : (
        <div className="messages" role="log" aria-label="Conversation">
          {messages.map((message, index) => {
            const isLast = index === messages.length - 1;
            if (message.role === "user") {
              return (
                <article key={message.id} className="message user">
                  <div className="user-bubble">{message.content}</div>
                </article>
              );
            }

            const waitingForImage = message.tools.some(
              (tool) => tool.name === "generate_image" && tool.status === "running",
            );
            const showThinking =
              message.pending && !message.content && message.images.length === 0;

            return (
              <article
                key={message.id}
                className={`message assistant${message.pending ? " is-pending" : ""}`}
              >
                <div className="avatar" aria-hidden="true">
                  瑠
                </div>
                <div className="assistant-body">
                  <ToolChips tools={message.tools} uiLang={uiLang} strings={strings} />

                  {showThinking ? (
                    <div className="thinking-row" role="status" aria-live="polite">
                      <span className="thinking-dots" aria-hidden="true">
                        <span />
                        <span />
                        <span />
                      </span>
                      <span>{waitingForImage ? strings.generatingImage : strings.thinking}</span>
                    </div>
                  ) : null}

                  {message.content ? (
                    <Markdown
                      content={message.content}
                      copyLabel={strings.copyCode}
                      copiedLabel={strings.copied}
                    />
                  ) : null}

                  {message.images.map((image) => (
                    <figure key={image.id} className="generated-image">
                      <a
                        className="generated-image-link"
                        href={image.url}
                        target="_blank"
                        rel="noopener noreferrer"
                        aria-label={`${strings.openSource}: ${image.prompt}`}
                      >
                        {/* eslint-disable-next-line @next/next/no-img-element */}
                        <img
                          src={image.url}
                          alt={image.prompt}
                          width={image.width}
                          height={image.height}
                          loading="lazy"
                        />
                      </a>
                      <figcaption>
                        <span className="image-caption-text">
                          <span className="image-caption-label">{strings.imagePromptLabel}</span>
                          {image.prompt}
                        </span>
                        <a
                          className="image-download"
                          href={image.url}
                          download={`ruri-${image.id}.png`}
                        >
                          <Download size={14} aria-hidden="true" />
                          {strings.downloadImage}
                        </a>
                      </figcaption>
                    </figure>
                  ))}

                  <SourceList sources={message.sources} strings={strings} />

                  {message.error ? (
                    <div className="message-error" role="alert">
                      <AlertTriangle size={16} aria-hidden="true" />
                      <div className="message-error-body">
                        <p>{message.error}</p>
                        {isLast && canRetry ? (
                          <button type="button" className="retry-button" onClick={onRetry}>
                            <RotateCcw size={13} aria-hidden="true" />
                            {strings.retry}
                          </button>
                        ) : null}
                      </div>
                    </div>
                  ) : null}
                </div>
              </article>
            );
          })}
        </div>
      )}
    </div>
  );
}
