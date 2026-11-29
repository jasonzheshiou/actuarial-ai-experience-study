// SlideRecords.jsx — Records and Purging, adapted for the browser: there is no
// derived.sqlite3 here; "workings" are the frames held in this page's memory.
import React from "react";
import { MD, Note, Expander } from "../common.jsx";
import { fmtInt } from "../common.jsx";

export function SlideRecords({ store }) {
  const frames = store.frames;
  const lists = Object.keys(frames).filter((k) => Array.isArray(frames[k]));
  const rows = lists.reduce((a, k) => a + frames[k].length, 0);
  const bytes = (() => {
    try { return JSON.stringify(frames).length; } catch { return 0; }
  })();
  return (
    <>
      <h2 className="slide-h">Records and Purging</h2>
      <hr className="hair" />
      <MD text={`Two things are kept. The **derived store** holds work already done — the frames, keyed to the bundle, window and code that produced it, so a matching view is retrieved instead of recomputed. The **audit trail** holds every run's entries about what was loaded, priced and withheld. Nothing removes anything automatically; old entries are old, not wrong. This embedded build keeps both *in this page's memory only*: reloading the page starts clean, and no file on this machine is read or written.`} />
      <hr className="hair" />
      <h3>Derived workings</h3>
      <Note>
        {`${lists.length} frames · ${fmtInt(rows)} rows · about ${Math.round(bytes / 1024 / 1024)} MB held in this tab's memory (page session only — nothing is written to disk).`}
      </Note>
      <Expander title="Frame inventory">
        <ul className="eid-audit">
          {lists.map((k) => <li key={k} className="mono">{k} — {fmtInt(frames[k].length)} rows</li>)}
        </ul>
      </Expander>
      <h3>The audit trail</h3>
      <Note>
        {(store.frames.audit_census || []).length} entries from the current computation live on the Audit Trail page. Clearing the workings below clears them too.
      </Note>
      <h3>Purge</h3>
      <MD text="Purging throws away the frames and the trail built in this page and returns the analysis settings to their defaults — the same thing the sidebar's *Refresh the dashboard* button does. Use it when a bundle's numbers need to be rebuilt from scratch." />
      <button className="eid-btn" onClick={() => window.location.reload()}>Purge this page and reload</button>
    </>
  );
}
