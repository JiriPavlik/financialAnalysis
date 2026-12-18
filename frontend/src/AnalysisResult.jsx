import Markdown from "react-markdown";
import { FormattedMessage, useIntl } from "react-intl";
import ChartCard from "./ChartCard.jsx";

const TOOL_LABEL_IDS = {
  query_database: "result.steps.tool.query_database",
  search_documents: "result.steps.tool.search_documents",
  create_chart: "result.steps.tool.create_chart",
};

function describe(intl, step) {
  const i = step.input || {};
  if (step.tool === "query_database") return i.purpose || i.sql;
  if (step.tool === "search_documents") {
    return i.company
      ? intl.formatMessage({ id: "result.steps.searchQueryInCompany" }, { query: i.query, company: i.company })
      : intl.formatMessage({ id: "result.steps.searchQuery" }, { query: i.query });
  }
  if (step.tool === "create_chart") return i.title;
  return "";
}

// Model output is rendered without raw HTML and without images: an image URL written by
// the model would make the browser send a request (and any data in the URL) to that host.
const markdownComponents = {
  a: ({ node, ...props }) => <a {...props} target="_blank" rel="noopener noreferrer nofollow" />,
};

// Rich-text tags used inside messages, e.g. "<b>{source}</b> <muted>· {section}</muted>".
const bold = (chunks) => <strong>{chunks}</strong>;
const muted = (chunks) => <span className="muted">{chunks}</span>;

function PrivacyNote({ result }) {
  const intl = useIntl();
  const masked = Object.entries(result.masked || {});
  if (!masked.length) {
    return (
      <p className="muted small">
        <FormattedMessage id="result.privacy.none" />
      </p>
    );
  }
  const total = masked.reduce((n, [, c]) => n + c, 0);
  return (
    <details className="small privacy">
      <summary>
        <FormattedMessage id="result.privacy.masked" values={{ total }} />
      </summary>
      <p className="muted">
        {masked
          .map(([kind, count]) =>
            intl.formatMessage(
              { id: "result.privacy.kindCount" },
              { kind: kind.replace(/_/g, " ").toLowerCase(), count },
            ),
          )
          .join(" · ")}
      </p>
      <p className="muted">
        <FormattedMessage id="result.privacy.questionSent" values={{ question: result.question_sent }} />
      </p>
    </details>
  );
}

export default function AnalysisResult({ result }) {
  const intl = useIntl();
  return (
    <div className="result">
      <article className="card answer">
        <Markdown skipHtml disallowedElements={["img"]} unwrapDisallowed components={markdownComponents}>
          {result.answer}
        </Markdown>
        <PrivacyNote result={result} />
      </article>

      {result.charts.length > 0 && (
        <div className="charts">
          {result.charts.map((c) => (
            <ChartCard key={c.id} chart={c} />
          ))}
        </div>
      )}

      <div className="two-col">
        {result.sources.length > 0 && (
          <section className="card">
            <h3>
              <FormattedMessage id="result.sources.heading" />
            </h3>
            <ul className="sources">
              {result.sources.map((s) => (
                <li key={s.id}>
                  <details>
                    <summary>
                      <FormattedMessage
                        id="result.sources.item"
                        values={{ source: s.source, section: s.section, b: bold, muted }}
                      />
                    </summary>
                    <p className="small">{s.text}</p>
                  </details>
                </li>
              ))}
            </ul>
          </section>
        )}
        <section className="card">
          <h3>
            <FormattedMessage id="result.steps.heading" />
          </h3>
          <ol className="steps">
            {result.steps.map((s, i) => (
              <li key={i} className={s.ok ? "" : "step-error"}>
                <details>
                  <summary>
                    <FormattedMessage
                      id="result.steps.summary"
                      values={{
                        status: intl.formatMessage({ id: s.ok ? "result.steps.ok" : "result.steps.failed" }),
                        label: TOOL_LABEL_IDS[s.tool] ? intl.formatMessage({ id: TOOL_LABEL_IDS[s.tool] }) : s.tool,
                        detail: describe(intl, s),
                        muted,
                      }}
                    />
                  </summary>
                  <pre>{JSON.stringify(s.input, null, 2)}</pre>
                  {s.error && <p className="error small">{s.error}</p>}
                </details>
              </li>
            ))}
          </ol>
          <p className="muted small">
            <FormattedMessage
              id="result.tokens"
              values={{ input: result.usage.input_tokens, output: result.usage.output_tokens }}
            />
          </p>
        </section>
      </div>
    </div>
  );
}
