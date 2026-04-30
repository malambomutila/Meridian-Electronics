export interface Session {
  customer_id: string | null;
  customer_name: string | null;
  customer_email: string | null;
  session_token: string | null;
  conversation_id: string | null;
}

export interface ChatMessage {
  role: "user" | "assistant";
  content: string;
}

export type StreamEvent =
  | { type: "status"; content: string }
  | { type: "token"; content: string }
  | { type: "done"; session: Session; conversation_id: string | null }
  | { type: "error"; content: string };

export function emptySession(): Session {
  return {
    customer_id: null,
    customer_name: null,
    customer_email: null,
    session_token: null,
    conversation_id: null,
  };
}

export async function* streamMessage(
  messages: ChatMessage[],
  session: Session
): AsyncGenerator<StreamEvent> {
  const res = await fetch("/api/chat", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ messages, session }),
  });

  if (!res.body) throw new Error("No response body");

  const reader = res.body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";

  while (true) {
    const { done, value } = await reader.read();
    if (done) break;

    buffer += decoder.decode(value, { stream: true });
    // SSE events are separated by double newlines
    const parts = buffer.split("\n\n");
    buffer = parts.pop() ?? "";

    for (const part of parts) {
      for (const line of part.split("\n")) {
        if (line.startsWith("data: ")) {
          try {
            yield JSON.parse(line.slice(6)) as StreamEvent;
          } catch {
            // malformed chunk — skip
          }
        }
      }
    }
  }
}
