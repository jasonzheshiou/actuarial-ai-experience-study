// SlideIntro.jsx — landing slide: a short narrated tour of the whole dashboard,
// embedded inline (sibling file next to the built page — same folder on GitHub
// Pages and in the local dist). preload="metadata" so the page never waits on
// the video; the controls hand playback to the visitor.
import React from "react";

const TOUR_FILE = "./Experience-Investigation-Dashboard-Tour.mp4";

export function SlideIntro() {
  return (
    <div>
      <h2 className="slide-h">Introduction</h2>
      <p style={{ fontSize: "1.05rem", lineHeight: 1.65, margin: "0 0 .9rem" }}>
        One portfolio, one set of assumptions, one honest read. This dashboard computes
        actual-over-expected for every benefit line, screens it statistically, lets a model
        comment only on figures it was given, and assembles a sealed report you can defend.
        Watch the two-minute tour below, then navigate from the sidebar — every slide you
        click is live, on the same numbers.
      </p>
      <video
        controls
        preload="metadata"
        playsInline
        style={{
          width: "100%",
          maxWidth: 960,
          borderRadius: 12,
          border: "1px solid var(--line)",
          background: "#000",
          display: "block",
          margin: "0 0 .8rem",
        }}
      >
        <source src={TOUR_FILE} type="video/mp4" />
        Your browser cannot play the tour video — it ships beside this page as{" "}
        <code>Experience-Investigation-Dashboard-Tour.mp4</code>.
      </video>
      <p style={{ fontSize: ".92rem", lineHeight: 1.6 }}>
        The tour covers: switching measure and factor, the two sides of every A/E, the
        statistical screen and its charts, model recommendations and the exact figures they
        may quote, asking the data in plain English, curating findings into a report, the
        audit trail, record retention — and the in-app architecture map on the last slide.
      </p>
    </div>
  );
}
