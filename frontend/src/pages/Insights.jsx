import { useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Link, useParams } from "react-router-dom";
import { BarChart, Bar, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import api from "../api/client.js";
import { Box, Mic, Page, Status, Table, feedback, useData } from "../components/Desk.jsx";
import { useAuth } from "../context/AuthContext.jsx";

const money = n => Number(n || 0).toLocaleString("es", {maximumFractionDigits:2, minimumFractionDigits:2});
const date = d => new Date(d).toLocaleString("es");

function usePost(path) {
  const cache = useQueryClient();
  return useMutation({mutationFn: data => api.post(path, data).then(r => r.data),
    onSuccess: () => cache.invalidateQueries({queryKey:[path]})});
}

function MessageForm({ label, submit, mutation }) {
  const [value, setValue] = useState("");
  return <form className="flex flex-wrap gap-2" onSubmit={e => {e.preventDefault(); submit(value); setValue("");}}>
    <input aria-label={label} placeholder={label} className="grow" maxLength={500} required value={value} onChange={e => setValue(e.target.value)}/>
    <Mic onResult={t => {setValue(t); submit(t); setValue("");}}/>
    <button disabled={mutation?.isPending || !value.trim()}>Enviar</button>{mutation?.isError && <p role="alert">{feedback(mutation.error)}</p>}</form>;
}

function Card({ p }) {
  return <><Box title={p.name}><div className="rounded-xl bg-slate-900 p-5 text-white"><p className="text-xs uppercase tracking-widest">Elite · {p.tier}</p>
    <p className="my-2 text-3xl">{p.points} puntos</p><p>Gasto anual: {money(p.annual)}</p>
    {p.next && <><progress aria-label="Progreso de nivel" max={p.next[0]} value={p.annual} className="mt-3 w-full"/>
      <p>{money(p.next[0]-p.annual)} para {p.next[1]}</p></>}</div><p>Reto mensual: {p.challenge}</p></Box>
    <Box title="Últimas compras"><Table headings={["Nº", "Fecha", "Tienda", "Total", "+ Puntos", "Canje"]} rows={p.sales.map(s =>
      [s.external_id || s.id,date(s.date),s.store__name,`${money(s.total)}${s.catalog_priced ? " (estimado)" : ""}`,
        s.catalog_priced ? "Sin dato" : s.earned,s.catalog_priced ? "Sin dato" : s.redeemed])}/>
      {p.sales.some(s => s.catalog_priced) && <p>Los importes históricos se estiman con el catálogo; no suman puntos ni gasto para subir de nivel.</p>}</Box></>;
}

export function CustomerDetail() {
  const { id } = useParams();
  const path = `/customers/${id}/360/`;
  const q = useData(path), post = usePost(path), p = q.data;
  return <Page title="Ficha 360°" eyebrow="CRM"><Link className="text-indigo-700" to="/clientes">← Clientes</Link><Status query={q}/>
    {p && <><Card p={p}/><Box title="Perfil comercial"><p>{p.segment} · Riesgo de abandono: {p.risk == null ? "Sin clasificar" : `${Math.round(100*p.risk)} %`}</p>
      <p>Preferencias: {p.preferences || "Sin registrar"}</p><p>Alertas: {p.alerts.join(", ") || "Ninguna"}</p></Box><Box title="Interacciones y tickets"><MessageForm label="Registrar interacción" mutation={post} submit={message => post.mutate({message})}/>
      <Table headings={["Fecha","Tipo","Mensaje"]} rows={p.interactions.map(i => [date(i.date),i.ticket?"Ticket":"Nota",i.message])}/></Box></>}</Page>;
}

export function Loyalty() {
  const q = useData("/loyalty/me/"), bot = usePost("/ai/assistant/");
  return <Page title="Mi tarjeta" eyebrow="Club Elite">{q.error?.response?.status === 404 ? <Box>Tu usuario aún no está vinculado a una ficha. Solicita la vinculación en tienda.</Box> : <Status query={q}/>}
    {q.data && <><Card p={q.data}/><Box title="Oferta recomendada">{q.data.offer || "Aún no hay una oferta disponible."}</Box>
    <Box title="Asistente del club"><p>Consulta tus puntos, tu nivel o tu última compra. También puedes solicitar una persona.</p>
    <MessageForm label="Tu pregunta" mutation={bot} submit={message => bot.mutate({message})}/>{bot.data && <p role="status">{bot.data.answer}</p>}</Box></>}</Page>;
}

export function Analytics() {
  const { user } = useAuth();
  const manager = ["Gerente","Admin"].includes(user?.role);
  const [params, setParams] = useState({});
  const [question, setQuestion] = useState("");
  const stores = useData("/stores/"), q = useData("/analytics/", params), aging = useData("/analytics/aging/");
  const metrics = useData("/analytics/metrics/", {}, manager);
  const actions = useData("/agent/", {}, manager, 30000);
  const decide = usePost("/agent/"), sim = usePost("/analytics/simulate/");
  const p = q.data;
  return <Page title="Panel de gerencia" eyebrow="Inteligencia comercial"><Box><form className="flex flex-wrap items-end gap-3" onSubmit={e => {
    e.preventDefault(); setParams(Object.fromEntries([...new FormData(e.currentTarget)].filter(([,v]) => v)));}}>
    <label>Desde <input name="start" type="date"/></label><label>Hasta <input name="end" type="date"/></label>
    <select aria-label="Tienda" name="store"><option value="">Todas las tiendas</option>{stores.data?.map(s => <option key={s.id} value={s.id}>{s.name}</option>)}</select>
    <input aria-label="Pregunta" placeholder="¿Qué tienda está a la baja?" name="question" maxLength={250} value={question} onChange={e => setQuestion(e.target.value)}/><Mic onResult={t => {setQuestion(t); setParams(p => ({...p, question: t}));}}/><button>Consultar</button></form>
    {p?.answer && <p role="status">{p.answer}</p>}</Box><Status query={q}/>
    {p && <>{p.amount_note && <Box title="Importes históricos estimados"><p>{p.amount_note}</p></Box>}
    <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">{[[p.estimated_sales ? "Ventas (con estimaciones)" : "Ventas netas",money(p.total)],["Tickets",p.sales],["Ticket medio",money(p.ticket)],["Retención",p.retention == null?"Sin cohorte":`${p.retention} %`]].map(([k,v])=><Box key={k} title={k}><strong className="text-2xl">{v}</strong></Box>)}</div>
    <Box title="Ventas por tienda"><ResponsiveContainer width="100%" height={200}><BarChart data={p.stores}><XAxis dataKey="name"/><YAxis/><Tooltip/><Bar dataKey="total" name="Venta neta" fill="#6366f1"/></BarChart></ResponsiveContainer>
    <Table headings={["Tienda","Actual","Anterior","Tendencia"]} rows={p.stores.map(s=>[s.name,money(s.total),money(s.previous),s.declining?"A la baja":"Sin caída"])}/></Box>
    <Box title="Ventas brutas por categoría"><Table headings={["Categoría","Importe"]} rows={p.categories.map(c=>[c.product__category,money(c.total)])}/></Box></>}
    {metrics.data && <Box title="Calidad de los modelos"><div className="grid gap-3 sm:grid-cols-3">
      {[["Precisión churn",metrics.data.churn_accuracy == null ? "—" : `${metrics.data.churn_accuracy} %`],
        ["Error de forecast (MAPE)",metrics.data.forecast_mape == null ? "—" : `${metrics.data.forecast_mape} %`],
        ["Alertas revisadas / confirmadas",`${metrics.data.alerts_reviewed} / ${metrics.data.alerts_confirmed}`]].map(([k,v])=><div key={k}><p className="text-xs uppercase text-slate-500">{k}</p><strong className="text-xl">{v}</strong></div>)}</div></Box>}
    {manager && <Box title="Simulador de precios (gemelo digital)"><form className="flex flex-wrap items-end gap-3" onSubmit={e => {
      e.preventDefault(); const f = new FormData(e.currentTarget); sim.mutate({store:Number(f.get("store")), price_delta:Number(f.get("delta"))});}}>
      <select aria-label="Tienda" name="store" required>{stores.data?.map(s => <option key={s.id} value={s.id}>{s.name}</option>)}</select>
      <label>Cambio de precio % <input name="delta" type="number" min="-80" max="80" defaultValue="5" className="w-24"/></label>
      <button disabled={sim.isPending}>Simular</button>{sim.isError && <p role="alert">{feedback(sim.error)}</p>}</form>
      {sim.data && <><p>Ingresos semanales: {money(sim.data.revenue_now)} → <strong>{money(sim.data.revenue_new)}</strong> ({sim.data.delta >= 0 ? "+" : ""}{money(sim.data.delta)})</p>
      <Table headings={["Producto","Demanda ahora","Demanda nueva"]} rows={sim.data.top.map(d=>[d.name,d.demand_now,d.demand_new])}/></>}</Box>}
    {manager && <Box title="Propuestas del agente autónomo"><Status query={actions}/>
      <Table headings={["Tipo","Propuesta","Estado","Decidir"]} rows={(actions.data||[]).map(a=>[a.kind,a.title,a.status,
        a.status === "pending" && <span className="space-x-2"><button disabled={decide.isPending} onClick={()=>decide.mutate({action:a.id,decision:"apply"})}>Aplicar</button>
        <button disabled={decide.isPending} onClick={()=>decide.mutate({action:a.id,decision:"reject"})}>Rechazar</button></span>])}/>
      {decide.isError && <p role="alert">{feedback(decide.error)}</p>}</Box>}
    <Box title="Productos que envejecen · últimos 30 días, toda la red"><Status query={aging}/><Table headings={["Producto","Categoría","Unidades antes","Ahora","Sentimiento","Acción"]} rows={(aging.data||[]).map(r=>[r.name,r.category,r.previous,r.recent,r.sentiment,r.action])}/></Box></Page>;
}

export function Campaigns() {
  const q = useData("/marketing/"), post = usePost("/marketing/");
  return <Page title="Campañas por segmento" eyebrow="Marketing"><Box title="Simular campaña A/B">
    <form className="flex flex-wrap gap-3" onSubmit={e => {e.preventDefault(); post.mutate(Object.fromEntries(new FormData(e.currentTarget)));}}>
      <input name="name" placeholder="Nombre de campaña" aria-label="Nombre de campaña" required maxLength={100}/>
      <select name="audience" aria-label="Segmento">{q.data?.audiences.map(a=><option key={a}>{a}</option>)}</select>
      <select name="channel" aria-label="Canal">{(q.data?.channels||["email"]).map(c=><option key={c}>{c}</option>)}</select>
      <input name="unit_cost" type="number" step="0.01" min="0" defaultValue="0.05" aria-label="Coste por envío" className="w-28"/>
      <button disabled={!q.data || post.isPending}>Lanzar simulación</button></form>
    <p className="text-sm text-slate-500">El envío es simulado (email, SMS y WhatsApp quedan registrados). La siguiente compra en siete días se atribuye.</p>
    {post.isError && <p role="alert">{feedback(post.error)}</p>}</Box><Box title="Resultados"><Status query={q}/>
    <Table headings={["Campaña","Segmento","Canal","Enviados / Entregados","Conv. A / B","Ingresos","ROI %"]} rows={(q.data?.campaigns||[]).map(c=>[c.name,c.audience,c.channel,`${c.sent} / ${c.delivered}`,`${c.a_converted} / ${c.converted-c.a_converted}`,money(c.revenue),c.roi == null ? "—" : c.roi])}/></Box></Page>;
}

export function Alerts() {
  const q = useData("/security/alerts/"), post = usePost("/security/alerts/");
  return <Page title="Alertas abiertas" eyebrow="Seguridad"><Box title="Operaciones que requieren revisión"><Status query={q}/>
    <Table headings={["Venta","Cliente","Fecha","Regla","Score","Estado","Acción"]} rows={(q.data||[]).map(a=>[a.sale_id || "—",
      a.customer_id ? `${a.customer__first_name||""} ${a.customer__last_name||""}`.trim() : "—",a.sale__date ? date(a.sale__date) : "—",
      a.reason,a.score,a.status,
      <button disabled={post.isPending} onClick={()=>post.mutate({alert:a.id})}>Descartar</button>])}/>{post.isError && <p>{feedback(post.error)}</p>}</Box></Page>;
}
