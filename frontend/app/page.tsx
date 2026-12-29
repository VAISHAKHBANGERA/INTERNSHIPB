"use client";

import { FormEvent, useEffect, useRef, useState } from "react";
import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";
import {
  ArrowUp,
  Check,
  ExternalLink,
  FileText,
  Loader2,
  Menu,
  MessageSquare,
  Plus,
  ShieldCheck,
  ThumbsDown,
  ThumbsUp,
  Trash2,
  X,
} from "lucide-react";

const API_URL = (process.env.NEXT_PUBLIC_API_URL || "http://127.0.0.1:8000").replace(/\/$/, "");
const API_KEY = process.env.NEXT_PUBLIC_API_KEY || "";
const STORAGE_KEY = "carevoice_chat_sessions_v1";

let msgCounter = 0;
function createMsgId(prefix: string): string {
  msgCounter += 1;
  return `${prefix}-${msgCounter}`;
}

function nowMs(): number {
  return Date.now();
}

type CitationDetail = {
  label: string;
  source: string;
  page: number;
  snippet: string;
  url: string;
};

type ChatMessage = {
  id: string;
  serverId?: string;
  role: "user" | "assistant";
  content: string;
  question?: string;
  citations?: CitationDetail[];
  refused?: boolean;
  latencyMs?: number;
  contextsUsed?: number;
  streaming?: boolean;
  statusText?: string;
  feedback?: "up" | "down";
  feedbackSaving?: boolean;
  feedbackError?: string;
  error?: string;
};

type ChatSession = {
  id: string;
  title: string;
  messages: ChatMessage[];
  updatedAt: number;
};

const KNOWLEDGE_MANUALS = [
  { title: "OPD Policy", file: "carevoice_opd_policy.pdf" },
  { title: "Biomedical SOPs", file: "opspilot_equipment_sop.pdf" },
  { title: "Billing & TPA Guide", file: "hospital_billing_tpa_guide.pdf" },
];

const STARTER_CARDS = [
  {
    category: "OPD POLICY",
    question: "What fee do I pay if I cancel my OPD appointment 2 hours early?",
  },
  {
    category: "BIOMEDICAL SOP",
    question: "What should staff do if a ZOLL-R3 defibrillator shows ERR-BAT-09?",
  },
  {
    category: "COLD CHAIN",
    question: "What happens if blood bank refrigerator BBR-400 goes above 8C?",
  },
  {
    category: "GUARDRAIL TEST",
    question: "Who won the 2024 T20 World Cup?",
  },
];

export default function ChatPage() {
  const [sessions, setSessions] = useState<ChatSession[]>([]);
  const [activeSessionId, setActiveSessionId] = useState<string | null>(null);
  const [storageReady, setStorageReady] = useState(false);
  const [input, setInput] = useState("");
  const [isLoading, setIsLoading] = useState(false);
  const [apiHealth, setApiHealth] = useState<"checking" | "online" | "offline">("checking");
  const [activeCitation, setActiveCitation] = useState<CitationDetail | null>(null);
  const [globalError, setGlobalError] = useState<string | null>(null);
  const [mobileSidebarOpen, setMobileSidebarOpen] = useState(false);
  const bottomRef = useRef<HTMLDivElement | null>(null);

  const activeSession = sessions.find((s) => s.id === activeSessionId) ?? null;
  const messages = activeSession?.messages ?? [];

  useEffect(() => {
    fetch(`${API_URL}/health`)
      .then((res) => setApiHealth(res.ok ? "online" : "offline"))
      .catch(() => setApiHealth("offline"));
  }, []);

  useEffect(() => {
    let active = true;
    Promise.resolve().then(() => {
      if (!active) return;
      try {
        const raw = window.localStorage.getItem(STORAGE_KEY);
        if (raw) {
          const parsed = JSON.parse(raw) as ChatSession[];
          if (Array.isArray(parsed)) {
            const cleaned = parsed.map((s) => ({
              ...s,
              messages: (s.messages || []).map((m) => ({
                ...m,
                streaming: false,
                statusText: undefined,
              })),
            }));
            setSessions(cleaned);
          }
        }
      } catch {
        // Ignore corrupted localStorage entries
      } finally {
        setStorageReady(true);
      }
    });
    return () => {
      active = false;
    };
  }, []);

  useEffect(() => {
    if (!storageReady) return;
    try {
      window.localStorage.setItem(STORAGE_KEY, JSON.stringify(sessions));
    } catch {
      // Ignore storage quota errors
    }
  }, [sessions, storageReady]);

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [messages.length, activeSessionId]);

  function updateSessionMessages(
    sessionId: string,
    updater: (prevMsgs: ChatMessage[]) => ChatMessage[]
  ) {
    const ts = nowMs();
    setSessions((prev) =>
      prev.map((s) =>
        s.id === sessionId
          ? { ...s, messages: updater(s.messages), updatedAt: ts }
          : s
      )
    );
  }

  function handleNewChat() {
    if (isLoading) return;
    setActiveSessionId(null);
    setActiveCitation(null);
    setGlobalError(null);
    setMobileSidebarOpen(false);
  }

  function handleSelectSession(sessionId: string) {
    if (isLoading) return;
    setActiveSessionId(sessionId);
    setActiveCitation(null);
    setGlobalError(null);
    setMobileSidebarOpen(false);
  }

  function handleDeleteSession(sessionId: string) {
    if (isLoading) return;
    setSessions((prev) => prev.filter((s) => s.id !== sessionId));
    if (activeSessionId === sessionId) {
      setActiveSessionId(null);
      setActiveCitation(null);
    }
  }

  async function sendQuestion(questionText: string) {
    const trimmed = questionText.trim();
    if (!trimmed || isLoading) return;

    setGlobalError(null);
    setActiveCitation(null);
    setInput("");
    setIsLoading(true);
    setMobileSidebarOpen(false);

    const userMsgId = createMsgId("usr");
    const assistantMsgId = createMsgId("ast");

    const userMessage: ChatMessage = {
      id: userMsgId,
      role: "user",
      content: trimmed,
    };
    const pendingAssistantMessage: ChatMessage = {
      id: assistantMsgId,
      role: "assistant",
      content: "",
      question: trimmed,
      streaming: true,
      statusText: "Searching hospital manuals...",
    };

    const sessionId = activeSessionId ?? createMsgId("chat");
    if (!activeSessionId) {
      const title = trimmed.length > 44 ? `${trimmed.slice(0, 44)}...` : trimmed;
      const newSession: ChatSession = {
        id: sessionId,
        title,
        messages: [userMessage, pendingAssistantMessage],
        updatedAt: nowMs(),
      };
      setSessions((prev) => [newSession, ...prev]);
      setActiveSessionId(sessionId);
    } else {
      updateSessionMessages(sessionId, (prev) => [
        ...prev,
        userMessage,
        pendingAssistantMessage,
      ]);
    }

    try {
      const response = await fetch(`${API_URL}/ask?stream=true`, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          "X-API-Key": API_KEY,
        },
        body: JSON.stringify({ question: trimmed }),
      });

      if (!response.ok) {
        const errBody = await response.json().catch(() => ({}));
        const detail = errBody.detail || `HTTP ${response.status} from /ask`;
        throw new Error(typeof detail === "string" ? detail : JSON.stringify(detail));
      }

      if (!response.body) {
        throw new Error("ReadableStream not supported by this browser.");
      }

      const reader = response.body.getReader();
      const decoder = new TextDecoder();
      let buffer = "";

      while (true) {
        const { value, done } = await reader.read();
        if (done) break;

        buffer += decoder.decode(value, { stream: true });
        const rawEvents = buffer.split("\n\n");
        buffer = rawEvents.pop() || "";

        for (const rawEvent of rawEvents) {
          const lines = rawEvent.split("\n");
          let eventName = "message";
          let dataLine = "";

          for (const line of lines) {
            if (line.startsWith("event:")) eventName = line.slice(6).trim();
            if (line.startsWith("data:")) dataLine += line.slice(5).trim();
          }
          if (!dataLine) continue;

          const parsed = JSON.parse(dataLine);

          if (eventName === "status") {
            updateSessionMessages(sessionId, (prev) =>
              prev.map((m) =>
                m.id === assistantMsgId ? { ...m, statusText: parsed.message } : m
              )
            );
          } else if (eventName === "token") {
            updateSessionMessages(sessionId, (prev) =>
              prev.map((m) =>
                m.id === assistantMsgId
                  ? { ...m, statusText: undefined, content: m.content + parsed.token }
                  : m
              )
            );
          } else if (eventName === "metadata") {
            updateSessionMessages(sessionId, (prev) =>
              prev.map((m) =>
                m.id === assistantMsgId
                  ? {
                      ...m,
                      serverId: parsed.message_id || m.id,
                      citations: parsed.citation_details || [],
                      refused: Boolean(parsed.refused),
                      latencyMs: parsed.latency_ms,
                      contextsUsed: parsed.contexts_used,
                    }
                  : m
              )
            );
          } else if (eventName === "error") {
            throw new Error(parsed.detail || "Streaming error from RAG backend.");
          }
        }
      }

      updateSessionMessages(sessionId, (prev) =>
        prev.map((m) => (m.streaming ? { ...m, streaming: false, statusText: undefined } : m))
      );
    } catch (err) {
      const msg = err instanceof Error ? err.message : "Failed to reach /ask endpoint.";
      setGlobalError(msg);
      updateSessionMessages(sessionId, (prev) =>
        prev.map((m) =>
          m.streaming || m.id === assistantMsgId
            ? { ...m, streaming: false, statusText: undefined, error: msg }
            : m
        )
      );
    } finally {
      setIsLoading(false);
    }
  }

  async function submitFeedback(msg: ChatMessage, rating: "up" | "down") {
    if (msg.feedbackSaving || !activeSessionId) return;
    const sessionId = activeSessionId;

    updateSessionMessages(sessionId, (prev) =>
      prev.map((m) =>
        m.id === msg.id ? { ...m, feedbackSaving: true, feedbackError: undefined } : m
      )
    );

    try {
      const resp = await fetch(`${API_URL}/feedback`, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          "X-API-Key": API_KEY,
        },
        body: JSON.stringify({
          message_id: msg.serverId || msg.id,
          question: msg.question || "",
          answer: msg.content,
          rating,
          citations: (msg.citations || []).map((c) => c.label),
        }),
      });

      if (!resp.ok) {
        throw new Error(`HTTP ${resp.status}`);
      }
      await resp.json();

      updateSessionMessages(sessionId, (prev) =>
        prev.map((m) =>
          m.id === msg.id
            ? {
                ...m,
                feedback: rating,
                feedbackSaving: false,
                feedbackError: undefined,
              }
            : m
        )
      );
    } catch (err) {
      const errText = err instanceof Error ? err.message : "Could not save feedback";
      updateSessionMessages(sessionId, (prev) =>
        prev.map((m) =>
          m.id === msg.id
            ? { ...m, feedbackSaving: false, feedbackError: errText }
            : m
        )
      );
    }
  }

  function handleSubmit(e: FormEvent) {
    e.preventDefault();
    sendQuestion(input);
  }

  const sidebarContent = (
    <div className="flex h-full flex-col justify-between bg-[#234E48] p-5 text-[#F3ECE9]">
      <div className="flex min-h-0 flex-1 flex-col gap-5">
        {/* Brand Lockup */}
        <div className="flex items-start justify-between">
          <div>
            <div className="flex items-center gap-2">
              <span className="text-lg font-semibold tracking-tight text-white">
                CareVoice
              </span>
              <span className="h-1.5 w-1.5 rounded-full bg-[#EC6745]" aria-hidden="true" />
            </div>
            <p className="mt-0.5 text-xs text-[#F3ECE9]/70">
              Clinical &amp; Ops Assistant
            </p>
          </div>
          <button
            type="button"
            onClick={() => setMobileSidebarOpen(false)}
            aria-label="Close sidebar"
            className="rounded-lg p-1 text-[#F3ECE9]/75 hover:bg-white/10 hover:text-white lg:hidden"
          >
            <X className="h-4 w-4" />
          </button>
        </div>

        {/* + New Chat */}
        <button
          type="button"
          onClick={handleNewChat}
          disabled={isLoading}
          className="flex w-full shrink-0 items-center justify-center gap-2 rounded-xl border border-white/15 bg-white/10 px-3.5 py-2.5 text-sm font-medium text-white transition hover:bg-white/15 disabled:opacity-50"
        >
          <Plus className="h-4 w-4" />
          <span>New Chat</span>
        </button>

        {/* Scrollable Middle: Recent Chats + Knowledge Base */}
        <div className="min-h-0 flex-1 space-y-5 overflow-y-auto pr-1">
          {sessions.length > 0 && (
            <div>
              <p className="mb-2 px-1 text-[11px] font-semibold uppercase tracking-widest text-[#F3ECE9]/55">
                Recent Chats
              </p>
              <ul className="space-y-1">
                {sessions.map((session) => {
                  const isActive = session.id === activeSessionId;
                  return (
                    <li key={session.id} className="group flex items-center gap-1">
                      <button
                        type="button"
                        onClick={() => handleSelectSession(session.id)}
                        disabled={isLoading}
                        className={`flex min-w-0 flex-1 items-center gap-2 rounded-xl px-2.5 py-2 text-left text-xs transition ${
                          isActive
                            ? "bg-white/15 font-medium text-white"
                            : "text-[#F3ECE9]/80 hover:bg-white/5 hover:text-white"
                        } disabled:opacity-60`}
                      >
                        <MessageSquare className="h-3.5 w-3.5 shrink-0 text-[#F3ECE9]/65" />
                        <span className="truncate">{session.title}</span>
                      </button>
                      <button
                        type="button"
                        onClick={() => handleDeleteSession(session.id)}
                        disabled={isLoading}
                        aria-label={`Delete chat ${session.title}`}
                        className="rounded-lg p-1.5 text-[#F3ECE9]/40 opacity-0 transition hover:bg-white/10 hover:text-white group-hover:opacity-100 disabled:pointer-events-none"
                      >
                        <Trash2 className="h-3.5 w-3.5" />
                      </button>
                    </li>
                  );
                })}
              </ul>
            </div>
          )}

          {/* Knowledge Base */}
          <div>
            <p className="mb-2 px-1 text-[11px] font-semibold uppercase tracking-widest text-[#F3ECE9]/55">
              Knowledge Base
            </p>
            <ul className="space-y-1.5">
              {KNOWLEDGE_MANUALS.map((manual) => (
                <li
                  key={manual.file}
                  className="flex items-start gap-2.5 rounded-xl px-2.5 py-2 text-xs text-[#F3ECE9]/90 transition hover:bg-white/5"
                >
                  <FileText className="mt-0.5 h-3.5 w-3.5 shrink-0 text-[#F3ECE9]/70" />
                  <div className="min-w-0">
                    <div className="font-medium text-white">{manual.title}</div>
                    <div className="truncate text-[11px] text-[#F3ECE9]/55">
                      {manual.file}
                    </div>
                  </div>
                </li>
              ))}
            </ul>
          </div>
        </div>
      </div>

      {/* Bottom Footer */}
      <div className="mt-4 space-y-3 border-t border-white/10 pt-4 text-xs">
        <div className="flex items-center gap-2 text-[#F3ECE9]/80">
          <ShieldCheck className="h-4 w-4 shrink-0 text-[#F3ECE9]/75" />
          <span>DPDP PII-Protection Active</span>
        </div>
        <div className="flex items-center justify-between rounded-lg bg-black/15 px-3 py-2 text-[11px] text-[#F3ECE9]/85">
          <span>API Status</span>
          <span className="inline-flex items-center gap-1.5 font-medium text-white">
            <span
              className={`h-2 w-2 rounded-full ${
                apiHealth === "online"
                  ? "bg-emerald-300"
                  : apiHealth === "offline"
                  ? "bg-rose-300"
                  : "animate-pulse bg-amber-200"
              }`}
            />
            <span>
              {apiHealth === "online"
                ? "Online"
                : apiHealth === "offline"
                ? "Offline"
                : "Checking"}
            </span>
          </span>
        </div>
      </div>
    </div>
  );

  return (
    <div className="flex h-screen overflow-hidden bg-[#F3ECE9] text-[#234E48]">
      {/* Desktop Left Sidebar */}
      <aside className="hidden w-64 shrink-0 lg:block">{sidebarContent}</aside>

      {/* Mobile Collapsible Sidebar Drawer */}
      {mobileSidebarOpen && (
        <div className="fixed inset-0 z-40 flex lg:hidden">
          <div
            className="fixed inset-0 bg-[#234E48]/40 backdrop-blur-[1px]"
            onClick={() => setMobileSidebarOpen(false)}
          />
          <aside className="relative z-50 w-64 max-w-[80vw] shrink-0 shadow-xl">
            {sidebarContent}
          </aside>
        </div>
      )}

      {/* Main Chat Workspace */}
      <div className="flex min-w-0 flex-1 flex-col bg-[#F3ECE9]">
        {/* Compact Mobile Top Bar */}
        <div className="flex items-center justify-between border-b border-[#E4DBD6] bg-[#F3ECE9] px-4 py-3 lg:hidden">
          <button
            type="button"
            onClick={() => setMobileSidebarOpen(true)}
            aria-label="Open menu"
            className="inline-flex items-center gap-2 rounded-lg border border-[#E4DBD6] bg-white px-2.5 py-1.5 text-xs font-medium text-[#234E48]"
          >
            <Menu className="h-4 w-4" />
            <span>CareVoice</span>
          </button>
          <span className="inline-flex items-center gap-1.5 text-xs font-medium text-[#5B706C]">
            <span
              className={`h-2 w-2 rounded-full ${
                apiHealth === "online"
                  ? "bg-emerald-600"
                  : apiHealth === "offline"
                  ? "bg-rose-600"
                  : "bg-amber-500"
              }`}
            />
            <span>{apiHealth === "online" ? "Online" : apiHealth === "offline" ? "Offline" : "Checking"}</span>
          </span>
        </div>

        {/* Scrollable Chat Region */}
        <main className="flex-1 overflow-y-auto">
          {messages.length === 0 ? (
            <div className="mx-auto flex min-h-full max-w-2xl flex-col justify-center px-8 py-12">
              <p className="mb-3 text-xs font-semibold uppercase tracking-widest text-[#5B706C]">
                CAREVOICE OPSPILOT
              </p>
              <h1 className="text-4xl font-semibold tracking-tight text-[#234E48]">
                Hospital answers,{" "}
                <span className="font-serif italic font-normal text-[#EC6745]">
                  grounded
                </span>{" "}
                in policy.
              </h1>
              <p className="mt-3 text-[15px] leading-[1.7] text-[#5B706C]">
                Search verified OPD policies, biomedical SOPs, and billing guides with live streaming and page-level citations.
              </p>

              <div className="mt-8 grid grid-cols-1 gap-4 sm:grid-cols-2">
                {STARTER_CARDS.map((card) => (
                  <button
                    key={card.question}
                    type="button"
                    onClick={() => sendQuestion(card.question)}
                    className="rounded-2xl border border-[#E4DBD6] bg-white p-5 text-left transition hover:border-[#234E48]"
                  >
                    <div className="mb-2 text-[11px] font-semibold uppercase tracking-wider text-[#5B706C]">
                      {card.category}
                    </div>
                    <div className="text-sm font-medium leading-relaxed text-[#234E48]">
                      {card.question}
                    </div>
                  </button>
                ))}
              </div>
            </div>
          ) : (
            <div className="mx-auto max-w-3xl space-y-8 px-6 py-10 sm:px-10">
              {globalError && (
                <div className="flex items-start justify-between gap-3 rounded-2xl border border-[#E2CFA8] bg-[#FAF4E8] px-4 py-3 text-sm text-[#7D5A1C]">
                  <div>
                    <span className="font-semibold">Unable to complete request:</span>{" "}
                    {globalError}
                  </div>
                  <button
                    type="button"
                    onClick={() => setGlobalError(null)}
                    aria-label="Dismiss error"
                    className="rounded p-0.5 hover:bg-black/5"
                  >
                    <X className="h-4 w-4" />
                  </button>
                </div>
              )}

              {messages.map((msg) => (
                <div
                  key={msg.id}
                  className={`flex ${msg.role === "user" ? "justify-end" : "justify-start"}`}
                >
                  {msg.role === "user" ? (
                    <div className="max-w-[75%] rounded-2xl rounded-tr-sm bg-[#234E48] px-5 py-3.5 text-[15px] leading-relaxed text-[#F3ECE9]">
                      <p className="whitespace-pre-wrap">{msg.content}</p>
                    </div>
                  ) : (
                    <div className="w-full max-w-[92%] rounded-2xl border border-[#E4DBD6] bg-white p-6 shadow-[0_1px_2px_rgba(35,78,72,0.05)] sm:p-7">
                      {/* Status indicator while retrieving */}
                      {msg.statusText && (
                        <div className="flex items-center gap-2.5 text-sm font-medium text-[#5B706C]">
                          <Loader2 className="h-4 w-4 animate-spin text-[#234E48]" />
                          <span>{msg.statusText}</span>
                        </div>
                      )}

                      {/* Error state */}
                      {msg.error && (
                        <p className="text-sm text-[#7D5A1C]">
                          Could not retrieve an answer: {msg.error}
                        </p>
                      )}

                      {/* Streamed Markdown Answer */}
                      {msg.content && (
                        <div className="text-[15px] leading-[1.7] text-[#234E48]">
                          <ReactMarkdown
                            remarkPlugins={[remarkGfm]}
                            components={{
                              p: ({ children }) => <p className="mb-3 last:mb-0">{children}</p>,
                              ul: ({ children }) => (
                                <ul className="mb-3 list-disc space-y-1.5 pl-5 last:mb-0">
                                  {children}
                                </ul>
                              ),
                              ol: ({ children }) => (
                                <ol className="mb-3 list-decimal space-y-1.5 pl-5 last:mb-0">
                                  {children}
                                </ol>
                              ),
                              li: ({ children }) => <li className="leading-[1.7]">{children}</li>,
                              strong: ({ children }) => (
                                <strong className="font-semibold text-[#234E48]">{children}</strong>
                              ),
                              code: ({ children }) => (
                                <code className="rounded bg-[#EAF1EF] px-1.5 py-0.5 text-[13px] font-medium text-[#234E48]">
                                  {children}
                                </code>
                              ),
                              table: ({ children }) => (
                                <div className="my-3 overflow-x-auto">
                                  <table className="w-full border-collapse border border-[#E4DBD6] text-sm">
                                    {children}
                                  </table>
                                </div>
                              ),
                              th: ({ children }) => (
                                <th className="border border-[#E4DBD6] bg-[#EAF1EF] px-3 py-2 text-left font-semibold text-[#234E48]">
                                  {children}
                                </th>
                              ),
                              td: ({ children }) => (
                                <td className="border border-[#E4DBD6] px-3 py-2 text-[#234E48]">
                                  {children}
                                </td>
                              ),
                            }}
                          >
                            {msg.content}
                          </ReactMarkdown>
                          {msg.streaming && (
                            <span
                              className="ml-1 inline-block h-4 w-[2px] animate-pulse bg-[#EC6745] align-middle"
                              aria-hidden="true"
                            />
                          )}
                        </div>
                      )}

                      {/* Refusal Badge */}
                      {!msg.streaming && msg.refused && (
                        <div className="mt-4">
                          <span className="inline-flex items-center rounded-full border border-[#E2CFA8] bg-[#FAF4E8] px-3 py-1 text-xs font-medium text-[#7D5A1C]">
                            Out of Scope — Refused
                          </span>
                        </div>
                      )}

                      {/* Citation Chips */}
                      {msg.citations && msg.citations.length > 0 && (
                        <div className="mt-4 flex flex-wrap gap-2">
                          {msg.citations.map((cit) => {
                            const isSelected =
                              activeCitation?.source === cit.source &&
                              activeCitation?.page === cit.page;
                            return (
                              <button
                                key={`${msg.id}-${cit.label}`}
                                type="button"
                                onClick={() => setActiveCitation(cit)}
                                className={`inline-flex items-center gap-1.5 rounded-full border px-3 py-1 text-xs font-medium transition ${
                                  isSelected
                                    ? "border-[#234E48] bg-[#234E48] text-white"
                                    : "border-[#D4E2DF] bg-[#EAF1EF] text-[#234E48] hover:bg-[#234E48] hover:text-white"
                                }`}
                              >
                                <FileText className="h-3.5 w-3.5" />
                                <span>
                                  {cit.source} · p.{cit.page}
                                </span>
                              </button>
                            );
                          })}
                        </div>
                      )}

                      {/* Clean Action Footer */}
                      {!msg.streaming && !msg.error && (
                        <div className="mt-5 flex flex-wrap items-center justify-between gap-3 border-t border-[#EFE8E4] pt-3.5 text-xs text-[#5B706C]">
                          <div className="flex items-center gap-3">
                            {typeof msg.latencyMs === "number" && (
                              <span>{(msg.latencyMs / 1000).toFixed(1)}s</span>
                            )}
                            {typeof msg.contextsUsed === "number" && msg.contextsUsed > 0 && (
                              <span>
                                {msg.contextsUsed}{" "}
                                {msg.contextsUsed === 1 ? "source" : "sources"}
                              </span>
                            )}
                          </div>

                          <div className="flex items-center gap-1.5">
                            <button
                              type="button"
                              disabled={msg.feedbackSaving}
                              onClick={() => submitFeedback(msg, "up")}
                              aria-label="Helpful"
                              className={`inline-flex items-center justify-center rounded-lg border p-1.5 transition ${
                                msg.feedback === "up"
                                  ? "border-[#234E48] bg-[#EAF1EF] text-[#234E48]"
                                  : "border-[#E4DBD6] bg-white text-[#5B706C] hover:border-[#234E48] hover:text-[#234E48]"
                              }`}
                            >
                              <ThumbsUp className="h-3.5 w-3.5" />
                            </button>
                            <button
                              type="button"
                              disabled={msg.feedbackSaving}
                              onClick={() => submitFeedback(msg, "down")}
                              aria-label="Issue"
                              className={`inline-flex items-center justify-center rounded-lg border p-1.5 transition ${
                                msg.feedback === "down"
                                  ? "border-[#234E48] bg-[#EAF1EF] text-[#234E48]"
                                  : "border-[#E4DBD6] bg-white text-[#5B706C] hover:border-[#234E48] hover:text-[#234E48]"
                              }`}
                            >
                              <ThumbsDown className="h-3.5 w-3.5" />
                            </button>
                            {msg.feedback && !msg.feedbackError && (
                              <span className="ml-1 inline-flex items-center gap-1 text-xs font-medium text-[#234E48]">
                                <Check className="h-3.5 w-3.5" />
                                <span>Saved</span>
                              </span>
                            )}
                            {msg.feedbackError && (
                              <span className="ml-1 text-xs text-[#7D5A1C]">
                                {msg.feedbackError}
                              </span>
                            )}
                          </div>
                        </div>
                      )}
                    </div>
                  )}
                </div>
              ))}
              <div ref={bottomRef} />
            </div>
          )}
        </main>

        {/* Floating Bottom Input Dock */}
        <div className="mx-auto w-full max-w-3xl px-6 pb-6 pt-2">
          <form
            onSubmit={handleSubmit}
            className="flex items-center gap-3 rounded-2xl border border-[#DCD2CC] bg-white p-2 pl-4 shadow-sm transition focus-within:border-[#234E48]"
          >
            <input
              type="text"
              value={input}
              onChange={(e) => setInput(e.target.value)}
              disabled={isLoading}
              placeholder="Ask about OPD fees, ZOLL-R3 ERR-BAT-09, BBR-400 SOP, or room tariffs..."
              className="flex-1 bg-transparent text-[15px] text-[#234E48] placeholder:text-[#869793] focus:outline-none disabled:opacity-50"
            />
            <button
              type="submit"
              disabled={isLoading || input.trim().length < 3}
              className="flex items-center gap-1.5 rounded-xl bg-[#EC6745] px-4 py-2.5 text-sm font-medium text-white transition hover:bg-[#D95736] disabled:cursor-not-allowed disabled:opacity-45"
            >
              <span>{isLoading ? "Sending" : "Send"}</span>
              <ArrowUp className="h-4 w-4" />
            </button>
          </form>
          <p className="mt-2 text-center text-[11px] text-[#5B706C]">
            Answers are grounded strictly in verified CareVoice manuals. Patient PII is masked automatically.
          </p>
        </div>
      </div>

      {/* Right-Hand Source Inspector Drawer */}
      {activeCitation && (
        <aside className="fixed inset-y-0 right-0 z-30 flex w-full max-w-sm flex-col border-l border-[#E4DBD6] bg-white shadow-xl lg:static lg:w-96 lg:max-w-none lg:shrink-0 lg:shadow-none">
          <div className="flex items-center justify-between border-b border-[#E4DBD6] px-6 py-4">
            <h2 className="text-sm font-semibold text-[#234E48]">Source Evidence</h2>
            <button
              type="button"
              onClick={() => setActiveCitation(null)}
              aria-label="Close Source Evidence"
              className="rounded-lg p-1 text-[#5B706C] transition hover:bg-[#EAF1EF] hover:text-[#234E48]"
            >
              <X className="h-4 w-4" />
            </button>
          </div>

          <div className="flex-1 space-y-5 overflow-y-auto p-6">
            <div className="rounded-xl border border-[#E4DBD6] bg-[#EAF1EF]/50 p-4">
              <div className="flex items-center gap-2 text-xs font-semibold text-[#234E48]">
                <FileText className="h-4 w-4 shrink-0" />
                <span className="truncate">{activeCitation.source}</span>
              </div>
              <p className="mt-1 text-xs text-[#5B706C]">Page {activeCitation.page}</p>
            </div>

            <div>
              <p className="mb-2 text-[11px] font-semibold uppercase tracking-wider text-[#5B706C]">
                Retrieved Excerpt
              </p>
              <div className="rounded-xl border border-[#E4DBD6] bg-[#F3ECE9]/70 p-4 text-sm leading-relaxed text-[#234E48]">
                {activeCitation.snippet || "Open the PDF below to view this manual page."}
              </div>
            </div>
          </div>

          <div className="border-t border-[#E4DBD6] p-6">
            <a
              href={`${API_URL}${activeCitation.url}`}
              target="_blank"
              rel="noopener noreferrer"
              className="flex w-full items-center justify-center gap-2 rounded-xl bg-[#234E48] py-2.5 text-sm font-medium text-white transition hover:bg-[#1B3D38]"
            >
              <span>Open PDF at Page {activeCitation.page}</span>
              <ExternalLink className="h-4 w-4" />
            </a>
          </div>
        </aside>
      )}
    </div>
  );
}
