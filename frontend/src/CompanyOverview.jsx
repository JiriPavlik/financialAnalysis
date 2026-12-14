import { useEffect, useMemo, useState } from "react";
import { getFinancials } from "./api.js";
import { fmtNumber, pct } from "./format.js";
import ChartCard from "./ChartCard.jsx";

function Stat({ label, value, unit, delta }) {
  return (
    <div className="card stat">
      <div className="muted small">{label}</div>
      <div className="stat-value">
        {value}
        <span className="stat-unit">{unit}</span>
      </div>
      {delta != null && (
        <div className="small muted">
          {delta >= 0 ? "▲" : "▼"} {Math.abs(delta)}% vs same quarter last year
        </div>
      )}
    </div>
  );
}

export default function CompanyOverview({ companies }) {
  const [ticker, setTicker] = useState(companies[0]?.ticker);
  const [rows, setRows] = useState([]);
  const [error, setError] = useState(null);

  useEffect(() => {
    if (!ticker) return;
    setError(null);
    getFinancials(ticker).then(setRows).catch((e) => setError(e.message));
  }, [ticker]);

  const charts = useMemo(() => {
    const data = rows.map((r) => ({
      period: r.period,
      revenue: r.revenue,
      net_income: r.net_income,
      gross_margin_pct: pct(r.gross_profit, r.revenue),
      operating_margin_pct: pct(r.operating_income, r.revenue),
    }));
    return [
      { id: "rev", title: "Revenue and net income", chart_type: "bar", x_key: "period",
        y_keys: ["revenue", "net_income"], y_label: "USD millions", data },
      { id: "margin", title: "Gross and operating margin", chart_type: "line", x_key: "period",
        y_keys: ["gross_margin_pct", "operating_margin_pct"], y_label: "%", data },
    ];
  }, [rows]);

  const last = rows.at(-1);
  const yearAgo = rows.at(-5);
  const company = companies.find((c) => c.ticker === ticker);

  return (
    <section>
      <div className="section-head">
        <h2>Company overview</h2>
        <select value={ticker} onChange={(e) => setTicker(e.target.value)} aria-label="Company">
          {companies.map((c) => (
            <option key={c.ticker} value={c.ticker}>{c.name} ({c.ticker})</option>
          ))}
        </select>
      </div>
      {error && <p className="error">{error}</p>}
      {company && <p className="muted small">{company.sector} · figures in millions of {company.currency}</p>}
      {last && (
        <div className="stats">
          <Stat label={`Revenue, ${last.period}`} value={fmtNumber(last.revenue)} unit=" M"
            delta={yearAgo ? pct(last.revenue - yearAgo.revenue, yearAgo.revenue) : null} />
          <Stat label="Gross margin" value={pct(last.gross_profit, last.revenue)} unit="%" />
          <Stat label="Net margin" value={pct(last.net_income, last.revenue)} unit="%" />
          <Stat label="Liabilities / assets" value={pct(last.total_liabilities, last.total_assets)} unit="%" />
        </div>
      )}
      <div className="charts">
        {rows.length > 0 && charts.map((c) => <ChartCard key={c.id} chart={c} />)}
      </div>
    </section>
  );
}
