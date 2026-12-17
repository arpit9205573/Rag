import { useEffect, useRef, useState } from "react";
import {
  BookOpen, Check, ChevronDown, FileSpreadsheet, FileText, FileUp, LoaderCircle,
  Link2, LogOut, MessageSquarePlus, Paperclip, Plus, Send, ShieldCheck, Trash2, X,
} from "lucide-react";
import {
  api, saveToken, type ChatMessage, type Citation, type Conversation, type DocumentItem, type User,
} from "./api";

const starters = [
  "What are the key takeaways?",
  "Compare the findings across these documents",
  "Which tables or pages support the main conclusion?",
];

function iconFor(filename: string) {
  return /\.(xlsx|csv)$/i.test(filename) ? FileSpreadsheet : FileText;
}

export default function App() {
  const [user, setUser] = useState<User | null>(null);
  const [authMode, setAuthMode] = useState<"login" | "register">("login");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [documents, setDocuments] = useState<DocumentItem[]>([]);
  const [selected, setSelected] = useState<string[]>([]);
  const [related, setRelated] = useState<Record<string, { id: string; filename: string }[]>>({});
  const [conversations, setConversations] = useState<Conversation[]>([]);
  const [conversationId, setConversationId] = useState<string | null>(null);
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [question, setQuestion] = useState("");
  const [busy, setBusy] = useState(false);
  const [uploading, setUploading] = useState(false);
  const [error, setError] = useState("");
  const [dragging, setDragging] = useState(false);
  const [showSources, setShowSources] = useState(true);
  const [preview, setPreview] = useState<{ citation: Citation; url: string } | null>(null);
  const fileInput = useRef<HTMLInputElement>(null);
  const bottom = useRef<HTMLDivElement>(null);

  async function refresh() {
    const [docs, chats] = await Promise.all([api.documents(), api.conversations()]);
    setDocuments(docs);
    setConversations(chats);
    setSelected((previous) => previous.filter((id) => docs.some((doc) => doc.id === id && doc.status === "ready")));
  }

  useEffect(() => {
    api.me().then(async (account) => { setUser(account); await refresh(); })
      .catch(() => saveToken(null));
  }, []);

  useEffect(() => { bottom.current?.scrollIntoView({ behavior: "smooth" }); }, [messages]);
  useEffect(() => () => { if (preview) URL.revokeObjectURL(preview.url); }, [preview]);
  useEffect(() => {
    let active = true;
    Promise.all(selected.map(async (id) => [id, (await api.relatedDocuments(id)).items] as const))
      .then((entries) => {
        if (active) setRelated(Object.fromEntries(entries));
      })
      .catch((reason: unknown) => {
        if (active) setError(reason instanceof Error ? reason.message : "Could not load cross-references");
      });
    return () => { active = false; };
  }, [selected.join(",")]);

  async function authenticate(event: React.FormEvent) {
    event.preventDefault();
    setError("");
    try {
      const result = await api.auth(authMode, email, password);
      saveToken(result.access_token);
      setUser(result.user);
      await refresh();
    } catch (reason) { setError(reason instanceof Error ? reason.message : "Could not sign in"); }
  }

  async function upload(files: FileList | File[]) {
    if (!files.length) return;
    setUploading(true); setError("");
    try {
      const added = await api.upload(Array.from(files));
      await refresh();
      setSelected((current) => [...new Set([...current, ...added.map((doc) => doc.id)])]);
    } catch (reason) { setError(reason instanceof Error ? reason.message : "Upload failed"); }
    finally { setUploading(false); }
  }

  function newChat() {
    setConversationId(null);
    setMessages([]);
    setError("");
  }

  async function openConversation(id: string) {
    setError("");
    try {
      const chat = await api.conversation(id);
      setConversationId(chat.id);
      setMessages(chat.messages);
      setSelected(chat.document_ids);
    } catch (reason) { setError(reason instanceof Error ? reason.message : "Could not open conversation"); }
  }

  async function send(text = question) {
    const prompt = text.trim();
    if (!prompt || busy) return;
    if (!selected.length) { setError("Select one or more ready documents before asking."); return; }
    setBusy(true); setError("");
    setMessages((current) => [...current, { role: "user", content: prompt }]);
    setQuestion("");
    try {
      const result = await api.chat(prompt, conversationId, selected);
      setConversationId(result.conversation_id);
      setMessages((current) => [
        ...current, { role: "assistant", content: result.answer, citations: result.citations },
      ]);
      setConversations(await api.conversations());
    } catch (reason) {
      setMessages((current) => current.slice(0, -1));
      setQuestion(prompt);
      setError(reason instanceof Error ? reason.message : "Could not send message");
    } finally { setBusy(false); }
  }

  async function removeDocument(id: string) {
    setError("");
    try {
      await api.deleteDocument(id);
      setSelected((current) => current.filter((item) => item !== id));
      await refresh();
    } catch (reason) { setError(reason instanceof Error ? reason.message : "Could not delete document"); }
  }

  async function openSource(citation: Citation) {
    setError("");
    try {
      const blob = await api.documentFile(citation.document_id);
      setPreview({ citation, url: URL.createObjectURL(blob) });
    } catch (reason) { setError(reason instanceof Error ? reason.message : "Could not load source"); }
  }

  function closePreview() {
    if (preview) URL.revokeObjectURL(preview.url);
    setPreview(null);
  }

  function logout() {
    saveToken(null); setUser(null); setDocuments([]); setConversations([]);
    setSelected([]); setMessages([]); setConversationId(null);
  }

  if (!user) return <main className="auth-page">
    <section className="auth-card">
      <div className="brand-mark"><BookOpen size={22} /></div>
      <span className="eyebrow">YOUR PRIVATE KNOWLEDGE SPACE</span>
      <h1>{authMode === "login" ? "Welcome back" : "Create your workspace"}</h1>
      <p>Chat with your documents. Your library stays yours.</p>
      <form onSubmit={authenticate}>
        <label>Email address<input type="email" autoComplete="email" value={email} onChange={(e) => setEmail(e.target.value)} required /></label>
        <label>Password<input type="password" autoComplete={authMode === "login" ? "current-password" : "new-password"} value={password} onChange={(e) => setPassword(e.target.value)} minLength={10} required /></label>
        {error && <div className="error">{error}</div>}
        <button className="primary full" type="submit">{authMode === "login" ? "Sign in" : "Create account"}</button>
      </form>
      <button className="text-button centered" onClick={() => setAuthMode(authMode === "login" ? "register" : "login")}>
        {authMode === "login" ? "New here? Create an account" : "Already have an account? Sign in"}
      </button>
      <div className="privacy-note"><ShieldCheck size={16} /> Private by design · your documents are isolated</div>
    </section>
  </main>;

  return <div className="app-shell">
    <aside className="sidebar">
      <a className="brand" href="#"><span className="brand-mark"><BookOpen size={19} /></span><span>papertrail<small>DOCUMENT INTELLIGENCE</small></span></a>
      <button className="new-chat" onClick={newChat}><Plus size={16} /> New conversation</button>
      <div className="side-label">YOUR LIBRARY <span>{documents.length}</span></div>
      <div className={`upload-zone ${dragging ? "dragging" : ""}`}
        onClick={() => fileInput.current?.click()}
        onDragOver={(e) => { e.preventDefault(); setDragging(true); }}
        onDragLeave={() => setDragging(false)}
        onDrop={(e) => { e.preventDefault(); setDragging(false); void upload(e.dataTransfer.files); }}>
        {uploading ? <LoaderCircle className="spin" size={18} /> : <FileUp size={18} />}
        <strong>{uploading ? "Reading your files..." : "Add documents"}</strong>
        <span>PDF, Word, slides, sheets, text · up to 30 MB</span>
        <input ref={fileInput} type="file" multiple accept=".pdf,.docx,.pptx,.xlsx,.csv,.txt,.md" onChange={(e) => e.target.files && void upload(e.target.files)} />
      </div>
      <div className="document-list">
        {documents.map((doc) => {
          const Icon = iconFor(doc.filename);
          return <div className={`document-row ${selected.includes(doc.id) ? "selected" : ""}`} key={doc.id}>
            <button className="doc-select" disabled={doc.status !== "ready"} onClick={() => setSelected((current) =>
              current.includes(doc.id) ? current.filter((id) => id !== doc.id) : [...current, doc.id])}>
              <span className="check-box">{selected.includes(doc.id) && <Check size={12} />}</span>
              <Icon size={16} className="file-icon" />
              <span className="doc-name"><strong title={doc.filename}>{doc.filename}</strong><small>{doc.status === "ready" ? "Ready to chat" : doc.status}</small></span>
            </button>
            <button className="icon-button delete-doc" title="Remove document" onClick={() => void removeDocument(doc.id)}><Trash2 size={14} /></button>
          </div>;
        })}
        {!documents.length && <div className="empty-library">Your documents will appear here.</div>}
      </div>
      <div className="side-label conversations-label">RECENT CONVERSATIONS</div>
      <div className="conversation-list">
        {conversations.map((chat) => <button key={chat.id} className={`conversation-link ${conversationId === chat.id ? "active" : ""}`} onClick={() => void openConversation(chat.id)}>
          <MessageSquarePlus size={15} /><span>{chat.title}</span>
        </button>)}
      </div>
      <div className="profile">
        <div className="avatar">{user.email.slice(0, 1).toUpperCase()}</div>
        <span>{user.email}<small>Personal workspace</small></span>
        <button className="icon-button" title="Sign out" onClick={logout}><LogOut size={16} /></button>
      </div>
    </aside>

    <main className="main-panel">
      <header className="topbar">
        <div><span className="eyebrow">WORKSPACE</span><strong>Document chat</strong></div>
        <button className="selection-pill" onClick={() => setShowSources((value) => !value)}>
          <span className="status-dot" /> {selected.length} documents selected <ChevronDown size={14} />
        </button>
      </header>
      <section className="chat-layout">
        <div className="chat-column">
          <div className="messages">
            {!messages.length && <div className="welcome">
              <div className="welcome-icon"><BookOpen size={24} /></div>
              <span className="eyebrow">A LITTLE MORE CLARITY</span>
              <h1>Your documents,<br /><em>in conversation.</em></h1>
              <p>Bring together reports, notes, and spreadsheets.<br />Ask a question and follow the evidence.</p>
              <div className="suggestions">{starters.map((item) => <button key={item} onClick={() => void send(item)}>{item}<span>↗</span></button>)}</div>
            </div>}
            {messages.map((message, index) => <article className={`message ${message.role}`} key={message.id ?? `${index}-${message.role}`}>
              <div className="message-avatar">{message.role === "assistant" ? <BookOpen size={15} /> : user.email.slice(0, 1).toUpperCase()}</div>
              <div className="message-body">
                <div className="message-name">{message.role === "assistant" ? "Papertrail" : "You"}</div>
                <p>{message.content}</p>
                {!!message.citations?.length && <div className="citation-list">
                  {message.citations.map((citation) => <details className="citation" key={citation.id}>
                    <summary><span>[{citation.id}]</span><strong>{citation.filename}</strong><small>{citation.location}</small></summary>
                    <blockquote>{citation.excerpt}</blockquote>
                    <button className="source-open" onClick={() => void openSource(citation)}>Open source document</button>
                  </details>)}
                </div>}
              </div>
            </article>)}
            {busy && <div className="thinking"><span /><span /><span /> Searching your sources</div>}
            <div ref={bottom} />
          </div>
          {error && <div className="error inline-error">{error}<button onClick={() => setError("")}>Dismiss</button></div>}
          <form className="composer" onSubmit={(e) => { e.preventDefault(); void send(); }}>
            <textarea value={question} onChange={(e) => setQuestion(e.target.value)} onKeyDown={(e) => {
              if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); void send(); }
            }} placeholder="Ask a question about your selected documents..." rows={2} />
            <div className="composer-bottom"><span><Paperclip size={14} /> {selected.length ? `${selected.length} sources in scope` : "Select documents to begin"} · Enter to send</span>
              <button className="send-button" type="submit" disabled={!question.trim() || busy}><Send size={16} /></button>
            </div>
          </form>
          <div className="fine-print">Answers are grounded in your sources. Always verify important details.</div>
        </div>
        {showSources && <aside className="sources-panel">
          <div className="sources-heading"><div><span className="eyebrow">CONTEXT</span><h3>In this conversation</h3></div><span className="source-count">{selected.length}</span></div>
          {selected.length ? selected.map((id) => {
            const doc = documents.find((item) => item.id === id);
            if (!doc) return null;
            const Icon = iconFor(doc.filename);
            return <div className="context-entry" key={id}>
              <div className="context-doc"><Icon size={17} /><span><strong>{doc.filename}</strong><small>Included in answers</small></span></div>
              {!!related[id]?.length && <div className="related-docs">
                <span><Link2 size={12} /> REFERENCED DOCUMENTS</span>
                {related[id].map((item) => <button key={item.id} onClick={() => setSelected((current) =>
                  current.includes(item.id) ? current : [...current, item.id])}>{item.filename}<Plus size={12} /></button>)}
              </div>}
            </div>;
          }) : <div className="context-empty"><FileText size={22} /><p>Select a document in your library to use it as context.</p></div>}
          <div className="context-tip"><ShieldCheck size={16} /><span>Only you can access your workspace and its source files.</span></div>
        </aside>}
      </section>
    </main>
    {preview && <div className="preview-backdrop" onMouseDown={(event) => {
      if (event.target === event.currentTarget) closePreview();
    }}>
      <section className="preview-modal">
        <header><div><span className="eyebrow">SOURCE REFERENCE</span><strong>{preview.citation.filename} · {preview.citation.location}</strong></div>
          <button className="icon-button" onClick={closePreview} aria-label="Close source"><X size={18} /></button>
        </header>
        {preview.citation.filename.toLowerCase().endsWith(".pdf")
          ? <iframe title="Source PDF" src={`${preview.url}#${preview.citation.location.match(/Page (\d+)/)?.[1] ? `page=${preview.citation.location.match(/Page (\d+)/)?.[1]}` : ""}`} />
          : <div className="non-pdf-preview"><p>{preview.citation.excerpt}</p><a href={preview.url} download={preview.citation.filename}>Download original document</a></div>}
      </section>
    </div>}
  </div>;
}
