// SlideActual.jsx — observed claim rates (slide_03_actual_rate.py).
import React from "react";
import { RatePage } from "../ratepage.jsx";

const OPENING =
  "Observed events divided by the exposure that was actually in force for the selected " +
  "window, scaled by the sidebar rate basis. For the four incidence lines the events " +
  "are claims on the numerator basis chosen in the sidebar; for IP termination they are " +
  "observed return-to-work terminations.";

export function SlideActual({ store, state }) {
  return <RatePage store={store} state={state} column="ObservedRate"
    heading="Actual experience rate" opening={OPENING} />;
}
