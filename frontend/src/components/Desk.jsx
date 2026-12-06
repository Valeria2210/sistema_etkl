import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import api from "../api/client.js";

export function useData(path, params = {}, enabled = true, interval = false) {
  return useQuery({ queryKey: [path, params], enabled, refetchInterval: interval,
    queryFn: () => api.get(path, { params }).then(r => r.data) });
}

export function Mic({ onResult }) {
  const [on, setOn] = useState(false);
  const [error, setError] = useState("");
  const SR = typeof window !== "undefined" && (window.SpeechRecognition || window.webkitSpeechRecognition);
  if (!SR) return <span className="text-xs text-slate-400">Voz no disponible en este navegador (usa Chrome o Edge)</span>;
  const start = () => {
    setError("");
    const r = new SR();
    r.lang = "es-ES";
    r.interimResults = false;
    r.maxAlternatives = 1;
    r.onresult = e => onResult(e.results[0][0].transcript);
    r.onend = () => setOn(false);
    r.onerror = e => {
      setOn(false);
      setError(e.error === "not-allowed" ? "Permiso de micrófono denegado"
        : e.error === "network" ? "El servicio de voz requiere conexión (Chrome/Edge)"
        : e.error === "no-speech" ? "No te escuché, intenta de nuevo" : `Error de voz: ${e.error}`);
    };
    try {
      r.start();
      setOn(true);
    } catch {
      setError("No se pudo iniciar el micrófono");
    }
  };
  return <span className="inline-flex items-center gap-2"><button type="button" onClick={start}
    aria-label="Dictar por voz" title="Dictar por voz"
    className={on ? "font-semibold text-indigo-600" : ""}>{on ? "Escuchando…" : "Dictar por voz"}</button>
    {error && <span role="alert" className="text-xs text-red-600">{error}</span>}</span>;
}

export function feedback(error) {
  const body = error?.response?.data;
  return (typeof body === "string" ? null : Object.values(body || {}).flat().join(" ")) || "No se pudo completar la operación.";
}

export function Page({ title, eyebrow, children }) {
  return <section className="desk space-y-5"><header><p className="text-xs font-bold uppercase tracking-widest text-indigo-700">{eyebrow}</p>
    <h1 className="text-3xl font-bold text-slate-900">{title}</h1></header>{children}</section>;
}

export function Box({ title, children }) {
  return <section className="space-y-3 rounded-xl border border-slate-200 bg-white p-5">{title && <h2 className="font-semibold">{title}</h2>}{children}</section>;
}

export function Status({ query }) {
  if (query.isLoading) return <p role="status">Cargando…</p>;
  if (query.isError) return <p role="alert">{feedback(query.error)}</p>;
  return null;
}

export function Table({ headings, rows }) {
  return <div className="overflow-x-auto"><table className="w-full text-left text-sm"><thead><tr>{headings.map(h => <th key={h}>{h}</th>)}</tr></thead>
    <tbody>{rows.map((r, i) => <tr key={i}>{r.map((v, j) => <td key={j}>{v}</td>)}</tr>)}</tbody></table>
    {!rows.length && <p className="py-3 text-slate-500">Sin registros.</p>}</div>;
}
