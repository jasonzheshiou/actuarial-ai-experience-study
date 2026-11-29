// llm.js — browser-side client for any OpenAI-compatible chat endpoint.
// Settings live in localStorage under "eid.llm". Nothing here runs server-side;
// the embedded sample build simply ships with no endpoint configured.
const KEY = "eid.llm";

// Defaults mirror the developer's own harness session against the same gateway:
// Qwen3.8-Flash-Next at xhigh thinking, the server's advertised caps (context 262,144
// tokens, completion cap 65,536 from /v1/models). reasoning_effort is the OpenAI
// standard knob; this particular server fixes thinking depth itself and ignores it,
// but servers that honour it get the same instruction.
export const LLM_DEFAULTS = {
  baseUrl: "http://192.168.1.59:8080/v1",
  model: "Qwen3.8-Flash-Next",
  apiKey: "",
  temperature: 1.0,
  enabled: false,
  reasoningEffort: "xhigh",
  maxTokens: 65536,
  contextLength: 262144,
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
export async function chat(settings, messages, { signal, maxTokens } = {}) {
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
      max_tokens: maxTokens ?? settings.maxTokens ?? LLM_DEFAULTS.maxTokens,
      ...(settings.reasoningEffort ? { reasoning_effort: settings.reasoningEffort } : {}),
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
