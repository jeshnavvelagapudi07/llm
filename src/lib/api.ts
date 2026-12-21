import type {
  AspectRatio,
  ChatRequest,
  Conversation,
  ConversationSummary,
  DocumentInfo,
  Health,
  GeneratedImage,
  Message,
  Preferences,
  StreamEvent,
} from "./types";

const CLIENT_KEY = "ruri.client_id";

export class ApiError extends Error {
  status: number;

  constructor(message: string, status: number) {
    super(message);
    this.name = "ApiError";
    this.status = status;
  }
}

export function getClientId(): string {
  if (typeof window === "undefined") {
    return "server";
  }
  let id = window.localStorage.getItem(CLIENT_KEY);
  if (!id) {
    id =
      typeof crypto !== "undefined" && "randomUUID" in crypto
        ? crypto.randomUUID()
        : `c-${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 10)}`;
    window.localStorage.setItem(CLIENT_KEY, id);
  }
  return id;
}

function requestHeaders(extra?: HeadersInit, json = false): Headers {
  const headers = new Headers(extra);
  headers.set("X-Client-Id", getClientId());
  if (json && !headers.has("Content-Type")) {
    headers.set("Content-Type", "application/json");
  }
  return headers;
}

async function parseError(response: Response): Promise<ApiError> {
  let message = `Request failed (${response.status})`;
  try {
    const data = await response.json();
    if (typeof data?.detail === "string") {
      message = data.detail;
    } else if (Array.isArray(data?.detail)) {
      message = data.detail.map((item: { msg?: string }) => item.msg || "Invalid input").join("; ");
    } else if (typeof data?.message === "string") {
      message = data.message;
    }
  } catch {
    // Keep the generic message when the body is not JSON.
  }
  return new ApiError(message, response.status);
}

async function apiFetch<T>(path: string, init: RequestInit = {}): Promise<T> {
  const isForm = typeof FormData !== "undefined" && init.body instanceof FormData;
  const headers = requestHeaders(init.headers, Boolean(init.body) && !isForm);
  const response = await fetch(path, { ...init, headers });
  if (!response.ok) {
    throw await parseError(response);
  }
  return (await response.json()) as T;
}

export async function getHealth(): Promise<Health> {
  return apiFetch<Health>("/api/health");
}

export async function getPreferences(): Promise<Preferences> {
  return apiFetch<Preferences>("/api/preferences");
}

export async function updatePreferences(patch: Partial<Preferences>): Promise<Preferences> {
  return apiFetch<Preferences>("/api/preferences", {
    method: "PUT",
    body: JSON.stringify(patch),
  });
}

export async function listConversations(): Promise<ConversationSummary[]> {
  const data = await apiFetch<{ conversations: ConversationSummary[] }>("/api/conversations");
  return data.conversations;
}

export async function getConversation(id: string): Promise<Conversation> {
  return apiFetch<Conversation>(`/api/conversations/${encodeURIComponent(id)}`);
}

export async function renameConversation(id: string, title: string): Promise<ConversationSummary> {
  return apiFetch<ConversationSummary>(`/api/conversations/${encodeURIComponent(id)}`, {
    method: "PATCH",
    body: JSON.stringify({ title }),
  });
}

export async function deleteConversation(id: string): Promise<void> {
  await apiFetch<{ ok: boolean }>(`/api/conversations/${encodeURIComponent(id)}`, {
    method: "DELETE",
  });
}

export async function listDocuments(): Promise<DocumentInfo[]> {
  const data = await apiFetch<{ documents: DocumentInfo[] }>("/api/documents");
  return data.documents;
}

export async function uploadDocument(file: File): Promise<DocumentInfo> {
  const form = new FormData();
  form.append("file", file);
  return apiFetch<DocumentInfo>("/api/documents", { method: "POST", body: form });
}

export async function deleteDocument(id: string): Promise<void> {
  await apiFetch<{ ok: boolean }>(`/api/documents/${encodeURIComponent(id)}`, {
    method: "DELETE",
  });
}

export async function generateImageRequest(
  payload: { prompt: string; aspect_ratio: AspectRatio; conversation_id?: string | null },
  signal?: AbortSignal,
): Promise<{ conversation_id: string; message_id: string; title: string; image: GeneratedImage }> {
  return apiFetch("/api/images/generate", {
    method: "POST",
    body: JSON.stringify(payload),
    signal,
  });
}

function parseSseFrame(frame: string, onEvent: (event: StreamEvent) => void): void {
  const dataLines = frame
    .split(/\r?\n/)
    .filter((line) => line.startsWith("data:"))
    .map((line) => line.slice(5).trim());
  if (!dataLines.length) {
    return;
  }
  const payload = dataLines.join("\n");
  if (!payload) {
    return;
  }
  try {
    onEvent(JSON.parse(payload) as StreamEvent);
  } catch {
    // Ignore malformed frames instead of breaking the stream.
  }
}

export async function streamChat(
  payload: ChatRequest,
  onEvent: (event: StreamEvent) => void,
  signal?: AbortSignal,
): Promise<void> {
  const response = await fetch("/api/chat", {
    method: "POST",
    headers: requestHeaders(undefined, true),
    body: JSON.stringify(payload),
    signal,
  });
  if (!response.ok) {
    throw await parseError(response);
  }
  if (!response.body) {
    throw new ApiError("The browser could not read the response stream.", 500);
  }

  const reader = response.body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";

  const drain = () => {
    const frames = buffer.split(/\r?\n\r?\n/);
    buffer = frames.pop() ?? "";
    for (const frame of frames) {
      parseSseFrame(frame, onEvent);
    }
  };

  try {
    while (true) {
      const { done, value } = await reader.read();
      if (done) {
        break;
      }
      buffer += decoder.decode(value, { stream: true });
      drain();
    }
    buffer += decoder.decode();
    if (buffer.trim()) {
      parseSseFrame(buffer, onEvent);
    }
  } finally {
    try {
      reader.releaseLock();
    } catch {
      // The reader may already be closed after an abort.
    }
  }
}

export function isAbortError(error: unknown): boolean {
  return error instanceof DOMException && error.name === "AbortError";
}

export function toMessage(conversation: Conversation): Message[] {
  return conversation.messages.map((message) => ({
    ...message,
    sources: message.sources || [],
    tools: message.tools || [],
    images: message.images || [],
  }));
}
