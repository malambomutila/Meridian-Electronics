import { NextRequest } from "next/server";

const BACKEND_URL = process.env.BACKEND_URL ?? "http://localhost:8000";

export async function POST(req: NextRequest) {
  try {
    const body = await req.json();

    const upstream = await fetch(`${BACKEND_URL}/api/chat`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    });

    if (!upstream.ok || !upstream.body) {
      const text = await upstream.text();
      return new Response(
        `data: ${JSON.stringify({ type: "error", content: `Backend error ${upstream.status}: ${text}` })}\n\n`,
        { status: upstream.status, headers: { "Content-Type": "text/event-stream" } }
      );
    }

    // Forward the SSE stream transparently
    return new Response(upstream.body, {
      headers: {
        "Content-Type": "text/event-stream",
        "Cache-Control": "no-cache",
        "X-Accel-Buffering": "no",
      },
    });
  } catch (err) {
    console.error("Chat proxy error:", err);
    return new Response(
      `data: ${JSON.stringify({ type: "error", content: "Failed to reach support backend. Please try again." })}\n\n`,
      { status: 502, headers: { "Content-Type": "text/event-stream" } }
    );
  }
}
