import { useState } from "react";
import api from "../api/client.js";
import { Box, Mic, Page, feedback } from "../components/Desk.jsx";

const SUGGESTIONS = [
  "¿Cómo van las ventas este mes?",
  "¿Qué tienda está a la baja?",
  "¿Cómo está el mercado?",
  "¿Cuántos clientes están en riesgo de abandono?",
  "¿Qué productos necesito reponer?",
  "¿Cómo van las campañas?",
  "¿Hay alertas de fraude abiertas?",
  "Pronóstico de demanda de la tienda Centro",
];

export default function AgentChat() {
  const [history, setHistory] = useState([]);
  const [value, setValue] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  const send = async (text) => {
    const question = (text || value).trim();
    if (!question || busy) return;
    setBusy(true); setError(""); setValue("");
    setHistory(h => [...h, { who: "me", text: question }]);
    try {
      const { data } = await api.post("/agent/chat/", { message: question });
      setHistory(h => [...h, { who: "bot", text: data.answer }]);
    } catch (e) {
      setError(feedback(e));
      setHistory(h => [...h, { who: "bot", text: "No pude responder eso, intenta de otra forma." }]);
    } finally {
      setBusy(false);
    }
  };

  return <Page title="Agente universal" eyebrow="Copiloto del gerente">
    <Box title="Pregunta lo que necesites del negocio">
      <p className="text-sm text-slate-500">Ventas, tiendas, mercado, clientes en riesgo, inventario, campañas, alertas y forecast. Puedes escribir o dictar por voz.</p>
      <div className="flex flex-wrap gap-2">{SUGGESTIONS.map(s =>
        <button key={s} type="button" disabled={busy} onClick={() => send(s)}
          className="rounded-full border border-indigo-200 px-3 py-1 text-sm text-indigo-700 hover:bg-indigo-50">{s}</button>)}</div>
      <div className="max-h-96 space-y-2 overflow-y-auto rounded-lg bg-slate-50 p-4">
        {history.length === 0 && <p className="text-sm text-slate-400">Aquí aparecerá la conversación.</p>}
        {history.map((m, i) => <div key={i} className={m.who === "me" ? "text-right" : "text-left"}>
          <span className={`inline-block max-w-[80%] rounded-xl px-4 py-2 text-sm ${m.who === "me" ? "bg-indigo-600 text-white" : "bg-white text-slate-800"}`}>{m.text}</span>
        </div>)}
        {busy && <p className="text-sm text-slate-400">Pensando…</p>}
      </div>
      <form className="flex flex-wrap items-center gap-2" onSubmit={e => { e.preventDefault(); send(); }}>
        <input aria-label="Pregunta al agente" placeholder="Ej: ¿cómo van las ventas de Demo Norte esta semana?" className="grow"
          maxLength={500} value={value} onChange={e => setValue(e.target.value)} />
        <Mic onResult={send} />
        <button disabled={busy || !value.trim()}>Preguntar</button>
      </form>
      {error && <p role="alert">{error}</p>}
    </Box>
  </Page>;
}
