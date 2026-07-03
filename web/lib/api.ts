// Server-only helper: the browser never sees API_BASE_URL. All calls go through the
// Next.js route handlers under /app/api/*, which use this to reach the FastAPI backend.

export const API_BASE_URL = process.env.API_BASE_URL || "http://localhost:8000";

export async function backendFetch(path: string, init?: RequestInit): Promise<Response> {
  const url = `${API_BASE_URL}${path}`;
  return fetch(url, {
    ...init,
    headers: { "content-type": "application/json", ...(init?.headers || {}) },
    cache: "no-store",
  });
}
