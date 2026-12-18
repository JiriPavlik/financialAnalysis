import { useState } from "react";
import { FormattedMessage } from "react-intl";
import {
  ResponsiveContainer,
  LineChart,
  Line,
  BarChart,
  Bar,
  AreaChart,
  Area,
  XAxis,
  YAxis,
  CartesianGrid,
  Tooltip,
  Legend,
} from "recharts";
import { fmtNumber, prettyKey } from "./format.js";

// Categorical slots in fixed order (validated palette). Color follows the series' position
// in y_keys, never its rank, and series past the 3rd are folded into the table view.
const SERIES = ["var(--series-1)", "var(--series-2)", "var(--series-3)"];

function Series({ type, keys, label }) {
  return keys.map((key, i) => {
    const color = SERIES[i];
    const common = { key, dataKey: key, name: label(key), isAnimationActive: false };
    if (type === "bar") return <Bar {...common} fill={color} radius={[4, 4, 0, 0]} maxBarSize={28} />;
    if (type === "area") return <Area {...common} stroke={color} fill={color} fillOpacity={0.15} strokeWidth={2} />;
    return (
      <Line
        {...common}
        stroke={color}
        strokeWidth={2}
        dot={{ r: 4, strokeWidth: 2, fill: "var(--surface-1)" }}
        activeDot={{ r: 5, stroke: "var(--surface-1)", strokeWidth: 2 }}
      />
    );
  });
}

export default function ChartCard({ chart }) {
  const [showTable, setShowTable] = useState(false);
  const { title, chart_type, x_key, y_keys, y_label, data, labels } = chart;
  // Charts built by the app pass translated column labels; charts from the agent fall back to the key.
  const label = (key) => labels?.[key] ?? prettyKey(key);
  const plotted = y_keys.slice(0, SERIES.length);
  const Chart = chart_type === "bar" ? BarChart : chart_type === "area" ? AreaChart : LineChart;

  return (
    <figure className="card chart-card">
      <figcaption>
        <span className="chart-title">{title}</span>
        <button className="link" onClick={() => setShowTable((s) => !s)}>
          <FormattedMessage id={showTable ? "chart.showChart" : "chart.showTable"} />
        </button>
      </figcaption>
      {showTable ? (
        <div className="table-wrap">
          <table>
            <thead>
              <tr>
                {Object.keys(data[0] || {}).map((k) => (
                  <th key={k}>{label(k)}</th>
                ))}
              </tr>
            </thead>
            <tbody>
              {data.map((row, i) => (
                <tr key={i}>
                  {Object.values(row).map((v, j) => (
                    <td key={j}>{fmtNumber(v)}</td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : (
        <ResponsiveContainer width="100%" height={280}>
          <Chart data={data} margin={{ top: 8, right: 16, bottom: 4, left: 8 }} barGap={2} barCategoryGap="20%">
            <CartesianGrid vertical={false} stroke="var(--grid)" />
            <XAxis
              dataKey={x_key}
              tick={{ fill: "var(--text-secondary)", fontSize: 12 }}
              axisLine={{ stroke: "var(--axis)" }}
              tickLine={false}
              minTickGap={12}
            />
            <YAxis
              tick={{ fill: "var(--text-secondary)", fontSize: 12 }}
              axisLine={false}
              tickLine={false}
              tickFormatter={fmtNumber}
              width={64}
              label={
                y_label
                  ? { value: y_label, angle: -90, position: "insideLeft", fill: "var(--text-secondary)", fontSize: 12 }
                  : undefined
              }
            />
            <Tooltip
              formatter={(v, name) => [fmtNumber(v), name]}
              contentStyle={{
                background: "var(--surface-1)",
                border: "1px solid var(--border)",
                borderRadius: 8,
                color: "var(--text-primary)",
              }}
              cursor={chart_type === "bar" ? { fill: "var(--hover)" } : { stroke: "var(--axis)" }}
            />
            {plotted.length > 1 && (
              <Legend
                wrapperStyle={{ fontSize: 12 }}
                formatter={(v) => <span style={{ color: "var(--text-primary)" }}>{v}</span>}
              />
            )}
            {Series({ type: chart_type, keys: plotted, label })}
          </Chart>
        </ResponsiveContainer>
      )}
      {y_keys.length > plotted.length && (
        <p className="muted small">
          <FormattedMessage id="chart.seriesTruncated" values={{ count: plotted.length }} />
        </p>
      )}
    </figure>
  );
}
