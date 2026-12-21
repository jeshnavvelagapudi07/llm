"use client";

import { useEffect, useRef, useState } from "react";
import {
  ArrowUp,
  FileText,
  Globe,
  ImageIcon,
  LoaderCircle,
  MessageCircle,
  Paperclip,
  Square,
  Upload,
  X,
} from "lucide-react";
import type { AspectRatio, WebMode } from "@/lib/types";
import type { UiStrings } from "@/lib/i18n";

interface ComposerProps {
  strings: UiStrings;
  busy: boolean;
  streaming: boolean;
  uploading: boolean;
  mode: "chat" | "image";
  onModeChange: (mode: "chat" | "image") => void;
  webMode: WebMode;
  onWebModeChange: (mode: WebMode) => void;
  aspect: AspectRatio;
  onAspectChange: (aspect: AspectRatio) => void;
  pendingFiles: File[];
  onFilesAdd: (files: File[]) => void;
  onFileRemove: (index: number) => void;
  onSend: (text: string) => Promise<boolean>;
  onStop: () => void;
}

const ASPECTS: AspectRatio[] = ["1:1", "16:9", "9:16", "4:3", "3:4"];
const NEXT_WEB_MODE: Record<WebMode, WebMode> = {
  auto: "on",
  on: "off",
  off: "auto",
};

export function Composer({
  strings,
  busy,
  streaming,
  uploading,
  mode,
  onModeChange,
  webMode,
  onWebModeChange,
  aspect,
  onAspectChange,
  pendingFiles,
  onFilesAdd,
  onFileRemove,
  onSend,
  onStop,
}: ComposerProps) {
  const [text, setText] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [dragActive, setDragActive] = useState(false);
  const textareaRef = useRef<HTMLTextAreaElement | null>(null);
  const fileInputRef = useRef<HTMLInputElement | null>(null);

  useEffect(() => {
    const element = textareaRef.current;
    if (!element) {
      return;
    }
    element.style.height = "auto";
    element.style.height = `${Math.min(element.scrollHeight, 200)}px`;
  }, [text, mode]);

  const webLabels: Record<WebMode, string> = {
    auto: strings.webAuto,
    on: strings.webOn,
    off: strings.webOff,
  };

  async function handleSubmit() {
    const trimmed = text.trim();
    if (!trimmed || busy || submitting) {
      return;
    }
    setSubmitting(true);
    try {
      const accepted = await onSend(trimmed);
      if (accepted) {
        setText((current) => (current === text ? "" : current));
      }
    } finally {
      setSubmitting(false);
    }
  }

  function handleFileInput(event: React.ChangeEvent<HTMLInputElement>) {
    const files = Array.from(event.target.files || []);
    if (files.length) {
      onFilesAdd(files);
    }
    event.target.value = "";
  }

  function handleDrop(event: React.DragEvent<HTMLDivElement>) {
    event.preventDefault();
    setDragActive(false);
    if (mode !== "chat" || busy) {
      return;
    }
    const files = Array.from(event.dataTransfer.files || []);
    if (files.length) {
      onFilesAdd(files);
    }
  }

  function handleKeyDown(event: React.KeyboardEvent<HTMLTextAreaElement>) {
    if (event.key === "Enter" && !event.shiftKey && !event.nativeEvent.isComposing) {
      event.preventDefault();
      void handleSubmit();
    }
  }

  const disabledSend = !text.trim() || busy || submitting;
  const imagePlaceholder = mode === "image" ? strings.imagePlaceholder : strings.composerPlaceholder;

  return (
    <footer className="composer-dock">
      <div
        className={`composer-shell${dragActive ? " is-dragging" : ""}`}
        onDragOver={(event) => {
          if (mode === "chat" && !busy) {
            event.preventDefault();
            setDragActive(true);
          }
        }}
        onDragLeave={() => setDragActive(false)}
        onDrop={handleDrop}
      >
        {dragActive ? (
          <div className="composer-drop" aria-hidden="true">
            <Upload size={18} />
            <span>{strings.dropFiles}</span>
          </div>
        ) : null}

        {pendingFiles.length > 0 ? (
          <div className="pending-files" aria-label={strings.attach}>
            {pendingFiles.map((file, index) => (
              <span className="file-chip" key={`${file.name}-${file.size}`}>
                <FileText size={14} aria-hidden="true" />
                <span className="file-chip-name">{file.name}</span>
                <button
                  type="button"
                  className="file-chip-remove"
                  onClick={() => onFileRemove(index)}
                  aria-label={`${strings.removeFile}: ${file.name}`}
                  title={strings.removeFile}
                  disabled={busy}
                >
                  <X size={13} />
                </button>
              </span>
            ))}
          </div>
        ) : null}

        {uploading ? (
          <div className="uploading-note" role="status">
            <LoaderCircle className="spin" size={14} aria-hidden="true" />
            <span>{strings.uploadingFiles}</span>
          </div>
        ) : null}

        <textarea
          ref={textareaRef}
          className="composer-input"
          value={text}
          onChange={(event) => setText(event.target.value)}
          onKeyDown={handleKeyDown}
          placeholder={imagePlaceholder}
          rows={1}
          maxLength={8000}
          aria-label={imagePlaceholder}
          autoComplete="off"
        />

        <div className="composer-controls">
          <div className="composer-left">
            {mode === "chat" ? (
              <>
                <button
                  type="button"
                  className="composer-icon-button"
                  onClick={() => fileInputRef.current?.click()}
                  aria-label={strings.attach}
                  title={`${strings.attach} — ${strings.uploadLimit}`}
                  disabled={busy || uploading}
                >
                  <Paperclip size={18} />
                </button>
                <input
                  ref={fileInputRef}
                  type="file"
                  className="sr-only"
                  multiple
                  accept=".pdf,.md,.markdown,.txt,.csv,.json,application/pdf,text/plain,text/markdown"
                  onChange={handleFileInput}
                />
              </>
            ) : null}

            <div className="mode-switch" role="group" aria-label="Response mode">
              <button
                type="button"
                className={mode === "chat" ? "active" : ""}
                onClick={() => onModeChange("chat")}
                aria-pressed={mode === "chat"}
                disabled={busy}
              >
                <MessageCircle size={15} aria-hidden="true" />
                <span>{strings.modeChat}</span>
              </button>
              <button
                type="button"
                className={mode === "image" ? "active" : ""}
                onClick={() => onModeChange("image")}
                aria-pressed={mode === "image"}
                disabled={busy}
              >
                <ImageIcon size={15} aria-hidden="true" />
                <span>{strings.modeImage}</span>
              </button>
            </div>

            {mode === "chat" ? (
              <button
                type="button"
                className={`web-chip web-${webMode}`}
                data-mode={webMode}
                onClick={() => onWebModeChange(NEXT_WEB_MODE[webMode])}
                aria-label={`${strings.webModeLabel}: ${webLabels[webMode]}`}
                title={strings.webModeLabel}
                disabled={busy}
              >
                <Globe size={15} aria-hidden="true" />
                <span>{webLabels[webMode]}</span>
              </button>
            ) : (
              <label className="aspect-select">
                <span className="sr-only">{strings.aspectRatio}</span>
                <select
                  value={aspect}
                  onChange={(event) => onAspectChange(event.target.value as AspectRatio)}
                  aria-label={strings.aspectRatio}
                  title={strings.aspectRatio}
                  disabled={busy}
                >
                  {ASPECTS.map((value) => (
                    <option key={value} value={value}>
                      {value}
                    </option>
                  ))}
                </select>
              </label>
            )}
          </div>

          <div className="composer-right">
            <span className="composer-hint" aria-hidden="true">
              {strings.composerHint}
            </span>
            {streaming ? (
              <button
                type="button"
                className="send-button stop"
                onClick={onStop}
                aria-label={strings.stop}
                title={strings.stop}
              >
                <Square size={15} fill="currentColor" />
              </button>
            ) : (
              <button
                type="button"
                className="send-button"
                onClick={() => void handleSubmit()}
                disabled={disabledSend}
                aria-label={strings.send}
                title={strings.send}
              >
                {busy && mode === "image" ? (
                  <LoaderCircle className="spin" size={18} aria-hidden="true" />
                ) : (
                  <ArrowUp size={19} aria-hidden="true" />
                )}
              </button>
            )}
          </div>
        </div>
      </div>
    </footer>
  );
}
