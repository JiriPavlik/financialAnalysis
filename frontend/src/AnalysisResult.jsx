import Markdown from "react-markdown";
import ChartCard from "./ChartCard.jsx";

const TOOL_LABELS = {
  query_database: "Queried database",
  search_documents: "Searched documents",
  create_chart: "Created chart",
};

function describe(step) {
  const i = step.input || {};
  if (step.tool === "query_database") return i.purpose || i.sql;
  if (step.tool === "search_documents") return `"${i.query}"${i.company ? ` in ${i.company}` : ""}`;
  if (step.tool === "create_chart") return i.title;
  return "";
}

export default function AnalysisResult({ result }) {
  return (
    <div className="result">
      <article className="card answer">
        <Markdown>{result.answer}</Markdown>
      </article>

      {result.charts.length > 0 && (
        <div className="charts">
          {result.charts.map((c) => <ChartCard key={c.id} chart={c} />)}
        </div>
      )}

      <div className="two-col">
        {result.sources.length > 0 && (
          <section className="card">
            <h3>Document sources</h3>
            <ul className="sources">
              {result.sources.map((s) => (
                <li key={s.id}>
                  <details>
                    <summary>
                      <strong>{s.source}</strong> <span className="muted">· {s.section}</span>
                    </summary>
                    <p className="small">{s.text}</p>
                  </details>
                </li>
              ))}
            </ul>
          </section>
        )}
        <section className="card">
          <h3>Agent steps</h3>
          <ol className="steps">
            {result.steps.map((s, i) => (
              <li key={i} className={s.ok ? "" : "step-error"}>
                <details>
                  <summary>
                    {s.ok ? "✓" : "✗"} {TOOL_LABELS[s.tool] || s.tool}: <span className="muted">{describe(s)}</span>
                  </summary>
                  <pre>{JSON.stringify(s.input, null, 2)}</pre>
                  {s.error && <p className="error small">{s.error}</p>}
                </details>
              </li>
            ))}
          </ol>
          <p className="muted small">
            Tokens: {result.usage.input_tokens.toLocaleString()} in · {result.usage.output_tokens.toLocaleString()} out
          </p>
        </section>
      </div>
    </div>
  );
}
