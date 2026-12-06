import { useState } from "react";
import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { Bar, BarChart, CartesianGrid, Cell, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import api from "../api/client.js";
import { Link } from "react-router-dom";

const TIER_COLORS = { Bronze: "#b45309", Silver: "#94a3b8", Gold: "#eab308", Platinum: "#6366f1" };
const fmt = (n) => new Intl.NumberFormat("es").format(n ?? 0);

function TierBadge({ tier }) {
  return (
    <span className="rounded-full px-2 py-0.5 text-xs font-medium text-white" style={{ background: TIER_COLORS[tier] }}>
      {tier}
    </span>
  );
}

export default function CustomersPage() {
  const [search, setSearch] = useState("");
  const [query, setQuery] = useState("");
  const [tier, setTier] = useState("");
  const [page, setPage] = useState(1);

  const stats = useQuery({ queryKey: ["customer-stats"], queryFn: () => api.get("/customers/stats/").then((r) => r.data) });
  const list = useQuery({
    queryKey: ["customers", query, tier, page],
    queryFn: () =>
      api.get("/customers/", { params: { search: query || undefined, loyalty_tier: tier || undefined, page } }).then((r) => r.data),
    placeholderData: keepPreviousData,
  });

  const tierData = stats.data ? Object.entries(stats.data.by_tier).map(([name, n]) => ({ name, n })) : [];
  const totalPages = list.data ? Math.ceil(list.data.count / 25) : 1;

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-bold text-slate-900">Clientes</h1>
        <p className="text-slate-500">Ficha única del cliente: base común de la plataforma</p>
      </div>

      <div className="grid grid-cols-1 gap-4 md:grid-cols-5">
        <div className="rounded-xl border border-slate-200 bg-white p-4">
          <p className="text-sm text-slate-500">Total clientes</p>
          <p className="text-2xl font-bold">{fmt(stats.data?.total)}</p>
        </div>
        {tierData.map((t) => (
          <div key={t.name} className="rounded-xl border border-slate-200 bg-white p-4">
            <p className="text-sm text-slate-500">{t.name}</p>
            <p className="text-2xl font-bold" style={{ color: TIER_COLORS[t.name] }}>{fmt(t.n)}</p>
          </div>
        ))}
      </div>

      <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
        <div className="rounded-xl border border-slate-200 bg-white p-4">
          <p className="mb-2 font-medium">Clientes por nivel</p>
          <ResponsiveContainer width="100%" height={220}>
            <BarChart data={tierData}>
              <CartesianGrid strokeDasharray="3 3" vertical={false} />
              <XAxis dataKey="name" />
              <YAxis />
              <Tooltip formatter={(v) => fmt(v)} />
              <Bar dataKey="n" name="Clientes">
                {tierData.map((t) => <Cell key={t.name} fill={TIER_COLORS[t.name]} />)}
              </Bar>
            </BarChart>
          </ResponsiveContainer>
        </div>
        <div className="rounded-xl border border-slate-200 bg-white p-4">
          <p className="mb-2 font-medium">Registros por año</p>
          <ResponsiveContainer width="100%" height={220}>
            <BarChart data={stats.data?.registrations_by_year || []}>
              <CartesianGrid strokeDasharray="3 3" vertical={false} />
              <XAxis dataKey="year" />
              <YAxis />
              <Tooltip formatter={(v) => fmt(v)} />
              <Bar dataKey="n" name="Registros" fill="#6366f1" />
            </BarChart>
          </ResponsiveContainer>
        </div>
      </div>

      <div className="rounded-xl border border-slate-200 bg-white">
        <form
          className="flex flex-wrap gap-3 border-b border-slate-200 p-4"
          onSubmit={(e) => { e.preventDefault(); setQuery(search); setPage(1); }}
        >
          <input
            className="min-w-64 flex-1 rounded-md border border-slate-300 px-3 py-2"
            placeholder="Buscar por nombre, email, ID o teléfono…"
            value={search}
            onChange={(e) => setSearch(e.target.value)}
          />
          <select className="rounded-md border border-slate-300 px-3 py-2" value={tier} onChange={(e) => { setTier(e.target.value); setPage(1); }}>
            <option value="">Todos los niveles</option>
            {Object.keys(TIER_COLORS).map((t) => <option key={t}>{t}</option>)}
          </select>
          <button className="rounded-md bg-indigo-600 px-4 py-2 text-white hover:bg-indigo-700">Buscar</button>
        </form>

        <div className="overflow-x-auto">
          <table className="w-full text-left text-sm">
            <thead className="bg-slate-50 text-slate-500">
              <tr>
                {["ID", "Nombre", "Email", "Teléfono", "Ciudad", "Nivel", "Registro"].map((h) => (
                  <th key={h} className="px-4 py-2 font-medium">{h}</th>
                ))}
              </tr>
            </thead>
            <tbody>
              {list.data?.results.map((c) => (
                <tr key={c.id} className="border-t border-slate-100 hover:bg-slate-50">
                  <td className="px-4 py-2 text-slate-500">{c.customer_id}</td>
                  <td className="px-4 py-2 font-medium"><Link className="text-indigo-700 underline" to={`/clientes/${c.id}`}>{c.full_name}</Link></td>
                  <td className="px-4 py-2">{c.email}</td>
                  <td className="px-4 py-2">{c.phone}</td>
                  <td className="px-4 py-2">{c.city}</td>
                  <td className="px-4 py-2"><TierBadge tier={c.loyalty_tier} /></td>
                  <td className="px-4 py-2">{c.registration_date}</td>
                </tr>
              ))}
            </tbody>
          </table>
          {list.isLoading && <p className="p-4 text-slate-500">Cargando…</p>}
        </div>

        <div className="flex items-center justify-between border-t border-slate-200 p-4 text-sm">
          <span className="text-slate-500">{fmt(list.data?.count)} resultados</span>
          <div className="flex items-center gap-2">
            <button disabled={page <= 1} onClick={() => setPage((p) => p - 1)} className="rounded border px-3 py-1 disabled:opacity-40">←</button>
            <span>Página {page} de {fmt(totalPages)}</span>
            <button disabled={page >= totalPages} onClick={() => setPage((p) => p + 1)} className="rounded border px-3 py-1 disabled:opacity-40">→</button>
          </div>
        </div>
      </div>
    </div>
  );
}
