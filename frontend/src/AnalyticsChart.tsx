import {
  CartesianGrid,
  Line,
  LineChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts'

interface TrendDay {
  date: string
  dispatches_created: number
  deliveries_created: number
  stops_completed: number
}

interface Props {
  days: TrendDay[]
}

export default function AnalyticsChart({
  days,
}: Props) {
  return (
    <>
      {days.length ? (
        <div className="cc-chart">
          <ResponsiveContainer width="100%" height="100%">
            <LineChart data={days}>
              <CartesianGrid stroke="#263449" strokeDasharray="3 3" />
              <XAxis
                dataKey="date"
                tick={{ fill: '#8292a8', fontSize: 10 }}
                tickFormatter={(value: string) => value.slice(5)}
              />
              <YAxis
                allowDecimals={false}
                tick={{ fill: '#8292a8', fontSize: 10 }}
              />
              <Tooltip
                contentStyle={{
                  background: '#111b29',
                  border: '1px solid #34445a',
                  borderRadius: 6,
                  color: '#e6eef8',
                }}
              />
              <Line
                type="monotone"
                dataKey="dispatches_created"
                name="Dispatches created"
                stroke="#58baff"
                strokeWidth={2}
                dot={false}
              />
              <Line
                type="monotone"
                dataKey="deliveries_created"
                name="Deliveries created"
                stroke="#31c99b"
                strokeWidth={2}
                dot={false}
              />
              <Line
                type="monotone"
                dataKey="stops_completed"
                name="Stops completed"
                stroke="#f1a45c"
                strokeWidth={2}
                dot={false}
              />
            </LineChart>
          </ResponsiveContainer>
        </div>
      ) : (
        <div className="cc-empty">No trend data returned.</div>
      )}
    </>
  )
}
