import { useEffect, useState } from "react";
import { analyze, getCompanies } from "./api.js";
import CompanyOverview from "./CompanyOverview.jsx";
import AnalysisResult from "./AnalysisResult.jsx";

const EXAMPLES = [
  "Why did Northwind Retail's gross margin fall in 2024, and has it recovered?",
  "Compare revenue growth and profitability of all three companies over the last 3 years.",
  "How did the Velorin launch affect Helix Biotherapeutics' margins?",
  "Is Aurora Renewable Energy's growth diluting shareholders? Show EPS and share count.",
];

export default function App() {
  const [companies, setCompanies] = useState([]);
  const [question, setQuestion] = useState("");
  const [loading, setLoading] = useState(false);
  const [result, setResult] = useState(null);
  const [error, setError] = useState(null);

  useEffect(() => {
    getCompanies().then(setCompanies).catch((e) => setError(`Backend not reachable: ${e.message}`));
  }, []);

  async function run(q) {
    const text = (q ?? question).trim();
    if (!text) return;
    setQuestion(text);
    setLoading(true);
    setError(null);
    setResult(null);
    try {
      setResult(await analyze(text));
    } catch (e) {
      setError(e.message);
    } finally {
      setLoading(false);
    }
  }

  return (
    <div className="viz-root">
      <header>
        <h1>Financial Analysis Agent</h1>
        <p className="muted">
          Ask a question. Claude queries the financial database, searches reports for context, and builds charts.
        </p>
        <p className="badge">Sample data: fictional companies and synthetic numbers</p>
      </header>

      <section className="card ask">
        <form onSubmit={(e) => { e.preventDefault(); run(); }}>
          <textarea
            value={question}
            onChange={(e) => setQuestion(e.target.value)}
            placeholder="e.g. How has Northwind's operating margin changed since 2023, and why?"
            rows={3}
            onKeyDown={(e) => { if (e.key === "Enter" && (e.metaKey || e.ctrlKey)) run(); }}
          />
          <button type="submit" disabled={loading || !question.trim()}>
            {loading ? "Analyzing…" : "Analyze"}
          </button>
        </form>
        <div className="examples">
          {EXAMPLES.map((ex) => (
            <button key={ex} className="chip" onClick={() => run(ex)} disabled={loading}>{ex}</button>
          ))}
        </div>
      </section>

      {error && <p className="error">{error}</p>}
      {loading && <p className="muted">The agent is working. This usually takes 20 to 60 seconds.</p>}
      {result && <AnalysisResult result={result} />}

      {companies.length > 0 && <CompanyOverview companies={companies} />}
    </div>
  );
}
