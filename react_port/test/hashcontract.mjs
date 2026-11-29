// hashcontract.mjs — regression test for the report self-hash (goal audit requirement).
// Proves the invariant the Audit Trail page promises: the SHA-256 printed in the report
// footer equals the SHA-256 of every line above it, i.e. `head -n -1 report.md | sha256sum`.
// Uses the real production code (reporthash.js), which runs headless in Node ≥ 19.
import { sha256Hex, finalizeReport } from "../src/ui/reporthash.js";
import { createHash } from "node:crypto";

let failures = 0;
const check = (name, cond) => { console.log((cond ? "ok  " : "FAIL") + " " + name); if (!cond) failures++; };

// sha256Hex must equal node's own sha256 for arbitrary unicode input.
const sample = "Experience investigation — A/E review · IP ran at 1.144× · emoji ✅\n";
const nodeSha = createHash("sha256").update(Buffer.from(sample, "utf8")).digest("hex");
check("sha256Hex matches node crypto (unicode incl. em-dash/×/emoji)", await sha256Hex(sample) === nodeSha);

// finalizeReport: the recorded hash equals sha256 of everything above the final line.
const doc = "# Experience investigation — A/E review\n\n## 1. Executive summary\nIP ran at A/E 1.144 (Byar CI 1.102–1.188) over the window.\n\n## Appendix — methods\nBundle fingerprint `eb4122913c2c5339`.\n\n";
const { text, sha256 } = await finalizeReport(doc);
const lines = text.split("\n");
const lastLine = lines.filter((l) => l.length).at(-1);
check("final non-empty line carries the hash", lastLine.includes(`sha256:${sha256}`));
check("hash is 64 hex chars", /^[0-9a-f]{64}$/.test(sha256));

// Reproduce the documented shell verification: strip the hash line (head -n -1),
// re-hash what remains, expect the recorded hash back.
const aboveHash = text.slice(0, text.lastIndexOf(lastLine)).replace(/\s*$/, "") + "\n";
check("head -n -1 equivalent reproduces the recorded hash", await sha256Hex(aboveHash) === sha256);

// Tamper detection: change one character above the hash line -> hash must change.
const tampered = text.replace("1.144", "1.145");
const tamperedAbove = tampered.slice(0, tampered.lastIndexOf(lastLine)).replace(/\s*$/, "") + "\n";
check("one edited figure changes the recomputed hash (detects tampering)", (await sha256Hex(tamperedAbove)) !== sha256);

// The hash line must not be inside its own hash input (self-exclusion).
check("hash line is NOT covered by its own hash", (await sha256Hex(text)) !== sha256);

console.log(failures ? `\n${failures} FAILURES` : "\nALL PASS");
process.exit(failures ? 1 : 0);
