export const API_URL = (import.meta.env.VITE_API_URL ?? "http://localhost:8000").replace(/\/$/, "");

export async function api(path: string, body?: unknown, signal?: AbortSignal) {
  const response = await fetch(API_URL + path, {
    method: body === undefined ? "GET" : "POST",
    headers: { Authorization: "Bearer " + localStorage.getItem("token"), "Content-Type": "application/json" },
    body: JSON.stringify(body), signal
  });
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
