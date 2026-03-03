import { useQuery } from '@tanstack/react-query';
import { Link } from 'react-router-dom';
import { getCreditUsage, getCreditsByProvider, getCreditUsageDetailed } from '../lib/api';

export default function CreditsPage() {
  const { data: summary } = useQuery({ queryKey: ['credits'], queryFn: getCreditUsage });
  const { data: byProvider = [] } = useQuery({ queryKey: ['credits-provider'], queryFn: getCreditsByProvider });
  const { data: detailed = [] } = useQuery({ queryKey: ['credits-detailed'], queryFn: getCreditUsageDetailed });

  return (
    <div>
      <Link to="/" className="text-sm text-indigo-400 hover:underline">← Back</Link>
      <h1 className="text-2xl font-bold mt-2 mb-6">API Credit Usage</h1>

      {/* Summary */}
      {summary && (
        <div className="grid grid-cols-4 gap-4 mb-6">
          <StatCard label="Total Cost" value={`$${summary.total_cost.toFixed(4)}`} />
          <StatCard label="Input Tokens" value={summary.total_tokens_input.toLocaleString()} />
          <StatCard label="Output Tokens" value={summary.total_tokens_output.toLocaleString()} />
          <StatCard label="API Calls" value={summary.entry_count} />
        </div>
      )}

      {/* By Provider */}
      {byProvider.length > 0 && (
        <div className="bg-gray-900 rounded-lg p-4 mb-6">
          <h2 className="font-semibold mb-3">By Provider</h2>
          <table className="w-full text-sm">
            <thead>
              <tr className="text-gray-400 text-left">
                <th className="pb-2">Provider</th>
                <th className="pb-2">Cost</th>
                <th className="pb-2">Input Tokens</th>
                <th className="pb-2">Output Tokens</th>
                <th className="pb-2">Calls</th>
              </tr>
            </thead>
            <tbody>
              {byProvider.map(p => (
                <tr key={p.provider} className="border-t border-gray-800">
                  <td className="py-2">{p.provider}</td>
                  <td className="py-2">${p.total_cost.toFixed(4)}</td>
                  <td className="py-2">{p.total_tokens_input.toLocaleString()}</td>
                  <td className="py-2">{p.total_tokens_output.toLocaleString()}</td>
                  <td className="py-2">{p.count}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      {/* Detailed Log */}
      {detailed.length > 0 && (
        <div className="bg-gray-900 rounded-lg p-4">
          <h2 className="font-semibold mb-3">Recent Usage</h2>
          <div className="max-h-96 overflow-y-auto">
            <table className="w-full text-sm">
              <thead>
                <tr className="text-gray-400 text-left">
                  <th className="pb-2">Time</th>
                  <th className="pb-2">Service</th>
                  <th className="pb-2">Model</th>
                  <th className="pb-2">Cost</th>
                </tr>
              </thead>
              <tbody>
                {detailed.map(d => (
                  <tr key={d.id} className="border-t border-gray-800">
                    <td className="py-2">{new Date(d.created_at).toLocaleString()}</td>
                    <td className="py-2">{d.service}</td>
                    <td className="py-2">{d.model || '-'}</td>
                    <td className="py-2">${d.estimated_cost.toFixed(4)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}
    </div>
  );
}

function StatCard({ label, value }) {
  return (
    <div className="bg-gray-900 rounded-lg p-4">
      <p className="text-xs text-gray-400 mb-1">{label}</p>
      <p className="text-lg font-bold">{value}</p>
    </div>
  );
}