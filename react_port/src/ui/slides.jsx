// slides.jsx — slide registry (labels mirror the Streamlit nav). Implementations land in ./slides/.
import { SlideIntro } from "./slides/SlideIntro.jsx";
import { SlideAE } from "./slides/SlideAE.jsx";
import { SlideActual } from "./slides/SlideActual.jsx";
import { SlideAssumption } from "./slides/SlideAssumption.jsx";
import { SlideStats } from "./slides/SlideStats.jsx";
import { SlideLLM } from "./slides/SlideLLM.jsx";
import { SlideAsk } from "./slides/SlideAsk.jsx";
import { SlideReport } from "./slides/SlideReport.jsx";
import { SlideAudit } from "./slides/SlideAudit.jsx";
import { SlideRecords } from "./slides/SlideRecords.jsx";
import { SlideArch } from "./slides/SlideArch.jsx";

export const SLIDES = [
  { id: "intro", label: "Introduction", Render: SlideIntro },
  { id: "ae", label: "Experience vs Assumption", Render: SlideAE },
  { id: "actual", label: "Actual Rate", Render: SlideActual },
  { id: "assumption", label: "Assumption Rate", Render: SlideAssumption },
  { id: "stats", label: "Statistical Screen", Render: SlideStats },
  { id: "llm", label: "LLM Recommendations", Render: SlideLLM, hideInEmbed: true },
  { id: "ask", label: "Ask the Data", Render: SlideAsk, hideInEmbed: true },
  { id: "report", label: "Report Builder", Render: SlideReport },
  { id: "audit", label: "Audit Trail", Render: SlideAudit },
  { id: "records", label: "Records and Purging", Render: SlideRecords },
  { id: "arch", label: "Architecture", Render: SlideArch },
];
