export type Language = "auto" | "en" | "ja";
export type WebMode = "auto" | "on" | "off";
export type Persona = "default" | "tutor" | "engineer" | "japan";
export type Theme = "system" | "light" | "dark";
export type AspectRatio = "1:1" | "16:9" | "9:16" | "4:3" | "3:4";
export type UiLanguage = "auto" | "en" | "ja";

export interface Source {
  id: string;
  kind: "document" | "web";
  title: string;
  page?: number | null;
  url?: string | null;
  snippet?: string;
}

export interface ToolTrace {
  id: string;
  name: string;
  status: "running" | "done" | "error";
  summary?: string;
  input?: Record<string, unknown>;
}

export interface GeneratedImage {
  id: string;
  url: string;
  prompt: string;
  width: number;
  height: number;
  created_at?: string;
}

export interface Message {
  id: string;
  conversation_id?: string;
  role: "user" | "assistant";
  content: string;
  sources: Source[];
  tools: ToolTrace[];
  images: GeneratedImage[];
  created_at?: string;
  pending?: boolean;
  error?: string;
}

export interface ConversationSummary {
  id: string;
  title: string;
  created_at: string;
  updated_at: string;
  message_count?: number;
}

export interface Conversation {
  id: string;
  title: string;
  created_at: string;
  updated_at: string;
  messages: Message[];
}

export interface Preferences {
  language: Language;
  web_search: WebMode;
  persona: Persona;
  custom_instructions: string;
  theme: Theme;
  ui_language: UiLanguage;
}

export const DEFAULT_PREFERENCES: Preferences = {
  language: "auto",
  web_search: "auto",
  persona: "default",
  custom_instructions: "",
  theme: "system",
  ui_language: "auto",
};

export interface DocumentInfo {
  id: string;
  filename: string;
  mime_type: string;
  size_bytes: number;
  chunk_count: number;
  created_at: string;
}

export interface Health {
  status: "ok" | "degraded";
  llm_online: boolean;
  model: string;
  models_served?: string[];
  embedding_model: string;
  web_search: string;
  image_backend: string;
  features?: Record<string, unknown>;
}

export interface ChatRequest {
  conversation_id?: string | null;
  message: string;
  web_search?: WebMode;
  language?: Language;
  persona?: Persona;
  attachments?: { filename: string; size_bytes: number }[];
}

export type StreamEvent =
  | { type: "meta"; conversation_id: string; user_message_id: string; title: string }
  | { type: "token"; delta: string }
  | { type: "sources"; sources: Source[] }
  | {
      type: "tool";
      id: string;
      name: string;
      status: "running" | "done" | "error";
      summary?: string;
      input?: Record<string, unknown>;
    }
  | { type: "image"; image: GeneratedImage }
  | { type: "done"; conversation_id: string; message_id: string; title: string }
  | { type: "error"; message: string; code?: string };
