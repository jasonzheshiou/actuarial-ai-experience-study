#!/usr/bin/env node
// llm-proxy.mjs — tiny CORS front for a LAN OpenAI-compatible server that omits CORS
// headers. The browser cannot talk to http://192.168.1.59:8080 cross-origin; point the
// dashboard's Model endpoint at http://localhost:8788/v1 instead and run this beside it.
//   node scripts/llm-proxy.mjs [--port 8788] [--target http://192.168.1.59:8080]
// Upstream relay uses node:http, NOT global fetch: undici's default headersTimeout is
// 5 minutes, and a full-reasoning section generation legitimately takes longer than
// that to produce response headers — the old fetch relay turned a slow-but-healthy
// model call into a spurious 502. An http client socket with no timeout waits as long
// as the model needs; a genuinely dead host still fails on the TCP layer.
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

http.createServer((req, res) => {
  cors(res);
  if (req.method === "OPTIONS") { res.writeHead(204); res.end(); return; }
  const chunks = [];
  let up = null;
  req.on("data", (c) => chunks.push(c));
  req.on("end", () => {
    const body = Buffer.concat(chunks);
    up = http.request(
      {
        protocol: TARGET.protocol, hostname: TARGET.hostname, port: TARGET.port,
        path: req.url, method: req.method,
        headers: {
          "content-type": req.headers["content-type"] || "application/json",
          ...(req.headers.authorization ? { authorization: req.headers.authorization } : {}),
          ...(body.length ? { "content-length": String(body.length) } : {}),
        },
      },
      (upRes) => {
        res.writeHead(upRes.statusCode || 502, { "content-type": upRes.headers["content-type"] || "application/json" });
        upRes.pipe(res);
      },
    );
    up.setTimeout(0);
    up.on("error", (e) => {
      if (!res.headersSent) res.writeHead(502, { "content-type": "application/json" });
      res.end(JSON.stringify({ error: { message: `llm-proxy could not reach ${TARGET}: ${e.message}` } }));
    });
    if (req.method !== "GET") up.end(body); else up.end();
  });
  req.on("aborted", () => { if (up) up.destroy(); });
}).listen(PORT, "127.0.0.1", () => console.log(`llm-proxy: http://127.0.0.1:${PORT}/v1 → ${TARGET}`));
