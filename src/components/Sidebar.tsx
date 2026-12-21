"use client";

import { useMemo, useState } from "react";
import {
  MessageSquare,
  Plus,
  Search,
  SlidersHorizontal,
  Trash2,
  X,
} from "lucide-react";
import type { ConversationSummary, Health } from "@/lib/types";
import type { UiStrings } from "@/lib/i18n";

interface SidebarProps {
  open: boolean;
  onClose: () => void;
  conversations: ConversationSummary[];
  activeId: string | null;
  strings: UiStrings;
  uiLang: "en" | "ja";
  health: Health | null;
  onNewChat: () => void;
  onSelect: (id: string) => void;
  onDelete: (id: string) => void;
  onOpenSettings: () => void;
  onUiLanguageChange: (language: "en" | "ja") => void;
}

export function Sidebar({
  open,
  onClose,
  conversations,
  activeId,
  strings,
  uiLang,
  health,
  onNewChat,
  onSelect,
  onDelete,
  onOpenSettings,
  onUiLanguageChange,
}: SidebarProps) {
  const [query, setQuery] = useState("");

  const groups = useMemo(() => {
    const needle = query.trim().toLowerCase();
    const filtered = needle
      ? conversations.filter((conversation) => conversation.title.toLowerCase().includes(needle))
      : conversations;
    const startOfToday = new Date();
    startOfToday.setHours(0, 0, 0, 0);
    const today: ConversationSummary[] = [];
    const earlier: ConversationSummary[] = [];
    for (const conversation of filtered) {
      const timestamp = new Date(conversation.updated_at).getTime();
      if (!Number.isNaN(timestamp) && timestamp >= startOfToday.getTime()) {
        today.push(conversation);
      } else {
        earlier.push(conversation);
      }
    }
    return [
      { label: strings.today, items: today },
      { label: strings.earlier, items: earlier },
    ];
  }, [conversations, query, strings.earlier, strings.today]);

  const hasFiltered = groups.some((group) => group.items.length > 0);

  function handleDelete(conversation: ConversationSummary) {
    if (window.confirm(strings.confirmDeleteChat)) {
      onDelete(conversation.id);
    }
  }

  return (
    <aside
      className={`sidebar${open ? " open" : ""}`}
      aria-label={uiLang === "ja" ? "チャット履歴" : "Chat history"}
    >
      <div className="sidebar-head">
        <div className="brand">
          <div className="brand-mark" aria-hidden="true">
            瑠
          </div>
          <div className="brand-copy">
            <div className="brand-name">
              Ruri <span className="brand-kanji">瑠璃</span>
            </div>
            <div className="brand-tagline">{strings.brandTagline}</div>
          </div>
        </div>
        <button
          type="button"
          className="icon-button sidebar-close"
          onClick={onClose}
          aria-label={strings.close}
          title={strings.close}
        >
          <X size={18} />
        </button>
      </div>

      <button type="button" className="new-chat-button" onClick={onNewChat}>
        <Plus size={17} aria-hidden="true" />
        <span>{strings.newChat}</span>
        <kbd>⌘K</kbd>
      </button>

      <div className="search-box">
        <Search size={15} aria-hidden="true" />
        <input
          type="search"
          value={query}
          onChange={(event) => setQuery(event.target.value)}
          placeholder={strings.searchChats}
          aria-label={strings.searchChats}
        />
      </div>

      <nav className="conversation-nav" aria-label={uiLang === "ja" ? "会話一覧" : "Conversations"}>
        {!hasFiltered ? (
          <p className="sidebar-empty">
            {conversations.length === 0 ? strings.noChats : strings.noChatsFound}
          </p>
        ) : (
          groups.map((group) =>
            group.items.length > 0 ? (
              <section key={group.label} className="conversation-group">
                <h2 className="conversation-group-title">{group.label}</h2>
                <ul className="conversation-list">
                  {group.items.map((conversation) => {
                    const active = conversation.id === activeId;
                    return (
                      <li
                        key={conversation.id}
                        className={`conversation-item${active ? " active" : ""}`}
                      >
                        <button
                          type="button"
                          className="conversation-main"
                          onClick={() => onSelect(conversation.id)}
                          aria-current={active ? "true" : undefined}
                          title={conversation.title}
                        >
                          <MessageSquare size={15} aria-hidden="true" />
                          <span className="conversation-title">{conversation.title}</span>
                        </button>
                        <button
                          type="button"
                          className="conversation-delete"
                          onClick={() => handleDelete(conversation)}
                          aria-label={`${strings.confirmDeleteChat} ${conversation.title}`}
                          title={strings.confirmDeleteChat}
                        >
                          <Trash2 size={14} />
                        </button>
                      </li>
                    );
                  })}
                </ul>
              </section>
            ) : null,
          )
        )}
      </nav>

      <div className="sidebar-foot">
        <div className="model-status">
          <span
            className={`status-dot ${health?.llm_online ? "online" : "offline"}`}
            aria-hidden="true"
          />
          <div className="model-status-copy">
            <div className="model-status-title">{strings.modelLocal}</div>
            <div className="model-status-sub">
              {health === null
                ? strings.modelChecking
                : health.llm_online
                  ? strings.modelLabel
                  : strings.modelOffline}
            </div>
          </div>
        </div>

        <button type="button" className="settings-button" onClick={onOpenSettings}>
          <SlidersHorizontal size={16} aria-hidden="true" />
          <span>{strings.settings}</span>
        </button>

        <div
          className="ui-lang-toggle"
          role="group"
          aria-label={strings.interfaceLanguage}
        >
          <button
            type="button"
            className={uiLang === "en" ? "active" : ""}
            onClick={() => onUiLanguageChange("en")}
            aria-pressed={uiLang === "en"}
          >
            EN
          </button>
          <button
            type="button"
            className={uiLang === "ja" ? "active" : ""}
            onClick={() => onUiLanguageChange("ja")}
            aria-pressed={uiLang === "ja"}
          >
            日本語
          </button>
        </div>
      </div>
    </aside>
  );
}
