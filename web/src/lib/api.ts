import type { ApiSession, DatasetMetadata, SseEnvelope } from "@/lib/types";

const API_BASE = import.meta.env.VITE_API_BASE_URL ?? "http://localhost:8000";

export async function fetchHealth() {
  const response = await fetch(`${API_BASE}/api/health`);
  const payload = await response.json();
  if (!response.ok) {
    throw new Error(payload.detail ?? payload.message ?? "Health check failed.");
  }
  return payload as { status: string; db_path: string; frontend_built: boolean };
}

export async function fetchDatasets() {
  const response = await fetch(`${API_BASE}/api/datasets`);
  const payload = (await response.json()) as DatasetMetadata[] | { detail?: string };
  if (!response.ok || !Array.isArray(payload)) {
    throw new Error((payload as { detail?: string }).detail ?? "Failed to load datasets.");
  }
  return payload;
}

export async function createSession() {
  const response = await fetch(`${API_BASE}/api/sessions`, {
    method: "POST",
  });
  const payload = (await response.json()) as ApiSession | { detail?: string };
  if (!response.ok || !("session_id" in payload)) {
    throw new Error((payload as { detail?: string }).detail ?? "Failed to create session.");
  }
  return payload;
}

export async function streamTurn(
  sessionId: string,
  question: string,
  onEnvelope: (envelope: SseEnvelope) => void,
  signal?: AbortSignal,
) {
  const response = await fetch(`${API_BASE}/api/sessions/${sessionId}/turns/stream`, {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
    },
    body: JSON.stringify({ question }),
    signal,
  });

  if (!response.ok) {
    const payload = await response.json().catch(() => ({ detail: "Request failed." }));
    throw new Error(payload.detail ?? payload.message ?? "Request failed.");
  }

  const reader = response.body?.getReader();
  if (!reader) {
    throw new Error("Streaming is not supported in this browser.");
  }

  const decoder = new TextDecoder();
  let buffer = "";

  const flushEvent = (rawEvent: string) => {
    const lines = rawEvent.split("\n");
    let eventName = "message";
    const dataLines: string[] = [];
    for (const line of lines) {
      if (line.startsWith("event:")) {
        eventName = line.slice(6).trim();
      }
      if (line.startsWith("data:")) {
        dataLines.push(line.slice(5).trim());
      }
    }
    if (!dataLines.length) {
      return;
    }
    const payload = JSON.parse(dataLines.join("\n")) as SseEnvelope;
    onEnvelope({ ...payload, type: eventName });
  };

  while (true) {
    const { done, value } = await reader.read();
    if (done) {
      break;
    }
    buffer += decoder.decode(value, { stream: true });
    const chunks = buffer.split("\n\n");
    buffer = chunks.pop() ?? "";
    for (const chunk of chunks) {
      flushEvent(chunk);
    }
  }

  if (buffer.trim()) {
    flushEvent(buffer);
  }
}
