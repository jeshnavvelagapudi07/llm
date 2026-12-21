export const en = {
  brandTagline: "Private. Bilingual. Yours.",
  newChat: "New chat",
  searchChats: "Search chats",
  noChatsFound: "No chats match that search.",
  noChats: "Your conversations will appear here.",
  today: "Today",
  earlier: "Earlier",
  settings: "Preferences & documents",
  documents: "Documents",
  preferences: "Preferences",
  modelLocal: "Local model",
  modelOffline: "Model offline",
  modelChecking: "Checking model",
  modelLabel: "Qwen2.5-3B · self-hosted",
  menu: "Open menu",
  close: "Close",
  send: "Send message",
  stop: "Stop generating",
  attach: "Attach a document",
  removeFile: "Remove file",
  uploadLimit: "Up to 3 files, 20 MB each. PDF, Markdown, TXT, CSV or JSON.",
  composerPlaceholder: "Message Ruri…",
  imagePlaceholder: "Describe the image you want…",
  composerHint: "Enter to send · Shift+Enter for a new line",
  modeChat: "Chat",
  modeImage: "Image",
  webAuto: "Web · Auto",
  webOn: "Web · On",
  webOff: "Web · Off",
  webModeLabel: "Web search mode",
  aspectRatio: "Aspect ratio",
  uploadingFiles: "Reading and indexing files…",
  dropFiles: "Drop files here to attach",
  emptyEyebrow: "Self-hosted · Bilingual · Private",
  emptyTitle: "What shall we think through?",
  emptySubtitle:
    "Ask about anything in English or Japanese. Ruri answers from your own local model, your documents, and the open web.",
  emptyNote:
    "Ruri runs on your own server. Answers can be wrong, so check anything important.",
  suggestionExplainTitle: "Explain a concept",
  suggestionExplainPrompt:
    "Explain how large language models work, in simple terms a first-year engineering student can follow.",
  suggestionCompareTitle: "Compare two options",
  suggestionComparePrompt:
    "Compare renting in Tokyo versus Osaka for a new graduate software engineer. Give a short table of costs and lifestyle trade-offs.",
  suggestionSummarizeTitle: "Work with a document",
  suggestionSummarizePrompt:
    "Summarise the main points of my uploaded document and list three questions it can answer.",
  suggestionImageTitle: "Create an image",
  suggestionImagePrompt:
    "Draw a quiet Tokyo alley after rain at night, glowing lanterns, wet reflections, cinematic.",
  thinking: "Thinking",
  generatingImage: "Painting your image",
  toolSearchDocs: "Searching documents",
  toolWebSearch: "Searching the web",
  toolGenerateImage: "Generating image",
  toolTime: "Checking time",
  toolFailed: "Tool failed",
  sourcesTitle: "Sources",
  sourceDocument: "Document",
  sourceWeb: "Web",
  sourcePage: "page",
  openSource: "Open source",
  downloadImage: "Download",
  imagePromptLabel: "Prompt",
  copyCode: "Copy",
  copied: "Copied",
  errorTitle: "Something went wrong",
  retry: "Try again",
  errorOffline:
    "The local model server is not responding. Make sure llama-server is running, then try again.",
  errorConversationNotFound: "That conversation no longer exists.",
  errorGeneric: "Something went wrong. Please try again.",
  errorUpload: "Could not upload this file.",
  errorImage: "Could not generate the image.",
  errorSave: "Could not save preferences.",
  settingsTitle: "Preferences",
  settingsSubtitle: "Shape how Ruri answers and what it remembers between visits.",
  tabAssistant: "Assistant",
  tabDocuments: "Documents",
  replyLanguage: "Answer language",
  langAuto: "Auto",
  langEn: "English",
  langJa: "日本語",
  replyLanguageHint: "Auto follows the language of each message.",
  webDefault: "Default web search",
  webDefaultHint: "Auto lets the agent search when it needs fresh information.",
  persona: "Persona",
  personaDefault: "General assistant",
  personaDefaultDesc: "Balanced answers for any topic.",
  personaTutor: "Patient tutor",
  personaTutorDesc: "Step by step, with examples and check-ins.",
  personaEngineer: "Senior engineer",
  personaEngineerDesc: "Practical, precise, with trade-offs.",
  personaJapan: "Japan coach",
  personaJapanDesc: "Japanese practice, interviews and job hunting.",
  customInstructions: "Custom instructions",
  customInstructionsPlaceholder:
    "e.g. Keep answers concise, use British English, and give everyday examples.",
  customInstructionsHint: "Applied to every new answer from this browser.",
  appearance: "Appearance",
  themeSystem: "System",
  themeLight: "Light",
  themeDark: "Dark",
  interfaceLanguage: "Interface language",
  uiAuto: "Auto",
  savePreferences: "Save preferences",
  saving: "Saving…",
  saved: "Saved",
  documentsTitle: "Your documents",
  documentsSubtitle:
    "Uploaded files are indexed on your server. Ruri searches them when you ask and cites [S1], [S2]…",
  uploadDocument: "Upload a document",
  uploadingDocument: "Indexing…",
  supportedFiles: "PDF, Markdown, TXT, CSV or JSON · up to 20 MB",
  noDocumentsTitle: "No documents yet",
  noDocumentsText: "Upload your first file to ask questions about it with cited answers.",
  chunksCount: "chunks",
  deleteDocument: "Delete document",
  uploadSuccess: "Document indexed",
  confirmDeleteChat: "Delete this conversation?",
  confirmDeleteDocument: "Delete this document and its indexed passages?",
  imageReady: "Image ready",
  stopImage: "Stop waiting",
};

export type UiStrings = { [K in keyof typeof en]: string };

export const ja: UiStrings = {
  brandTagline: "プライベート。バイリンガル。あなたのもの。",
  newChat: "新しいチャット",
  searchChats: "チャットを検索",
  noChatsFound: "一致するチャットがありません。",
  noChats: "会話がここに表示されます。",
  today: "今日",
  earlier: "それ以前",
  settings: "設定とドキュメント",
  documents: "ドキュメント",
  preferences: "設定",
  modelLocal: "ローカルモデル",
  modelOffline: "モデル停止中",
  modelChecking: "モデル確認中",
  modelLabel: "Qwen2.5-3B · セルフホスト",
  menu: "メニューを開く",
  close: "閉じる",
  send: "メッセージを送信",
  stop: "生成を停止",
  attach: "ドキュメントを添付",
  removeFile: "ファイルを削除",
  uploadLimit: "最大3ファイル、各20MB。PDF、Markdown、TXT、CSV、JSONに対応。",
  composerPlaceholder: "Ruri にメッセージ…",
  imagePlaceholder: "生成したい画像を説明…",
  composerHint: "Enter で送信 · Shift+Enter で改行",
  modeChat: "チャット",
  modeImage: "画像",
  webAuto: "Web · 自動",
  webOn: "Web · オン",
  webOff: "Web · オフ",
  webModeLabel: "Web検索モード",
  aspectRatio: "アスペクト比",
  uploadingFiles: "ファイルを読み込んでいます…",
  dropFiles: "ここにファイルをドロップ",
  emptyEyebrow: "セルフホスト · バイリンガル · プライベート",
  emptyTitle: "何を考えましょうか。",
  emptySubtitle:
    "英語でも日本語でも、どんな話題でも聞いてください。Ruri は自分のローカルモデル、アップロードした文書、そして Web から答えます。",
  emptyNote: "Ruri はあなたのサーバーで動きます。回答は誤ることがあるため、重要な情報は確認してください。",
  suggestionExplainTitle: "概念をわかりやすく",
  suggestionExplainPrompt:
    "大規模言語モデルの仕組みを、大学1年生にもわかるようにやさしく説明してください。",
  suggestionCompareTitle: "2つの選択肢を比較",
  suggestionComparePrompt:
    "新卒ソフトウェアエンジニアが東京と大阪で暮らす場合の家賃と生活の違いを、短い表で比較してください。",
  suggestionSummarizeTitle: "文書について聞く",
  suggestionSummarizePrompt:
    "アップロードした文書の要点を要約し、この文書で答えられる質問を3つ挙げてください。",
  suggestionImageTitle: "画像を作成",
  suggestionImagePrompt:
    "雨上がりの夜の静かな東京の路地。提灯の灯りと濡れた路面の反射。映画のような雰囲気で描いてください。",
  thinking: "考え中",
  generatingImage: "画像を生成しています",
  toolSearchDocs: "文書を検索",
  toolWebSearch: "Webを検索",
  toolGenerateImage: "画像を生成",
  toolTime: "時刻を確認",
  toolFailed: "ツール失敗",
  sourcesTitle: "出典",
  sourceDocument: "文書",
  sourceWeb: "Web",
  sourcePage: "ページ",
  openSource: "出典を開く",
  downloadImage: "ダウンロード",
  imagePromptLabel: "プロンプト",
  copyCode: "コピー",
  copied: "コピーしました",
  errorTitle: "問題が発生しました",
  retry: "もう一度試す",
  errorOffline:
    "ローカルモデルサーバーが応答していません。llama-server が起動しているか確認して、もう一度お試しください。",
  errorConversationNotFound: "この会話はもう存在しません。",
  errorGeneric: "問題が発生しました。もう一度お試しください。",
  errorUpload: "このファイルをアップロードできませんでした。",
  errorImage: "画像を生成できませんでした。",
  errorSave: "設定を保存できませんでした。",
  settingsTitle: "設定",
  settingsSubtitle: "Ruri の答え方と、次回以降も保存される内容を調整します。",
  tabAssistant: "アシスタント",
  tabDocuments: "ドキュメント",
  replyLanguage: "回答の言語",
  langAuto: "自動",
  langEn: "English",
  langJa: "日本語",
  replyLanguageHint: "自動では、メッセージごとに言語を合わせます。",
  webDefault: "Web検索の既定値",
  webDefaultHint: "自動では、必要なときにエージェントが検索します。",
  persona: "ペルソナ",
  personaDefault: "汎用アシスタント",
  personaDefaultDesc: "どんな話題にもバランスよく答えます。",
  personaTutor: "丁寧な家庭教師",
  personaTutorDesc: "例と確認を交えて順を追って説明します。",
  personaEngineer: "シニアエンジニア",
  personaEngineerDesc: "実践的で正確、トレードオフも示します。",
  personaJapan: "日本キャリアコーチ",
  personaJapanDesc: "日本語学習、面接、就職活動を支援します。",
  customInstructions: "カスタム指示",
  customInstructionsPlaceholder:
    "例：回答は簡潔に、具体例を入れる。やさしい日本語で答える。",
  customInstructionsHint: "このブラウザからの新しい回答すべてに適用されます。",
  appearance: "外観",
  themeSystem: "システム",
  themeLight: "ライト",
  themeDark: "ダーク",
  interfaceLanguage: "表示言語",
  uiAuto: "自動",
  savePreferences: "設定を保存",
  saving: "保存中…",
  saved: "保存しました",
  documentsTitle: "あなたのドキュメント",
  documentsSubtitle:
    "アップロードしたファイルはあなたのサーバーで索引化されます。質問すると検索し、[S1]、[S2]… として引用します。",
  uploadDocument: "ドキュメントをアップロード",
  uploadingDocument: "索引化中…",
  supportedFiles: "PDF、Markdown、TXT、CSV、JSON · 最大20MB",
  noDocumentsTitle: "ドキュメントはまだありません",
  noDocumentsText: "最初のファイルをアップロードすると、出典付きで質問できます。",
  chunksCount: "チャンク",
  deleteDocument: "ドキュメントを削除",
  uploadSuccess: "ドキュメントを索引化しました",
  confirmDeleteChat: "この会話を削除しますか？",
  confirmDeleteDocument: "このドキュメントと索引を削除しますか？",
  imageReady: "画像ができました",
  stopImage: "待つのをやめる",
};

export function stringsFor(language: "en" | "ja"): UiStrings {
  return language === "ja" ? ja : en;
}

export function resolveUiLanguage(preference: "auto" | "en" | "ja"): "en" | "ja" {
  if (preference === "en" || preference === "ja") {
    return preference;
  }
  if (typeof navigator !== "undefined" && navigator.language.toLowerCase().startsWith("ja")) {
    return "ja";
  }
  return "en";
}

export function toolLabel(name: string, strings: UiStrings, isRunning: boolean, failed: boolean): string {
  if (failed) {
    return strings.toolFailed;
  }
  if (name === "search_documents") return strings.toolSearchDocs;
  if (name === "web_search") return strings.toolWebSearch;
  if (name === "generate_image") return strings.toolGenerateImage;
  if (name === "get_current_time") return strings.toolTime;
  return isRunning ? strings.thinking : name;
}

export function toolSummary(
  tool: { name: string; status: "running" | "done" | "error"; summary?: string },
  language: "en" | "ja",
): string | undefined {
  const summary = tool.summary;
  if (!summary) return undefined;
  if (language === "en") return summary;
  if (tool.name === "generate_image" && tool.status === "done") return "画像を生成しました";
  const results = summary.match(/^(\d+) results$/);
  if (results) return `${results[1]}件`;
  const passages = summary.match(/^(\d+) passages$/);
  if (passages) return `${passages[1]}件の抜粋`;
  const translations: Record<string, string> = {
    "No matches": "一致なし",
    "No documents": "文書なし",
    Disabled: "無効",
    Failed: "失敗",
    "Web search unavailable": "Web検索を利用できません",
    "Unknown tool": "不明なツール",
  };
  return translations[summary] ?? summary;
}

export function formatRelativeTime(iso: string, language: "en" | "ja"): string {
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) {
    return "";
  }
  const now = new Date();
  const sameDay = date.toDateString() === now.toDateString();
  if (sameDay) {
    return date.toLocaleTimeString(language === "ja" ? "ja-JP" : "en-US", {
      hour: "2-digit",
      minute: "2-digit",
    });
  }
  return date.toLocaleDateString(language === "ja" ? "ja-JP" : "en-US", {
    month: "short",
    day: "numeric",
  });
}

export function formatBytes(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(0)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}
