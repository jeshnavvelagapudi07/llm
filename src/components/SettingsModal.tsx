"use client";

import { useEffect, useRef, useState } from "react";
import {
  Check,
  FileText,
  FileUp,
  LoaderCircle,
  SlidersHorizontal,
  Trash2,
  X,
} from "lucide-react";
import type { DocumentInfo, Preferences } from "@/lib/types";
import { formatBytes, type UiStrings } from "@/lib/i18n";

interface SettingsModalProps {
  strings: UiStrings;
  prefs: Preferences;
  documents: DocumentInfo[];
  onClose: () => void;
  onSave: (next: Preferences) => Promise<void>;
  onUploadDocument: (file: File) => Promise<void>;
  onDeleteDocument: (id: string) => Promise<void>;
}

interface Option<T extends string> {
  value: T;
  label: string;
}

function Segmented<T extends string>({
  options,
  value,
  onChange,
  ariaLabel,
}: {
  options: Option<T>[];
  value: T;
  onChange: (value: T) => void;
  ariaLabel: string;
}) {
  return (
    <div className="segmented" role="group" aria-label={ariaLabel}>
      {options.map((option) => (
        <button
          key={option.value}
          type="button"
          className={option.value === value ? "active" : ""}
          onClick={() => onChange(option.value)}
          aria-pressed={option.value === value}
        >
          {option.label}
        </button>
      ))}
    </div>
  );
}

export function SettingsModal({
  strings,
  prefs,
  documents,
  onClose,
  onSave,
  onUploadDocument,
  onDeleteDocument,
}: SettingsModalProps) {
  const [draft, setDraft] = useState<Preferences>(prefs);
  const [tab, setTab] = useState<"assistant" | "documents">("assistant");
  const [saving, setSaving] = useState(false);
  const [saved, setSaved] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [uploading, setUploading] = useState(false);
  const [uploadedFlash, setUploadedFlash] = useState(false);
  const [docsDrag, setDocsDrag] = useState(false);
  const closeRef = useRef<HTMLButtonElement | null>(null);
  const fileInputRef = useRef<HTMLInputElement | null>(null);
  const onCloseRef = useRef(onClose);
  onCloseRef.current = onClose;

  useEffect(() => {
    const handleKey = (event: KeyboardEvent) => {
      if (event.key === "Escape") {
        onCloseRef.current();
      }
    };
    window.addEventListener("keydown", handleKey);
    const previousOverflow = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    closeRef.current?.focus();
    return () => {
      window.removeEventListener("keydown", handleKey);
      document.body.style.overflow = previousOverflow;
    };
  }, []);

  function update<K extends keyof Preferences>(key: K, value: Preferences[K]) {
    setDraft((previous) => ({ ...previous, [key]: value }));
    setSaved(false);
    setError(null);
  }

  async function handleSave() {
    setSaving(true);
    setError(null);
    setSaved(false);
    try {
      await onSave(draft);
      setSaved(true);
    } catch (err) {
      const detail = err instanceof Error ? err.message : "";
      setError(detail ? `${strings.errorSave} ${detail}` : strings.errorSave);
    } finally {
      setSaving(false);
    }
  }

  async function handleFiles(files: File[]) {
    if (!files.length) {
      return;
    }
    setError(null);
    setUploadedFlash(false);
    setUploading(true);
    try {
      for (const file of files) {
        await onUploadDocument(file);
      }
      setUploadedFlash(true);
    } catch (err) {
      const detail = err instanceof Error ? err.message : "";
      setError(detail ? `${strings.errorUpload} ${detail}` : strings.errorUpload);
    } finally {
      setUploading(false);
    }
  }

  function handleFileInput(event: React.ChangeEvent<HTMLInputElement>) {
    const files = Array.from(event.target.files || []);
    event.target.value = "";
    void handleFiles(files);
  }

  async function handleDeleteDocument(document: DocumentInfo) {
    if (!window.confirm(strings.confirmDeleteDocument)) {
      return;
    }
    setError(null);
    try {
      await onDeleteDocument(document.id);
    } catch (err) {
      setError(err instanceof Error ? err.message : strings.errorGeneric);
    }
  }

  const personas: { value: Preferences["persona"]; title: string; desc: string }[] = [
    {
      value: "default",
      title: strings.personaDefault,
      desc: strings.personaDefaultDesc,
    },
    {
      value: "tutor",
      title: strings.personaTutor,
      desc: strings.personaTutorDesc,
    },
    {
      value: "engineer",
      title: strings.personaEngineer,
      desc: strings.personaEngineerDesc,
    },
    {
      value: "japan",
      title: strings.personaJapan,
      desc: strings.personaJapanDesc,
    },
  ];

  return (
    <div
      className="modal-overlay"
      onMouseDown={(event) => {
        if (event.target === event.currentTarget) {
          onClose();
        }
      }}
    >
      <div
        className="modal"
        role="dialog"
        aria-modal="true"
        aria-labelledby="settings-title"
      >
        <header className="modal-header">
          <div>
            <h2 id="settings-title" className="modal-title">
              {strings.settingsTitle}
            </h2>
            <p className="modal-subtitle">{strings.settingsSubtitle}</p>
          </div>
          <button
            ref={closeRef}
            type="button"
            className="icon-button"
            onClick={onClose}
            aria-label={strings.close}
            title={strings.close}
          >
            <X size={19} />
          </button>
        </header>

        <div className="modal-tabs" role="tablist" aria-label={strings.settingsTitle}>
          <button
            type="button"
            role="tab"
            id="tab-assistant"
            aria-selected={tab === "assistant"}
            aria-controls="panel-assistant"
            className={tab === "assistant" ? "active" : ""}
            onClick={() => {
              setTab("assistant");
              setError(null);
            }}
          >
            <SlidersHorizontal size={15} aria-hidden="true" />
            {strings.tabAssistant}
          </button>
          <button
            type="button"
            role="tab"
            id="tab-documents"
            aria-selected={tab === "documents"}
            aria-controls="panel-documents"
            className={tab === "documents" ? "active" : ""}
            onClick={() => {
              setTab("documents");
              setError(null);
            }}
          >
            <FileText size={15} aria-hidden="true" />
            {strings.tabDocuments}
            {documents.length > 0 ? <span className="tab-count">{documents.length}</span> : null}
          </button>
        </div>

        <div className="modal-body">
          {tab === "assistant" ? (
            <div
              id="panel-assistant"
              role="tabpanel"
              aria-labelledby="tab-assistant"
              className="settings-panel"
            >
              <section className="setting-group">
                <div className="setting-heading">
                  <h3>{strings.replyLanguage}</h3>
                  <p>{strings.replyLanguageHint}</p>
                </div>
                <Segmented
                  ariaLabel={strings.replyLanguage}
                  value={draft.language}
                  onChange={(value) => update("language", value)}
                  options={[
                    { value: "auto", label: strings.langAuto },
                    { value: "en", label: strings.langEn },
                    { value: "ja", label: strings.langJa },
                  ]}
                />
              </section>

              <section className="setting-group">
                <div className="setting-heading">
                  <h3>{strings.webDefault}</h3>
                  <p>{strings.webDefaultHint}</p>
                </div>
                <Segmented
                  ariaLabel={strings.webDefault}
                  value={draft.web_search}
                  onChange={(value) => update("web_search", value)}
                  options={[
                    { value: "auto", label: strings.webAuto },
                    { value: "on", label: strings.webOn },
                    { value: "off", label: strings.webOff },
                  ]}
                />
              </section>

              <section className="setting-group">
                <div className="setting-heading">
                  <h3>{strings.persona}</h3>
                </div>
                <div className="persona-grid" role="radiogroup" aria-label={strings.persona}>
                  {personas.map((persona) => {
                    const active = draft.persona === persona.value;
                    return (
                      <button
                        key={persona.value}
                        type="button"
                        role="radio"
                        aria-checked={active}
                        className={`persona-option${active ? " active" : ""}`}
                        onClick={() => update("persona", persona.value)}
                      >
                        <span className="persona-radio" aria-hidden="true">
                          {active ? <Check size={12} /> : null}
                        </span>
                        <span className="persona-copy">
                          <span className="persona-title">{persona.title}</span>
                          <span className="persona-desc">{persona.desc}</span>
                        </span>
                      </button>
                    );
                  })}
                </div>
              </section>

              <section className="setting-group">
                <div className="setting-heading">
                  <h3>{strings.customInstructions}</h3>
                  <p>{strings.customInstructionsHint}</p>
                </div>
                <textarea
                  className="settings-textarea"
                  value={draft.custom_instructions}
                  onChange={(event) => update("custom_instructions", event.target.value)}
                  placeholder={strings.customInstructionsPlaceholder}
                  maxLength={1500}
                  rows={4}
                  aria-label={strings.customInstructions}
                />
                <div className="char-count">{draft.custom_instructions.length} / 1500</div>
              </section>

              <section className="setting-group">
                <div className="setting-heading">
                  <h3>{strings.appearance}</h3>
                </div>
                <Segmented
                  ariaLabel={strings.appearance}
                  value={draft.theme}
                  onChange={(value) => update("theme", value)}
                  options={[
                    { value: "system", label: strings.themeSystem },
                    { value: "light", label: strings.themeLight },
                    { value: "dark", label: strings.themeDark },
                  ]}
                />
              </section>

              <section className="setting-group">
                <div className="setting-heading">
                  <h3>{strings.interfaceLanguage}</h3>
                </div>
                <Segmented
                  ariaLabel={strings.interfaceLanguage}
                  value={draft.ui_language}
                  onChange={(value) => update("ui_language", value)}
                  options={[
                    { value: "auto", label: strings.uiAuto },
                    { value: "en", label: "English" },
                    { value: "ja", label: "日本語" },
                  ]}
                />
              </section>
            </div>
          ) : (
            <div
              id="panel-documents"
              role="tabpanel"
              aria-labelledby="tab-documents"
              className="settings-panel"
            >
              <div className="docs-intro">
                <h3>{strings.documentsTitle}</h3>
                <p>{strings.documentsSubtitle}</p>
              </div>

              <div
                className={`docs-upload${docsDrag ? " is-dragging" : ""}`}
                onDragOver={(event) => {
                  event.preventDefault();
                  setDocsDrag(true);
                }}
                onDragLeave={() => setDocsDrag(false)}
                onDrop={(event) => {
                  event.preventDefault();
                  setDocsDrag(false);
                  if (!uploading) {
                    void handleFiles(Array.from(event.dataTransfer.files || []));
                  }
                }}
              >
                <button
                  type="button"
                  className="primary-button"
                  onClick={() => fileInputRef.current?.click()}
                  disabled={uploading}
                >
                  {uploading ? (
                    <LoaderCircle className="spin" size={16} aria-hidden="true" />
                  ) : (
                    <FileUp size={16} aria-hidden="true" />
                  )}
                  {uploading ? strings.uploadingDocument : strings.uploadDocument}
                </button>
                <span className="docs-upload-hint">{strings.supportedFiles}</span>
                <input
                  ref={fileInputRef}
                  type="file"
                  className="sr-only"
                  multiple
                  accept=".pdf,.md,.markdown,.txt,.csv,.json,application/pdf,text/plain,text/markdown"
                  onChange={handleFileInput}
                />
              </div>

              {uploadedFlash ? (
                <p className="inline-success" role="status">
                  <Check size={14} aria-hidden="true" /> {strings.uploadSuccess}
                </p>
              ) : null}

              {documents.length === 0 ? (
                <div className="docs-empty">
                  <span className="docs-empty-icon" aria-hidden="true">
                    <FileText size={22} />
                  </span>
                  <h4>{strings.noDocumentsTitle}</h4>
                  <p>{strings.noDocumentsText}</p>
                </div>
              ) : (
                <ul className="document-list">
                  {documents.map((document) => (
                    <li key={document.id} className="document-item">
                      <span className="document-icon" aria-hidden="true">
                        <FileText size={17} />
                      </span>
                      <span className="document-copy">
                        <span className="document-name" title={document.filename}>
                          {document.filename}
                        </span>
                        <span className="document-meta">
                          {formatBytes(document.size_bytes)} · {document.chunk_count}{" "}
                          {strings.chunksCount}
                        </span>
                      </span>
                      <button
                        type="button"
                        className="icon-button document-delete"
                        onClick={() => void handleDeleteDocument(document)}
                        aria-label={`${strings.deleteDocument}: ${document.filename}`}
                        title={strings.deleteDocument}
                      >
                        <Trash2 size={15} />
                      </button>
                    </li>
                  ))}
                </ul>
              )}
            </div>
          )}

          {error ? (
            <div className="modal-error" role="alert">
              {error}
            </div>
          ) : null}
        </div>

        {tab === "assistant" ? (
          <footer className="modal-footer">
            <span className="modal-save-status" role="status">
              {saved ? (
                <>
                  <Check size={14} aria-hidden="true" /> {strings.saved}
                </>
              ) : null}
            </span>
            <button
              type="button"
              className="primary-button"
              onClick={() => void handleSave()}
              disabled={saving}
            >
              {saving ? <LoaderCircle className="spin" size={15} aria-hidden="true" /> : null}
              {saving ? strings.saving : strings.savePreferences}
            </button>
          </footer>
        ) : null}
      </div>
    </div>
  );
}
