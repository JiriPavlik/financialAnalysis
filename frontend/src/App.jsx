import { useEffect, useState } from "react";
import { analyze, getCompanies, getToken, setToken, UnauthorizedError } from "./api.js";
import CompanyOverview from "./CompanyOverview.jsx";
import AnalysisResult from "./AnalysisResult.jsx";

const EXAMPLES = [
  "Why did Northwind Retail's gross margin fall in 2024, and has it recovered?",
  "Compare revenue growth and profitability of all three companies over the last 3 years.",
  "How did the Velorin launch affect Helix Biotherapeutics' margins?",
  "Is Aurora Renewable Energy's growth diluting shareholders? Show EPS and share count.",
  "Which loyalty customer segments and regions drive Northwind's sales, and what do complaints say?",
];

function SignIn({ onSignedIn, message }) {
  const [value, setValue] = useState("");
  return (
    <div className="viz-root">
      <form
        className="card signin"
        onSubmit={(e) => { e.preventDefault(); setToken(value.trim()); onSignedIn(); }}
      >
        <h1>Financial Analysis Agent</h1>
        <p className="muted">Enter the access token (APP_ACCESS_TOKEN in the server's .env).</p>
        {message && <p className="error">{message}</p>}
        <input type="password" value={value} onChange={(e) => setValue(e.target.value)}
          autoComplete="current-password" aria-label="Access token" />
        <button type="submit" disabled={value.trim().length < 24}>Sign in</button>
      </form>
    </div>
  );
}

export default function App() {
  const [signedIn, setSignedIn] = useState(Boolean(getToken()));
  const [authMessage, setAuthMessage] = useState(null);
  const [companies, setCompanies] = useState([]);
  const [question, setQuestion] = useState("");
  const [loading, setLoading] = useState(false);
  const [result, setResult] = useState(null);
  const [error, setError] = useState(null);

  function handleError(e) {
    if (e instanceof UnauthorizedError) {
      setSignedIn(false);
      setAuthMessage(e.message);
    } else {
      setError(e.message);
    }
  }

  useEffect(() => {
    if (signedIn) getCompanies().then(setCompanies).catch(handleError);
  }, [signedIn]);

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
      handleError(e);
    } finally {
      setLoading(false);
    }
  }

  if (!signedIn) {
    return <SignIn message={authMessage} onSignedIn={() => { setAuthMessage(null); setSignedIn(true); }} />;
  }

  return (
    <div className="viz-root">
      <header>
        <h1>Financial Analysis Agent</h1>
        <p className="muted">
          Ask a question. Claude queries the financial database, searches reports for context, and builds charts.
        </p>
        <p className="badge">Sample data: fictional companies and synthetic numbers</p>{" "}
        <p className="badge">Personal data is masked before anything is sent to Claude</p>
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
