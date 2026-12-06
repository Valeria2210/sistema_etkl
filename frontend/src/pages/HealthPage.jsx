import { useQuery } from "@tanstack/react-query";
import api from "../api/client.js";

function Item({ label, value, ok }) {
  return (
    <div className="flex items-center justify-between rounded-lg border border-slate-200 bg-white px-4 py-3">
      <span className="text-slate-600">{label}</span>
      <span className={`font-medium ${ok === false ? "text-amber-600" : "text-slate-900"}`}>
        {value}
      </span>
    </div>
  );
}

export default function HealthPage() {
  const { data, isLoading, isError } = useQuery({
    queryKey: ["health"],
    queryFn: () => api.get("/health/").then((r) => r.data),
  });

  return (
    <div className="max-w-xl">
      <h1 className="text-2xl font-bold text-slate-900">Estado del sistema</h1>
      <p className="mt-1 text-slate-500">API, base de datos, cola de tareas e inteligencia artificial</p>

      <div className="mt-8 space-y-3">
        {isLoading && <p className="text-slate-500">Conectando con el backend…</p>}
        {isError && (
          <p className="rounded-lg bg-red-50 px-4 py-3 text-red-700">
            No se pudo conectar con la API de Django.
          </p>
        )}
        {data && (
          <>
            <Item label="API" value={data.status === "ok" ? "Conectada ✅" : data.status} />
            <Item label="Django" value={data.django} />
            <Item
              label="Base de datos"
              value={`SQLite (${data.database.journal_mode})`}
              ok={data.database.ok}
            />
            <Item label="Cola de tareas" value={data.task_queue} />
            <Item
              label="IA configurada (no verifica cuota)"
              value={data.ai_model ? `${data.ai_provider} · ${data.ai_model}` : "Modo local"}
            />
          </>
        )}
      </div>
    </div>
  );
}
