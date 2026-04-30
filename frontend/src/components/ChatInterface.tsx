"use client";

import { useState, useRef, useEffect, FormEvent, KeyboardEvent } from "react";
import { Send, LogOut, ShoppingBag, User, Loader2 } from "lucide-react";
import Message from "./Message";
import { streamMessage, emptySession, type ChatMessage, type Session } from "@/lib/api";

const WELCOME: ChatMessage = {
  role: "assistant",
  content:
    "Hi there! I'm **Malambo**, your Meridian Electronics support assistant.\n\n" +
    "I can help you:\n" +
    "- Browse and search our product catalog\n" +
    "- Check product availability and pricing\n" +
    "- View your order history *(sign in required)*\n" +
    "- Place a new order *(sign in required)*\n\n" +
    "What can I help you with today?",
};

const SESSION_KEY = "meridian_session";
const MESSAGES_KEY = "meridian_messages";

export default function ChatInterface() {
  const [messages, setMessages] = useState<ChatMessage[]>([WELCOME]);
  const [session, setSession] = useState<Session>(emptySession());
  const [input, setInput] = useState("");
  const [loading, setLoading] = useState(false);
  const [statusText, setStatusText] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const bottomRef = useRef<HTMLDivElement>(null);
  const inputRef = useRef<HTMLTextAreaElement>(null);

  // Restore session and messages from localStorage on mount
  useEffect(() => {
    try {
      const savedSession = localStorage.getItem(SESSION_KEY);
      if (savedSession) setSession(JSON.parse(savedSession));

      const savedMessages = localStorage.getItem(MESSAGES_KEY);
      if (savedMessages) {
        const msgs: ChatMessage[] = JSON.parse(savedMessages);
        if (msgs.length > 0) setMessages(msgs);
      }
    } catch {
      // Corrupted storage — start fresh
      localStorage.removeItem(SESSION_KEY);
      localStorage.removeItem(MESSAGES_KEY);
    }
  }, []);

  // Persist session whenever it changes
  useEffect(() => {
    if (session.session_token) {
      localStorage.setItem(SESSION_KEY, JSON.stringify(session));
    } else {
      localStorage.removeItem(SESSION_KEY);
    }
  }, [session]);

  // Persist messages whenever they change
  useEffect(() => {
    localStorage.setItem(MESSAGES_KEY, JSON.stringify(messages));
  }, [messages]);

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [messages, loading, statusText]);

  useEffect(() => {
    if (!loading) inputRef.current?.focus();
  }, [loading]);

  async function handleSubmit(e?: FormEvent) {
    e?.preventDefault();
    const text = input.trim();
    if (!text || loading) return;

    const userMsg: ChatMessage = { role: "user", content: text };
    // Filter out the static welcome message before sending to backend
    const history = [...messages.filter((m) => m !== WELCOME), userMsg];

    setMessages((prev) => [...prev, userMsg]);
    setInput("");
    setLoading(true);
    setStatusText(null);
    setError(null);

    // Add an empty assistant bubble to stream into
    setMessages((prev) => [...prev, { role: "assistant", content: "" }]);

    try {
      for await (const event of streamMessage(history, session)) {
        if (event.type === "token") {
          setMessages((prev) => {
            const next = [...prev];
            next[next.length - 1] = {
              role: "assistant",
              content: next[next.length - 1].content + event.content,
            };
            return next;
          });
          setStatusText(null);
        } else if (event.type === "status") {
          setStatusText(event.content);
        } else if (event.type === "done") {
          setStatusText(null);
          if (event.session?.session_token) {
            setSession({
              ...event.session,
              conversation_id: event.conversation_id,
            });
          } else if (event.conversation_id) {
            setSession((prev) => ({ ...prev, conversation_id: event.conversation_id }));
          }
        } else if (event.type === "error") {
          setStatusText(null);
          setError(event.content);
          // Remove the empty assistant bubble on error
          setMessages((prev) => {
            const next = [...prev];
            if (next[next.length - 1].content === "") next.pop();
            return next;
          });
        }
      }
    } catch (err) {
      setStatusText(null);
      setError(err instanceof Error ? err.message : "Something went wrong. Please try again.");
      setMessages((prev) => {
        const next = [...prev];
        if (next[next.length - 1].content === "") next.pop();
        return next;
      });
    } finally {
      setLoading(false);
    }
  }

  function handleKeyDown(e: KeyboardEvent<HTMLTextAreaElement>) {
    if (e.key === "Enter" && !e.shiftKey) {
      e.preventDefault();
      handleSubmit();
    }
  }

  function handleSignOut() {
    localStorage.removeItem(SESSION_KEY);
    localStorage.removeItem(MESSAGES_KEY);
    setSession(emptySession());
    setMessages([WELCOME]);
    setInput("");
    setError(null);
    setStatusText(null);
  }

  return (
    <div className="flex h-screen flex-col">
      {/* Header */}
      <header className="flex items-center justify-between border-b border-gray-200 bg-white px-6 py-4 shadow-sm">
        <div className="flex items-center gap-3">
          <div className="flex h-9 w-9 items-center justify-center rounded-lg bg-meridian-blue text-white">
            <ShoppingBag size={18} />
          </div>
          <div>
            <p className="text-sm font-semibold text-gray-900">Meridian Electronics</p>
            <p className="text-xs text-gray-500">AI Support — Malambo</p>
          </div>
        </div>

        {session.session_token ? (
          <div className="flex items-center gap-3">
            <div className="flex items-center gap-2 rounded-full bg-green-50 px-3 py-1.5">
              <div className="h-2 w-2 rounded-full bg-green-500" />
              <span className="text-xs font-medium text-green-700">
                {session.customer_name ?? session.customer_email}
              </span>
            </div>
            <button
              onClick={handleSignOut}
              title="Sign out"
              className="flex items-center gap-1.5 rounded-lg border border-gray-200 px-3 py-1.5 text-xs text-gray-600 hover:bg-gray-50 transition-colors"
            >
              <LogOut size={13} />
              Sign out
            </button>
          </div>
        ) : (
          <div className="flex items-center gap-2 rounded-full bg-gray-100 px-3 py-1.5">
            <User size={13} className="text-gray-400" />
            <span className="text-xs text-gray-500">Not signed in</span>
          </div>
        )}
      </header>

      {/* Messages */}
      <main className="chat-scroll flex-1 overflow-y-auto px-4 py-6">
        <div className="mx-auto max-w-2xl space-y-4">
          {messages.map((m, i) => (
            <Message key={i} message={m} />
          ))}

          {/* Tool-call status indicator */}
          {statusText && (
            <div className="flex items-start gap-3">
              <div className="flex h-8 w-8 shrink-0 items-center justify-center rounded-full bg-meridian-blue text-white text-xs font-bold shadow">
                A
              </div>
              <div className="flex items-center gap-2 rounded-2xl rounded-tl-sm bg-white px-4 py-3 shadow-sm border border-gray-100">
                <Loader2 size={14} className="animate-spin text-meridian-blue shrink-0" />
                <span className="text-sm text-gray-500 italic">{statusText}</span>
              </div>
            </div>
          )}

          {/* Generic loading (before first token) */}
          {loading && !statusText && messages[messages.length - 1]?.content === "" && (
            <div className="flex items-start gap-3">
              <div className="flex h-8 w-8 shrink-0 items-center justify-center rounded-full bg-meridian-blue text-white text-xs font-bold shadow">
                A
              </div>
              <div className="flex items-center gap-2 rounded-2xl rounded-tl-sm bg-white px-4 py-3 shadow-sm border border-gray-100">
                <Loader2 size={14} className="animate-spin text-meridian-blue" />
                <span className="text-sm text-gray-400">Thinking…</span>
              </div>
            </div>
          )}

          {error && (
            <div className="rounded-lg border border-red-200 bg-red-50 px-4 py-3 text-sm text-red-700">
              {error}
            </div>
          )}

          <div ref={bottomRef} />
        </div>
      </main>

      {/* Input */}
      <footer className="border-t border-gray-200 bg-white px-4 py-4">
        <form onSubmit={handleSubmit} className="mx-auto flex max-w-2xl items-end gap-3">
          <textarea
            ref={inputRef}
            value={input}
            onChange={(e) => setInput(e.target.value)}
            onKeyDown={handleKeyDown}
            placeholder="Ask about products, orders, or type your email to sign in…"
            rows={1}
            disabled={loading}
            className="flex-1 resize-none rounded-xl border border-gray-200 bg-gray-50 px-4 py-3 text-sm text-gray-900 placeholder-gray-400 focus:border-meridian-blue focus:bg-white focus:outline-none focus:ring-2 focus:ring-meridian-blue/20 disabled:opacity-60 transition-colors"
            style={{ maxHeight: "120px" }}
            onInput={(e) => {
              const el = e.currentTarget;
              el.style.height = "auto";
              el.style.height = `${el.scrollHeight}px`;
            }}
          />
          <button
            type="submit"
            disabled={loading || !input.trim()}
            className="flex h-11 w-11 shrink-0 items-center justify-center rounded-xl bg-meridian-blue text-white shadow-sm hover:bg-meridian-blue-dark disabled:opacity-40 disabled:cursor-not-allowed transition-colors"
          >
            <Send size={17} />
          </button>
        </form>
        <p className="mt-2 text-center text-xs text-gray-400">
          Malambo can make mistakes. Confirm orders before submitting.
        </p>
      </footer>
    </div>
  );
}
