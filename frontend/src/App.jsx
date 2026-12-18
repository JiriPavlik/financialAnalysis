import { useEffect, useState } from "react";
import { FormattedMessage, useIntl } from "react-intl";
import { analyze, getCompanies, getToken, setToken, UnauthorizedError } from "./api.js";
import { errorText } from "./i18n/errors.js";
import CompanyOverview from "./CompanyOverview.jsx";
import AnalysisResult from "./AnalysisResult.jsx";

const EXAMPLE_IDS = [
  "ask.example.grossMargin",
  "ask.example.compareGrowth",
  "ask.example.velorinLaunch",
  "ask.example.dilution",
  "ask.example.segments",
];

function SignIn({ onSignedIn, message }) {
  const intl = useIntl();
  const [value, setValue] = useState("");
  return (
    <div className="viz-root">
      <form
        className="card signin"
        onSubmit={(e) => {
          e.preventDefault();
          setToken(value.trim());
          onSignedIn();
        }}
      >
        <h1>
          <FormattedMessage id="app.title" />
        </h1>
        <p className="muted">
          <FormattedMessage id="signIn.prompt" />
        </p>
        {message && <p className="error">{message}</p>}
        <input
          type="password"
          value={value}
          onChange={(e) => setValue(e.target.value)}
          autoComplete="current-password"
          aria-label={intl.formatMessage({ id: "signIn.tokenLabel" })}
        />
        <button type="submit" disabled={value.trim().length < 24}>
          <FormattedMessage id="signIn.submit" />
        </button>
      </form>
    </div>
  );
}

export default function App() {
  const intl = useIntl();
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
      setAuthMessage(errorText(intl, e));
    } else {
      setError(errorText(intl, e));
    }
  }

  useEffect(() => {
    if (signedIn) getCompanies().then(setCompanies).catch(handleError);
    // handleError only calls state setters; re-running on its identity would refetch every render.
    // eslint-disable-next-line react-hooks/exhaustive-deps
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
    return (
      <SignIn
        message={authMessage}
        onSignedIn={() => {
          setAuthMessage(null);
          setSignedIn(true);
        }}
      />
    );
  }

  return (
    <div className="viz-root">
      <header>
        <h1>
          <FormattedMessage id="app.title" />
        </h1>
        <p className="muted">
          <FormattedMessage id="app.intro" />
        </p>
        <p className="badge">
          <FormattedMessage id="app.badge.sampleData" />
        </p>
        <p className="badge">
          <FormattedMessage id="app.badge.privacy" />
        </p>
      </header>

      <section className="card ask">
        <form
          onSubmit={(e) => {
            e.preventDefault();
            run();
          }}
        >
          <textarea
            value={question}
            onChange={(e) => setQuestion(e.target.value)}
            placeholder={intl.formatMessage({ id: "ask.placeholder" })}
            rows={3}
            onKeyDown={(e) => {
              if (e.key === "Enter" && (e.metaKey || e.ctrlKey)) run();
            }}
          />
          <button type="submit" disabled={loading || !question.trim()}>
            <FormattedMessage id={loading ? "ask.submitting" : "ask.submit"} />
          </button>
        </form>
        <div className="examples">
          {EXAMPLE_IDS.map((id) => {
            const example = intl.formatMessage({ id });
            return (
              <button key={id} className="chip" onClick={() => run(example)} disabled={loading}>
                {example}
              </button>
            );
          })}
        </div>
      </section>

      {error && <p className="error">{error}</p>}
      {loading && (
        <p className="muted">
          <FormattedMessage id="ask.working" />
        </p>
      )}
      {result && <AnalysisResult result={result} />}

      {companies.length > 0 && <CompanyOverview companies={companies} />}
    </div>
  );
}
