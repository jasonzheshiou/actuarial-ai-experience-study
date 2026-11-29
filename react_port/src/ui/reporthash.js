// reporthash.js — the report self-hash, extracted so it is importable in Node tests
// (reportkit pulls in React/localStorage and cannot be imported headless). crypto.subtle
// is global in browsers and in Node ≥ 19, so the exact production code runs under test.
//
// Beyond Streamlit by user instruction: every built report carries a SHA-256 of its own
// content, so a downloaded .md can be proved unchanged AND traced to the build record
// (eid.reports) that logged which data, which curated insights and which section drafts
// produced it. The hash covers every character ABOVE the hash line, so verification is
// one command:  head -n -1 report.md | sha256sum
export async function sha256Hex(text) {
  const buf = await crypto.subtle.digest("SHA-256", new TextEncoder().encode(text));
  return [...new Uint8Array(buf)].map((b) => b.toString(16).padStart(2, "0")).join("");
}

export async function finalizeReport(text) {
  const canon = text.replace(/\s+$/, "") + "\n";
  const sha256 = await sha256Hex(canon);
  const line = `- **Report hash**: \`sha256:${sha256}\` — the hash of every character above this line. Re-computing it (\`head -n -1 this-file | sha256sum\`) proves the file is unchanged since it was built; the build record in this browser (eid.reports) links this hash to the data bytes, curated insights and section drafts that produced it.`;
  return { text: canon + line + "\n", sha256 };
}
