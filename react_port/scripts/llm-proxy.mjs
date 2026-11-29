#!/usr/bin/env node
// llm-proxy.mjs — tiny CORS front for a LAN OpenAI-compatible server that omits CORS
// headers. The browser cannot talk to http://192.168.1.59:8080 cross-origin; point the
// dashboard's Model endpoint at http://localhost:8788/v1 instead and run this beside it.
//   node scripts/llm-proxy.mjs [--port 8788] [--target http://192.168.1.59:8080]
import http from "node:http";

const args = process.argv.slice(2);
const arg = (n, d) => { const i = args.indexOf(n); return i >= 0 && args[i + 1] ? args[i + 1] : d; };
const PORT = Number(arg("--port", "8788"));
const TARGET = new URL(arg("--target", "http://192.168.1.59:8080"));

const cors = (res) => {
  res.setHeader("Access-Control-Allow-Origin", "*");
  res.setHeader("Access-Control-Allow-Methods", "POST, GET, OPTIONS");
  res.setHeader("Access-Control-Allow-Headers", "*");
  res.setHeader("Access-Control-Max-Age", "86400");
};

http.createServer(async (req, res) => {
  cors(res);
  if (req.method === "OPTIONS") { res.writeHead(204); res.end(); return; }
  const chunks = [];
  for await (const c of req) chunks.push(c);
  const body = Buffer.concat(chunks);
  try {
    const upstream = await fetch(new URL(req.url, TARGET), {
      method: req.method,
      headers: { "content-type": req.headers["content-type"] || "application/json", ...(req.headers.authorization ? { authorization: req.headers.authorization } : {}) },
      body: req.method === "GET" ? undefined : body,
    });
    const data = Buffer.from(await upstream.arrayBuffer());
    res.writeHead(upstream.status, { "content-type": upstream.headers.get("content-type") || "application/json" });
    res.end(data);
  } catch (e) {
    res.writeHead(502, { "content-type": "application/json" });
    res.end(JSON.stringify({ error: { message: `llm-proxy could not reach ${TARGET}: ${e.message}` } }));
  }
}).listen(PORT, "127.0.0.1", () => console.log(`llm-proxy: http://127.0.0.1:${PORT}/v1 → ${TARGET}`));
