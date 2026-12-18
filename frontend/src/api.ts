export const API_URL = (import.meta.env.VITE_API_URL ?? "http://localhost:8000").replace(/\/$/, "");

export async function api(path: string, body?: unknown, signal?: AbortSignal, method?: "PUT" | "PATCH" | "DELETE") {
  const response = await fetch(API_URL + path, {
    method: method ?? (body === undefined ? "GET" : "POST"),
    headers: { Authorization: "Bearer " + localStorage.getItem("token"), "Content-Type": "application/json" },
    body: JSON.stringify(body), signal
  });
  if (response.status === 401 && localStorage.getItem("token")) {
    // Expired or revoked session: sign out instead of leaving every page failing.
    localStorage.removeItem("token");
    localStorage.removeItem("role");
    window.location.assign("/login?expired=1");
    throw new Error("Your session has expired. Please sign in again.");
  }
  const data = await response.json();
  if (!response.ok) throw new Error(typeof data.detail === "string" ? data.detail :
    data.detail?.[0]?.msg || "Request failed. Please try again.");
  return data;
}

export function accountKey() {
  try {
    const payload = localStorage.getItem("token")!.split(".")[1].replace(/-/g, "+").replace(/_/g, "/");
    return "judge:" + JSON.parse(atob(payload)).sub + ":";
  } catch { return ""; }
}

/** Read a server-sent event stream with the session token (EventSource cannot send it).
 *  Calls onData with each parsed `data:` payload; resolves when the server ends the stream. */
export async function stream(path: string, onData: (data: any) => void, signal: AbortSignal) {
  const response = await fetch(API_URL + path, {
    headers: { Authorization: "Bearer " + localStorage.getItem("token") }, signal });
  if (!response.ok || !response.body) throw new Error("Live updates unavailable.");
  const reader = response.body.pipeThrough(new TextDecoderStream()).getReader();
  let buffer = "";
  for (;;) {
    const { value, done } = await reader.read();
    if (done) return;
    buffer += value;
    let end;
    while ((end = buffer.indexOf("\n\n")) >= 0) {
      const block = buffer.slice(0, end);
      buffer = buffer.slice(end + 2);
      const data = block.split("\n").filter(line => line.startsWith("data: ")).map(line => line.slice(6)).join("\n");
      if (data) onData(JSON.parse(data));
    }
  }
}
