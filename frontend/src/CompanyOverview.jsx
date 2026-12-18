import { useEffect, useMemo, useState } from "react";
import { FormattedMessage, useIntl } from "react-intl";
import { getFinancials } from "./api.js";
import { errorText } from "./i18n/errors.js";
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
          <FormattedMessage
            id="overview.stat.deltaVsYearAgo"
            values={{ direction: delta >= 0 ? "up" : "down", value: Math.abs(delta) }}
          />
        </div>
      )}
    </div>
  );
}

export default function CompanyOverview({ companies }) {
  const intl = useIntl();
  const [ticker, setTicker] = useState(companies[0]?.ticker);
  const [rows, setRows] = useState([]);
  const [error, setError] = useState(null);

  useEffect(() => {
    if (!ticker) return;
    getFinancials(ticker)
      .then((data) => {
        setError(null);
        setRows(data);
      })
      .catch((e) => setError(errorText(intl, e)));
  }, [ticker, intl]);

  const company = companies.find((c) => c.ticker === ticker);
  const currency = company?.currency ?? "USD";

  const charts = useMemo(() => {
    const data = rows.map((r) => ({
      period: r.period,
      revenue: r.revenue,
      net_income: r.net_income,
      gross_margin_pct: pct(r.gross_profit, r.revenue),
      operating_margin_pct: pct(r.operating_income, r.revenue),
    }));
    const t = (id) => intl.formatMessage({ id });
    const labels = {
      period: t("overview.series.period"),
      revenue: t("overview.series.revenue"),
      net_income: t("overview.series.netIncome"),
      gross_margin_pct: t("overview.series.grossMargin"),
      operating_margin_pct: t("overview.series.operatingMargin"),
    };
    return [
      {
        id: "rev",
        title: intl.formatMessage({ id: "overview.chart.revenue.title" }),
        chart_type: "bar",
        x_key: "period",
        y_keys: ["revenue", "net_income"],
        y_label: intl.formatMessage({ id: "overview.chart.millionsLabel" }, { currency }),
        data,
        labels,
      },
      {
        id: "margin",
        title: intl.formatMessage({ id: "overview.chart.margin.title" }),
        chart_type: "line",
        x_key: "period",
        y_keys: ["gross_margin_pct", "operating_margin_pct"],
        y_label: intl.formatMessage({ id: "overview.chart.percentLabel" }),
        data,
        labels,
      },
    ];
  }, [rows, intl, currency]);

  const last = rows.at(-1);
  const yearAgo = rows.at(-5);
  const millions = intl.formatMessage({ id: "overview.stat.millionsUnit" });
  const percent = intl.formatMessage({ id: "overview.stat.percentUnit" });

  return (
    <section>
      <div className="section-head">
        <h2>
          <FormattedMessage id="overview.heading" />
        </h2>
        <select
          value={ticker}
          onChange={(e) => setTicker(e.target.value)}
          aria-label={intl.formatMessage({ id: "overview.companyLabel" })}
        >
          {companies.map((c) => (
            <option key={c.ticker} value={c.ticker}>
              {intl.formatMessage({ id: "overview.companyOption" }, { name: c.name, ticker: c.ticker })}
            </option>
          ))}
        </select>
      </div>
      {error && <p className="error">{error}</p>}
      {company && (
        <p className="muted small">
          <FormattedMessage id="overview.companyMeta" values={{ sector: company.sector, currency: company.currency }} />
        </p>
      )}
      {last && (
        <div className="stats">
          <Stat
            label={intl.formatMessage({ id: "overview.stat.revenue" }, { period: last.period })}
            value={fmtNumber(last.revenue)}
            unit={millions}
            delta={yearAgo ? pct(last.revenue - yearAgo.revenue, yearAgo.revenue) : null}
          />
          <Stat
            label={intl.formatMessage({ id: "overview.stat.grossMargin" })}
            value={pct(last.gross_profit, last.revenue)}
            unit={percent}
          />
          <Stat
            label={intl.formatMessage({ id: "overview.stat.netMargin" })}
            value={pct(last.net_income, last.revenue)}
            unit={percent}
          />
          <Stat
            label={intl.formatMessage({ id: "overview.stat.liabilitiesToAssets" })}
            value={pct(last.total_liabilities, last.total_assets)}
            unit={percent}
          />
        </div>
      )}
      <div className="charts">{rows.length > 0 && charts.map((c) => <ChartCard key={c.id} chart={c} />)}</div>
    </section>
  );
}
