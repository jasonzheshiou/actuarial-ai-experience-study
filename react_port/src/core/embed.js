// embed.js — the published copy on stack.html runs inside an iframe.
// Opening with ?embed=1 turns every model call off, hides the model-settings entry,
// and reports the document height to the host so the frame never scrolls internally.
export const EMBED = typeof window !== "undefined" &&
  new URLSearchParams(window.location.search).has("embed");

export function startHeightReporter() {
  if (typeof window === "undefined" || !EMBED || window.parent === window) return () => {};
  let last = 0, queued = 0;
  const send = () => {
    queued = 0;
    const h = Math.ceil(document.documentElement.getBoundingClientRect().height);
    if (Math.abs(h - last) <= 2) return;
    last = h;
    window.parent.postMessage({ type: "eid-height", height: h }, "*");
  };
  const observer = new ResizeObserver(() => { if (!queued) queued = requestAnimationFrame(send); });
  observer.observe(document.documentElement);
  send();
  return () => observer.disconnect();
}
