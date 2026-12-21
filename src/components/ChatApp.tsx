"use client";

import { useEffect, useMemo, useRef, useState } from "react";
import { AlertTriangle, Menu, Plus, X } from "lucide-react";
import {
  ApiError,
  deleteConversation,
  deleteDocument,
  generateImageRequest,
  getConversation,
  getHealth,
  getPreferences,
  isAbortError,
  listConversations,
  listDocuments,
  streamChat,
  toMessage,
  updatePreferences,
  uploadDocument,
} from "@/lib/api";
import { en, resolveUiLanguage, stringsFor } from "@/lib/i18n";
import {
  DEFAULT_PREFERENCES,
  type AspectRatio,
  type ConversationSummary,
  type DocumentInfo,
  type Health,
  type Message,
  type Persona,
  type Preferences,
  type WebMode,
} from "@/lib/types";
import { ChatView } from "./ChatView";
import { Composer } from "./Composer";
import { SettingsModal } from "./SettingsModal";
import { Sidebar } from "./Sidebar";

const MAX_FILES = 3;
const MAX_FILE_BYTES = 20 * 1024 * 1024;
const ALLOWED_EXTENSIONS = [".pdf", ".md", ".markdown", ".txt", ".csv", ".json"];

interface LastPrompt {
  text: string;
  attachedDocs: DocumentInfo[];
}

function upsertSourceList(existing: Message["sources"], incoming: Message["sources"]) {
  const map = new Map(existing.map((source) => [source.id, source]));
  for (const source of incoming) {
    map.set(source.id, source);
  }
  return Array.from(map.values());
}

function upsertConversationList(
  list: ConversationSummary[],
  id: string,
  title: string,
): ConversationSummary[] {
  const now = new Date().toISOString();
  const existing = list.find((item) => item.id === id);
  if (existing) {
    return list
      .map((item) =>
        item.id === id
          ? { ...item, title: title || item.title, updated_at: now }
          : item,
      )
      .sort((a, b) => b.updated_at.localeCompare(a.updated_at));
  }
  const created: ConversationSummary = { id, title, created_at: now, updated_at: now };
  return [created, ...list];
}

function setConversationParam(id: string | null) {
  if (typeof window === "undefined") {
    return;
  }
  const url = new URL(window.location.href);
  if (id) {
    url.searchParams.set("c", id);
  } else {
    url.searchParams.delete("c");
  }
  window.history.replaceState(null, "", url.toString());
}

export function ChatApp() {
  const [prefs, setPrefs] = useState<Preferences>(DEFAULT_PREFERENCES);
  const [webMode, setWebMode] = useState<WebMode>(DEFAULT_PREFERENCES.web_search);
  const [persona, setPersona] = useState<Persona>(DEFAULT_PREFERENCES.persona);
  const [uiLang, setUiLang] = useState<"en" | "ja">("en");
  const [conversations, setConversations] = useState<ConversationSummary[]>([]);
  const [activeId, setActiveId] = useState<string | null>(null);
  const [messages, setMessages] = useState<Message[]>([]);
  const [health, setHealth] = useState<Health | null>(null);
  const [documents, setDocuments] = useState<DocumentInfo[]>([]);
  const [pendingFiles, setPendingFiles] = useState<File[]>([]);
  const [mode, setMode] = useState<"chat" | "image">("chat");
  const [aspect, setAspect] = useState<AspectRatio>("1:1");
  const [sidebarOpen, setSidebarOpen] = useState(false);
  const [settingsOpen, setSettingsOpen] = useState(false);
  const [busy, setBusy] = useState(false);
  const [streaming, setStreaming] = useState(false);
  const [uploading, setUploading] = useState(false);
  const [loadingConversation, setLoadingConversation] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [lastPrompt, setLastPrompt] = useState<LastPrompt | null>(null);

  const streamSeqRef = useRef(0);
  const selectSeqRef = useRef(0);
  const abortRef = useRef<AbortController | null>(null);
  const strings = useMemo(() => stringsFor(uiLang), [uiLang]);
  const activeTitle = conversations.find((item) => item.id === activeId)?.title;

  function cancelStream() {
    streamSeqRef.current += 1;
    selectSeqRef.current += 1;
    if (abortRef.current) {
      abortRef.current.abort();
      abortRef.current = null;
    }
    setBusy(false);
    setStreaming(false);
    setUploading(false);
    setLoadingConversation(false);
  }

  async function refreshConversations() {
    try {
      setConversations(await listConversations());
    } catch {
      // Keep the current list when a background refresh fails.
    }
  }

  function applyPreferences(next: Preferences) {
    setPrefs(next);
    setWebMode(next.web_search);
    setPersona(next.persona);
    setUiLang(resolveUiLanguage(next.ui_language));
  }

  useEffect(() => {
    let cancelled = false;

    async function boot() {
      const [prefsResult, conversationsResult, healthResult, documentsResult] =
        await Promise.allSettled([
          getPreferences(),
          listConversations(),
          getHealth(),
          listDocuments(),
        ]);
      if (cancelled) {
        return;
      }
      if (prefsResult.status === "fulfilled") {
        applyPreferences(prefsResult.value);
      }
      if (conversationsResult.status === "fulfilled") {
        setConversations(conversationsResult.value);
      }
      if (documentsResult.status === "fulfilled") {
        setDocuments(documentsResult.value);
      }
      if (healthResult.status === "fulfilled") {
        setHealth(healthResult.value);
      } else {
        setHealth({
          status: "degraded",
          llm_online: false,
          model: "",
          models_served: [],
          embedding_model: "",
          web_search: "",
          image_backend: "",
          features: {
            streaming: true,
            rag: true,
            web_search: true,
            agent_tools: true,
            image_generation: true,
            bilingual: ["en", "ja"],
          },
        });
      }

      const initialId = new URLSearchParams(window.location.search).get("c");
      if (initialId && !cancelled) {
        const ticket = ++selectSeqRef.current;
        setActiveId(initialId);
        setLoadingConversation(true);
        try {
          const conversation = await getConversation(initialId);
          if (!cancelled && ticket === selectSeqRef.current) {
            setMessages(toMessage(conversation));
          }
        } catch (err) {
          if (!cancelled && ticket === selectSeqRef.current) {
            const bootStrings = stringsFor(
              resolveUiLanguage(prefsResult.status === "fulfilled" ? prefsResult.value.ui_language : "auto"),
            );
            setActiveId(null);
            setConversationParam(null);
            setError(
              err instanceof ApiError && err.status === 404
                ? bootStrings.errorConversationNotFound
                : bootStrings.errorGeneric,
            );
          }
        } finally {
          if (!cancelled && ticket === selectSeqRef.current) {
            setLoadingConversation(false);
          }
        }
      }
    }

    void boot();

    const poll = window.setInterval(() => {
      getHealth()
        .then((next) => {
          if (!cancelled) setHealth(next);
        })
        .catch(() => {
          if (!cancelled) {
            setHealth((prev) =>
              prev
                ? { ...prev, status: "degraded", llm_online: false }
                : {
                    status: "degraded",
                    llm_online: false,
                    model: "",
                    models_served: [],
                    embedding_model: "",
                    web_search: "",
                    image_backend: "",
                    features: {
                      streaming: true,
                      rag: true,
                      web_search: true,
                      agent_tools: true,
                      image_generation: true,
                      bilingual: ["en", "ja"],
                    },
                  },
            );
          }
        });
    }, 30000);

    return () => {
      cancelled = true;
      window.clearInterval(poll);
    };
    // Boot runs once on mount.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  useEffect(() => {
    const root = document.documentElement;
    if (prefs.theme === "system") {
      root.removeAttribute("data-theme");
    } else {
      root.setAttribute("data-theme", prefs.theme);
    }
  }, [prefs.theme]);

  useEffect(() => {
    document.documentElement.lang = uiLang;
  }, [uiLang]);

  useEffect(() => {
    function handleKey(event: KeyboardEvent) {
      if ((event.metaKey || event.ctrlKey) && event.key.toLowerCase() === "k") {
        event.preventDefault();
        setSettingsOpen(false);
        cancelStream();
        setActiveId(null);
        setConversationParam(null);
        setMessages([]);
        setError(null);
        setMode("chat");
        setPendingFiles([]);
        setLastPrompt(null);
        setSidebarOpen(false);
      } else if (event.key === "Escape" && sidebarOpen) {
        setSidebarOpen(false);
      }
    }
    window.addEventListener("keydown", handleKey);
    return () => window.removeEventListener("keydown", handleKey);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [sidebarOpen]);

  function handleNewChat() {
    cancelStream();
    setActiveId(null);
    setConversationParam(null);
    setMessages([]);
    setError(null);
    setMode("chat");
    setPendingFiles([]);
    setLastPrompt(null);
    setSidebarOpen(false);
  }

  async function handleSelectConversation(id: string) {
    cancelStream();
    const ticket = ++selectSeqRef.current;
    setSidebarOpen(false);
    setActiveId(id);
    setConversationParam(id);
    setMessages([]);
    setError(null);
    setLastPrompt(null);
    setLoadingConversation(true);
    try {
      const conversation = await getConversation(id);
      if (ticket === selectSeqRef.current) {
        setMessages(toMessage(conversation));
      }
    } catch (err) {
      if (ticket === selectSeqRef.current) {
        if (err instanceof ApiError && err.status === 404) {
          setActiveId(null);
          setConversationParam(null);
          setError(strings.errorConversationNotFound);
        } else {
          setError(err instanceof Error && err.message ? err.message : strings.errorGeneric);
        }
      }
    } finally {
      if (ticket === selectSeqRef.current) {
        setLoadingConversation(false);
      }
    }
  }

  async function handleDeleteConversation(id: string) {
    try {
      await deleteConversation(id);
      setConversations((prev) => prev.filter((item) => item.id !== id));
      if (id === activeId) {
        cancelStream();
        setActiveId(null);
        setConversationParam(null);
        setMessages([]);
        setLastPrompt(null);
      }
    } catch (err) {
      setError(err instanceof Error && err.message ? err.message : strings.errorGeneric);
    }
  }

  async function handleSavePreferences(next: Preferences) {
    const saved = await updatePreferences(next);
    applyPreferences({ ...next, ...saved });
  }

  async function handleUiLanguageChange(language: "en" | "ja") {
    const previous = uiLang;
    setUiLang(language);
    setPrefs((prev) => ({ ...prev, ui_language: language }));
    try {
      const saved = await updatePreferences({ ui_language: language });
      setPrefs((prev) => ({ ...prev, ui_language: saved.ui_language }));
    } catch {
      setUiLang(previous);
      setPrefs((prev) => ({ ...prev, ui_language: previous }));
    }
  }

  async function handleUploadDocument(file: File) {
    const uploaded = await uploadDocument(file);
    setDocuments((prev) => [uploaded, ...prev.filter((item) => item.id !== uploaded.id)]);
  }

  async function handleDeleteDocument(id: string) {
    await deleteDocument(id);
    setDocuments((prev) => prev.filter((item) => item.id !== id));
  }

  function handleFilesAdd(files: File[]) {
    const next = [...pendingFiles];
    let problem: string | null = null;
    for (const file of files) {
      const lower = file.name.toLowerCase();
      const allowed = ALLOWED_EXTENSIONS.some((extension) => lower.endsWith(extension));
      if (!allowed || file.size > MAX_FILE_BYTES) {
        problem = `${file.name}: ${strings.uploadLimit}`;
        continue;
      }
      if (next.length >= MAX_FILES) {
        problem = strings.uploadLimit;
        continue;
      }
      if (next.some((item) => item.name === file.name && item.size === file.size)) {
        continue;
      }
      next.push(file);
    }
    setPendingFiles(next);
    setError(problem);
  }

  function handleFileRemove(index: number) {
    setPendingFiles((prev) => prev.filter((_, position) => position !== index));
  }

  function translateStreamError(message: string, code?: string): string {
    if (code === "conversation_not_found") {
      return strings.errorConversationNotFound;
    }
    if (message === en.errorOffline) {
      return strings.errorOffline;
    }
    return message || strings.errorGeneric;
  }

  async function runChat(text: string, attachedDocs: DocumentInfo[], retry = false) {
    const seq = ++streamSeqRef.current;
    const controller = new AbortController();
    abortRef.current = controller;
    const stamp = Date.now();
    const tempUserId = `local-user-${seq}-${stamp}`;
    const tempAssistantId = `local-assistant-${seq}-${stamp}`;
    let assistantId = tempAssistantId;
    let finished = false;

    const userMessage: Message = {
      id: tempUserId,
      role: "user",
      content: text,
      sources: [],
      tools: [],
      images: [],
    };
    const assistantMessage: Message = {
      id: tempAssistantId,
      role: "assistant",
      content: "",
      sources: [],
      tools: [],
      images: [],
      pending: true,
    };

    setMessages((prev) => {
      let base = prev;
      if (retry) {
        let cut = prev.length - 1;
        while (cut >= 0 && prev[cut].role === "assistant") {
          cut -= 1;
        }
        base = prev.slice(0, cut + 1);
        const last = base[base.length - 1];
        if (last && last.role === "user" && last.content === text) {
          base = base.slice(0, -1);
        }
      }
      return [...base, userMessage, assistantMessage];
    });
    setBusy(true);
    setStreaming(true);
    setError(null);
    setLastPrompt({ text, attachedDocs });

    const patchAssistant = (patch: (message: Message) => Message) => {
      if (seq !== streamSeqRef.current) {
        return;
      }
      setMessages((prev) =>
        prev.map((message) => (message.id === assistantId ? patch(message) : message)),
      );
    };

    try {
      await streamChat(
        {
          conversation_id: activeId,
          message: text,
          web_search: webMode,
          language: prefs.language,
          persona,
          attachments: attachedDocs.map((doc) => ({
            filename: doc.filename,
            size_bytes: doc.size_bytes,
          })),
        },
        (event) => {
          if (seq !== streamSeqRef.current) {
            return;
          }
          if (event.type === "meta") {
            setActiveId(event.conversation_id);
            setConversationParam(event.conversation_id);
            setMessages((prev) =>
              prev.map((message) =>
                message.id === tempUserId
                  ? { ...message, conversation_id: event.conversation_id }
                  : message,
              ),
            );
            setConversations((prev) =>
              upsertConversationList(prev, event.conversation_id, event.title),
            );
          } else if (event.type === "token") {
            patchAssistant((message) => ({ ...message, content: message.content + event.delta }));
          } else if (event.type === "sources") {
            patchAssistant((message) => ({
              ...message,
              sources: upsertSourceList(message.sources, event.sources),
            }));
          } else if (event.type === "tool") {
            patchAssistant((message) => {
              const trace = {
                id: event.id,
                name: event.name,
                status: event.status,
                summary: event.summary,
                input: event.input,
              };
              const exists = message.tools.some((tool) => tool.id === event.id);
              return {
                ...message,
                tools: exists
                  ? message.tools.map((tool) => (tool.id === event.id ? trace : tool))
                  : [...message.tools, trace],
              };
            });
          } else if (event.type === "image") {
            patchAssistant((message) => {
              if (message.images.some((image) => image.id === event.image.id)) {
                return message;
              }
              return { ...message, images: [...message.images, event.image] };
            });
          } else if (event.type === "done") {
            finished = true;
            const previousId = assistantId;
            assistantId = event.message_id;
            setMessages((prev) =>
              prev.map((message) =>
                message.id === previousId
                  ? {
                      ...message,
                      id: event.message_id,
                      conversation_id: event.conversation_id,
                      pending: false,
                    }
                  : message,
              ),
            );
            setActiveId(event.conversation_id);
            setConversationParam(event.conversation_id);
            setConversations((prev) =>
              upsertConversationList(prev, event.conversation_id, event.title),
            );
            void refreshConversations();
          } else if (event.type === "error") {
            if (event.code === "conversation_not_found") {
              setActiveId(null);
              setConversationParam(null);
            }
            patchAssistant((message) => ({
              ...message,
              pending: false,
              error: translateStreamError(event.message, event.code),
            }));
          }
        },
        controller.signal,
      );

      if (seq === streamSeqRef.current && !finished) {
        patchAssistant((message) => ({ ...message, pending: false }));
      }
    } catch (err) {
      if (seq !== streamSeqRef.current) {
        return;
      }
      if (isAbortError(err)) {
        setMessages((prev) => {
          const assistant = prev.find((message) => message.id === assistantId);
          if (
            assistant &&
            !assistant.content &&
            assistant.images.length === 0 &&
            assistant.tools.length === 0
          ) {
            return prev.filter((message) => message.id !== assistantId);
          }
          return prev.map((message) =>
            message.id === assistantId ? { ...message, pending: false } : message,
          );
        });
      } else {
        const detail = err instanceof Error && err.message ? err.message : strings.errorGeneric;
        patchAssistant((message) => ({
          ...message,
          pending: false,
          error: detail,
        }));
      }
    } finally {
      if (seq === streamSeqRef.current) {
        setBusy(false);
        setStreaming(false);
        abortRef.current = null;
      }
    }
  }

  async function runImageGeneration(prompt: string) {
    const seq = ++streamSeqRef.current;
    const controller = new AbortController();
    abortRef.current = controller;
    const stamp = Date.now();
    const tempUserId = `local-image-user-${seq}-${stamp}`;
    const tempAssistantId = `local-image-assistant-${seq}-${stamp}`;
    const toolId = `image-tool-${seq}`;

    const userMessage: Message = {
      id: tempUserId,
      role: "user",
      content: prompt,
      sources: [],
      tools: [],
      images: [],
    };
    const assistantMessage: Message = {
      id: tempAssistantId,
      role: "assistant",
      content: "",
      sources: [],
      tools: [
        {
          id: toolId,
          name: "generate_image",
          status: "running",
          input: { prompt, aspect_ratio: aspect },
        },
      ],
      images: [],
      pending: true,
    };

    setMessages((prev) => [...prev, userMessage, assistantMessage]);
    setBusy(true);
    setStreaming(true);
    setError(null);
    setLastPrompt(null);

    try {
      const result = await generateImageRequest(
        { prompt, aspect_ratio: aspect, conversation_id: activeId },
        controller.signal,
      );
      if (seq !== streamSeqRef.current) {
        return;
      }
      setActiveId(result.conversation_id);
      setConversationParam(result.conversation_id);
      setConversations((prev) =>
        upsertConversationList(prev, result.conversation_id, result.title),
      );
      setMessages((prev) =>
        prev.map((message) => {
          if (message.id === tempUserId) {
            return { ...message, conversation_id: result.conversation_id };
          }
          if (message.id === tempAssistantId) {
            return {
              ...message,
              id: result.message_id,
              conversation_id: result.conversation_id,
              pending: false,
              tools: message.tools.map((tool) =>
                tool.id === toolId
                  ? { ...tool, status: "done" as const, summary: "Image generated" }
                  : tool,
              ),
              images: [result.image],
            };
          }
          return message;
        }),
      );
      void refreshConversations();
    } catch (err) {
      if (seq !== streamSeqRef.current) {
        return;
      }
      if (isAbortError(err)) {
        setMessages((prev) => prev.filter((message) => message.id !== tempAssistantId));
      } else {
        const detail =
          err instanceof Error && err.message ? err.message : strings.errorImage;
        setMessages((prev) =>
          prev.map((message) =>
            message.id === tempAssistantId
              ? {
                  ...message,
                  pending: false,
                  error: `${strings.errorImage} ${detail}`,
                  tools: message.tools.map((tool) =>
                    tool.id === toolId ? { ...tool, status: "error" as const } : tool,
                  ),
                }
              : message,
          ),
        );
      }
    } finally {
      if (seq === streamSeqRef.current) {
        setBusy(false);
        setStreaming(false);
        abortRef.current = null;
      }
    }
  }

  async function handleSend(text: string): Promise<boolean> {
    if (busy) {
      return false;
    }
    if (mode === "image") {
      void runImageGeneration(text);
      return true;
    }

    const attachedDocs: DocumentInfo[] = [];
    if (pendingFiles.length > 0) {
      setUploading(true);
      setError(null);
      for (const file of pendingFiles) {
        try {
          const uploaded = await uploadDocument(file);
          attachedDocs.push(uploaded);
          setDocuments((prev) => [uploaded, ...prev.filter((item) => item.id !== uploaded.id)]);
          setPendingFiles((prev) =>
            prev.filter((item) => !(item.name === file.name && item.size === file.size)),
          );
        } catch (err) {
          const detail = err instanceof Error && err.message ? ` ${err.message}` : "";
          setError(`${strings.errorUpload}${detail}`);
          setUploading(false);
          return false;
        }
      }
      setUploading(false);
    }

    void runChat(text, attachedDocs);
    return true;
  }

  function handleStop() {
    abortRef.current?.abort();
  }

  function handleRetry() {
    if (busy || !lastPrompt) {
      return;
    }
    void runChat(lastPrompt.text, lastPrompt.attachedDocs, true);
  }

  function handleSuggestion(prompt: string) {
    if (busy) {
      return;
    }
    void runChat(prompt, []);
  }

  function handleWebModeChange(next: WebMode) {
    setWebMode(next);
    updatePreferences({ web_search: next })
      .then((saved) => setPrefs((prev) => ({ ...prev, web_search: saved.web_search })))
      .catch(() => {
        // The composer chip still works for this session if persisting fails.
      });
  }

  const statusLabel =
    health === null
      ? strings.modelChecking
      : health.llm_online
        ? strings.modelLocal
        : strings.modelOffline;
  const statusClass =
    health === null ? "checking" : health.llm_online ? "online" : "offline";

  return (
    <div className="app-shell">
      <Sidebar
        open={sidebarOpen}
        onClose={() => setSidebarOpen(false)}
        conversations={conversations}
        activeId={activeId}
        strings={strings}
        uiLang={uiLang}
        health={health}
        onNewChat={handleNewChat}
        onSelect={(id) => void handleSelectConversation(id)}
        onDelete={(id) => void handleDeleteConversation(id)}
        onOpenSettings={() => {
          setSidebarOpen(false);
          setSettingsOpen(true);
        }}
        onUiLanguageChange={(language) => void handleUiLanguageChange(language)}
      />
      {sidebarOpen ? (
        <div
          className="sidebar-scrim"
          aria-hidden="true"
          onClick={() => setSidebarOpen(false)}
        />
      ) : null}

      <main className="main-area">
        <header className="topbar">
          <button
            type="button"
            className="icon-button mobile-menu"
            onClick={() => setSidebarOpen(true)}
            aria-label={strings.menu}
            title={strings.menu}
          >
            <Menu size={19} />
          </button>
          <div className="topbar-title">{activeTitle || strings.newChat}</div>
          <span className={`status-pill ${statusClass}`} title={statusLabel}>
            <span className={`status-dot ${statusClass}`} aria-hidden="true" />
            <span className="status-pill-label">{statusLabel}</span>
          </span>
          <button
            type="button"
            className="icon-button mobile-new"
            onClick={handleNewChat}
            aria-label={strings.newChat}
            title={strings.newChat}
          >
            <Plus size={19} />
          </button>
        </header>

        {error ? (
          <div className="error-banner" role="alert">
            <AlertTriangle size={16} aria-hidden="true" />
            <span className="error-banner-text">{error}</span>
            <button
              type="button"
              className="icon-button"
              onClick={() => setError(null)}
              aria-label={strings.close}
              title={strings.close}
            >
              <X size={15} />
            </button>
          </div>
        ) : null}

        <ChatView
          messages={messages}
          strings={strings}
          uiLang={uiLang}
          loading={busy}
          loadingConversation={loadingConversation}
          canRetry={!busy && lastPrompt !== null}
          onSuggestion={handleSuggestion}
          onRetry={handleRetry}
        />

        <Composer
          strings={strings}
          busy={busy}
          streaming={streaming}
          uploading={uploading}
          mode={mode}
          onModeChange={setMode}
          webMode={webMode}
          onWebModeChange={handleWebModeChange}
          aspect={aspect}
          onAspectChange={setAspect}
          pendingFiles={pendingFiles}
          onFilesAdd={handleFilesAdd}
          onFileRemove={handleFileRemove}
          onSend={handleSend}
          onStop={handleStop}
        />
      </main>

      {settingsOpen ? (
        <SettingsModal
          strings={strings}
          prefs={prefs}
          documents={documents}
          onClose={() => setSettingsOpen(false)}
          onSave={handleSavePreferences}
          onUploadDocument={handleUploadDocument}
          onDeleteDocument={handleDeleteDocument}
        />
      ) : null}
    </div>
  );
}
