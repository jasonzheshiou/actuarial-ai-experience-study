// llm.js — browser-side client for any OpenAI-compatible chat endpoint.
// Settings live in localStorage under "eid.llm". Nothing here runs server-side;
// the embedded sample build simply ships with no endpoint configured.
const KEY = "eid.llm";

export const LLM_DEFAULTS = {
  baseUrl: "http://192.168.1.59:8080/v1",
  model: "Qwen3.8-Flash-Next",
  apiKey: "",
  temperature: 0.2,
  enabled: false,
};

export function loadLLMSettings() {
  try {
    return { ...LLM_DEFAULTS, ...(JSON.parse(localStorage.getItem(KEY)) || {}) };
  } catch {
    return { ...LLM_DEFAULTS };
  }
}
export function saveLLMSettings(s) {
  localStorage.setItem(KEY, JSON.stringify(s));
}

export function llmReady(s) {
  return s.enabled && s.baseUrl && s.model;
}

/** One chat call. Returns { text, raw } or throws Error with a readable message. */
export async function chat(settings, messages, { signal, maxTokens = 1600 } = {}) {
  const url = settings.baseUrl.replace(/\/+$/, "") + "/chat/completions";
  const headers = { "Content-Type": "application/json" };
  if (settings.apiKey) headers.Authorization = `Bearer ${settings.apiKey}`;
  const res = await fetch(url, {
    method: "POST",
    headers,
    signal,
    body: JSON.stringify({
      model: settings.model,
      messages,
      temperature: settings.temperature,
      max_tokens: maxTokens,
      stream: false,
    }),
  });
  if (!res.ok) {
    const body = await res.text().catch(() => "");
    throw new Error(`HTTP ${res.status} from ${url}${body ? ": " + body.slice(0, 300) : ""}`);
  }
  const raw = await res.json();
  const text = raw?.choices?.[0]?.message?.content ?? "";
  if (!String(text).trim()) throw new Error("The model returned an empty answer.");
  return { text: String(text), raw };
}
