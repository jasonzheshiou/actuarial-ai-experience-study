// seed.js — the shipped record. The recommendations, chat answers, report drafts and
// call ledger captured during development ride inside the bundle (gzip+base64,
// window.__EID_SEED_B64). On the FIRST visit in a browser — any browser, anywhere the
// file is hosted — they are written into localStorage, so demo mode and the Records
// slides show real results on a fresh machine. One-shot by design: the marker is set
// first, so a reviewer who presses Purge is never re-seeded against their wishes.
const KEYS = ["eid.recs", "eid.chat", "eid.drafts", "eid.savedreport", "eid.reports", "eid.knowledge", "eid.llmcalls", "eid.sections", "eid.statscache"];

async function gunzip(b64) {
  const bin = Uint8Array.from(atob(b64), (c) => c.charCodeAt(0));
  const stream = new Blob([bin]).stream().pipeThrough(new DecompressionStream("gzip"));
  return JSON.parse(await new Response(stream).text());
}

export async function seedRecord() {
  try {
    if (localStorage.getItem("eid.seeded")) return;
    localStorage.setItem("eid.seeded", "1"); // even if seeding fails, never retry silently
    const b64 = window.__EID_SEED_B64;
    if (!b64) return;
    const recs = await gunzip(b64);
    for (const k of KEYS) {
      if (recs[k] && localStorage.getItem(k) === null) localStorage.setItem(k, recs[k]);
    }
  } catch {
    // no DecompressionStream, no seed blob, private mode — the app runs without it
  }
}
