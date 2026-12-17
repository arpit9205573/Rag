const API_URL = import.meta.env.VITE_API_URL ?? "http://localhost:8001/api";

export type User = { id: string; email: string };
export type DocumentItem = {
  id: string; filename: string; media_type: string; status: string;
  error?: string | null; created_at: string;
};
export type Citation = {
  id: number; document_id: string; filename: string; location: string;
  excerpt: string; score: number;
};
export type ChatMessage = {
  id?: string; role: "user" | "assistant"; content: string; citations?: Citation[];
};
export type Conversation = { id: string; title: string; created_at: string };

let token = localStorage.getItem("papertrail-token");
export function saveToken(value: string | null) {
  token = value;
  if (value) localStorage.setItem("papertrail-token", value);
  else localStorage.removeItem("papertrail-token");
}

async function request<T>(path: string, init: RequestInit = {}): Promise<T> {
  const headers = new Headers(init.headers);
  if (token) headers.set("Authorization", `Bearer ${token}`);
  if (init.body && !(init.body instanceof FormData)) headers.set("Content-Type", "application/json");
  const response = await fetch(`${API_URL}${path}`, { ...init, headers });
  if (!response.ok) {
    const body = await response.json().catch(() => ({ detail: response.statusText }));
    throw new Error(body.detail ?? "Request failed");
  }
  if (response.status === 204) return undefined as T;
  return response.json() as Promise<T>;
}

export const api = {
  auth: (path: "login" | "register", email: string, password: string) =>
    request<{ access_token: string; user: User }>(`/auth/${path}`, {
      method: "POST", body: JSON.stringify({ email, password }),
    }),
  me: () => request<User>("/auth/me"),
  documents: () => request<DocumentItem[]>("/documents"),
  relatedDocuments: (id: string) =>
    request<{ items: { id: string; filename: string }[] }>(`/documents/${id}/related`),
  upload: (files: File[]) => {
    const body = new FormData();
    files.forEach((file) => body.append("files", file));
    return request<DocumentItem[]>("/documents", { method: "POST", body });
  },
  deleteDocument: (id: string) => request<void>(`/documents/${id}`, { method: "DELETE" }),
  documentFile: async (id: string) => {
    const headers = new Headers();
    if (token) headers.set("Authorization", `Bearer ${token}`);
    const response = await fetch(`${API_URL}/documents/${id}/file`, { headers });
    if (!response.ok) {
      const body = await response.json().catch(() => ({ detail: response.statusText }));
      throw new Error(body.detail ?? "Could not load source document");
    }
    return response.blob();
  },
  conversations: () => request<Conversation[]>("/conversations"),
  conversation: (id: string) => request<{
    id: string; title: string; messages: ChatMessage[]; document_ids: string[];
  }>(`/conversations/${id}`),
  chat: (question: string, conversationId: string | null, documentIds: string[]) =>
    request<{ conversation_id: string; answer: string; citations: Citation[] }>("/chat", {
      method: "POST",
      body: JSON.stringify({
        question, conversation_id: conversationId, document_ids: documentIds,
      }),
    }),
};
