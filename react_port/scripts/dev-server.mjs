// dev-server.mjs — serves dist/ (what `python3 -m http.server 8722` did) plus one
// shared state endpoint so run results survive a refresh, a browser restart, or a
// different browser on this machine: the page mirrors its eid.* localStorage keys
// here (POST /__eid-state) and hydrates from it on load (GET /__eid-state).
//
// Merge rule: per-key last-write-wins. Each key carries a client write timestamp in
// `at`; a pushed key replaces the stored one only when its stamp is at least as new.
// One file, one writer per key — this box has a single user, so no locking beyond
// write-tmp-then-rename.
import { createServer } from "node:http";
import { readFile, writeFile, rename, mkdir } from "node:fs/promises";
import { join, dirname, normalize, extname } from "node:path";
import { fileURLToPath } from "node:url";

const ROOT = join(dirname(fileURLToPath(import.meta.url)), "..", "dist");
const STATE_DIR = join(dirname(fileURLToPath(import.meta.url)), "..", "state");
const STATE = join(STATE_DIR, "eid-state.json");
const MIME = { ".html": "text/html", ".js": "text/javascript", ".css": "text/css", ".json": "application/json", ".png": "image/png", ".woff2": "font/woff2", ".ico": "image/x-icon" };

const readState = async () => {
  try { return JSON.parse(await readFile(STATE, "utf8")); } catch { return { keys: {}, at: {} }; }
};

const server = createServer(async (req, res) => {
  try {
    const url = new URL(req.url, "http://localhost");
    if (url.pathname === "/__eid-state") {
      if (req.method === "GET") {
        const s = await readState();
        res.writeHead(200, { "content-type": "application/json", "cache-control": "no-store" });
        return res.end(JSON.stringify(s));
      }
      if (req.method === "POST") {
        let body = "";
        req.on("data", (d) => { body += d; if (body.length > 64e6) req.destroy(); });
        req.on("end", async () => {
          try {
            const incoming = JSON.parse(body);
            const cur = await readState();
            for (const [k, at] of Object.entries(incoming.at || {})) {
              if (!k.startsWith("eid.")) continue;
              if ((cur.at[k] || 0) <= at) {
                if (incoming.keys[k] === null || incoming.keys[k] === undefined) { delete cur.keys[k]; delete cur.at[k]; }
                else { cur.keys[k] = incoming.keys[k]; cur.at[k] = at; }
              }
            }
            cur.savedAt = Date.now();
            await mkdir(STATE_DIR, { recursive: true });
            await writeFile(STATE + ".tmp", JSON.stringify(cur));
            await rename(STATE + ".tmp", STATE);
            res.writeHead(200, { "content-type": "application/json" });
            res.end(JSON.stringify({ ok: true }));
          } catch (e) { res.writeHead(400); res.end(String(e && e.message || e)); }
        });
        return;
      }
      res.writeHead(405); return res.end();
    }
    let p = decodeURIComponent(url.pathname);
    if (p === "/") p = "/experience-investigation.html";
    const file = normalize(join(ROOT, p));
    if (!file.startsWith(ROOT)) { res.writeHead(403); return res.end("forbidden"); }
    const data = await readFile(file);
    res.writeHead(200, { "content-type": MIME[extname(file)] || "application/octet-stream", "cache-control": "no-store" });
    res.end(data);
  } catch {
    res.writeHead(404); res.end("not found");
  }
});

server.listen(8722, "0.0.0.0", () => console.log("eid dev-server on http://127.0.0.1:8722 (dist + /__eid-state)"));
