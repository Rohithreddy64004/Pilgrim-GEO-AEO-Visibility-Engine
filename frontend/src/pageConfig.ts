export type PageKey =
  | "overview"
  | "questions"
  | "visibility"
  | "content"
  | "pipeline"
  | "sources";

export const NAV_ITEMS: { key: PageKey; label: string; glyph: string }[] = [
  { key: "overview", label: "Overview", glyph: "OV" },
  { key: "questions", label: "Audience questions", glyph: "AQ" },
  { key: "visibility", label: "Share of voice", glyph: "SV" },
  { key: "content", label: "Content recommendations", glyph: "CR" },
  { key: "pipeline", label: "Pipeline", glyph: "PL" },
  { key: "sources", label: "Sources & data quality", glyph: "DQ" },
];

export const PAGE_COPY: Record<PageKey, { eyebrow: string; title: string; description: string }> = {
  overview: {
    eyebrow: "Intelligence workspace",
    title: "Overview",
    description: "A grounded view of customer questions and AI-generated brand mentions.",
  },
  questions: {
    eyebrow: "Customer understanding",
    title: "Audience questions",
    description: "Explore grouped questions with their original provider records and source links.",
  },
  visibility: {
    eyebrow: "Model measurement",
    title: "Share of voice",
    description: "Compare brands only where actual Gemini evaluation results are available.",
  },
  content: {
    eyebrow: "Editorial workspace",
    title: "Content recommendations",
    description: "Source-linked drafts are shown only when they match verified question groups.",
  },
  pipeline: {
    eyebrow: "Operations",
    title: "Pipeline",
    description: "Review execution history and explicitly confirm any metered live run.",
  },
  sources: {
    eyebrow: "Data integrity",
    title: "Sources & data quality",
    description: "Inspect provider provenance, ingestion outcomes, and available record coverage.",
  },
};
