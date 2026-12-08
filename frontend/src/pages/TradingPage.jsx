import { useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import api from "../api/client.js";
import { Box, feedback, Mic, Page, Status, Table, useData } from "../components/Desk.jsx";
import { useAuth } from "../context/AuthContext.jsx";

export default function TradingPage({ inventory = false }) {
  const { user } = useAuth();
  const cache = useQueryClient();
  const stores = useData("/stores/");
  const [selection, setStore] = useState("");
  const store = selection || stores.data?.[0]?.id;
  const [search, setSearch] = useState("");
  const [custSearch, setCustSearch] = useState("");
  const [customer, setCustomer] = useState("");
  const [cart, setCart] = useState({});
  const [redeemed, redeem] = useState(0);
  const [notice, setNotice] = useState("");
  const catalog = useData(`/stores/${store}/catalog/`, {}, !!store);
  const clients = useData("/customers/", {search: custSearch}, !inventory);
  const histMode = catalog.data?.mode === "historical";
  const rec = useData(`/ai/recommend/${customer}/`, {tienda: store}, !!customer && !!store && !inventory && !histMode);
  const coach = useData(`/ai/offer/${customer}/`, {tienda: store}, !!customer && !!store && !inventory);
  const rows = catalog.data?.rows || [];
  const basket = rows.filter(r => cart[r.product] > 0);
  const mutate = useMutation({ mutationFn: async (row) => row
    ? api.post("/inventory/restock/", {stock: row.id, quantity: row.order})
    : api.post("/sales/", {store, customer, redeemed, items: basket.map(r => ({product:r.product, quantity:cart[r.product]}))}),
    onSuccess: ({data}, row) => {
      if (!row) { setCart({}); redeem(0); }
      setNotice(row ? "Reposición registrada." : `Venta #${data.id} · Total ${data.total} · ${data.earned} puntos · ${data.tier}`);
      cache.invalidateQueries();
    }, onError: e => setNotice(feedback(e)) });
  const add = r => setCart(c => ({...c, [r.product]: Math.min(r.quantity, (c[r.product] || 0)+1)}));
  return <Page title={inventory ? "Inventario" : "Caja"} eyebrow="Operaciones">
    <Box><label>Tienda <select value={store || ""} onChange={e => {setStore(e.target.value); setCart({}); setNotice("");}}>
      {stores.data?.map(s => <option key={s.id} value={s.id}>{s.name}{s.has_inventory ? "" : " · histórico"}</option>)}</select></label><Status query={stores} />
      {stores.data?.length === 0 && <p>No hay tiendas. Carga el catálogo de demo o registra una tienda en administración.</p>}</Box>
    {histMode && <Box title="Sucursal sin existencias cargadas"><p>Esta tienda tiene ventas históricas importadas, pero el archivo no incluye saldos de inventario. Los productos mostrados son los más vendidos ahí; no se pueden vender hasta cargar existencias.</p></Box>}
    {!inventory && <Box title="Cliente"><div className="flex flex-wrap gap-2"><input aria-label="Buscar cliente" placeholder="Nombre, email o ID" value={custSearch} onChange={e => {setCustSearch(e.target.value); setCustomer("");}} /><Mic onResult={setCustSearch}/>
      <select aria-label="Cliente" value={customer} onChange={e => setCustomer(e.target.value)}><option value="">Selecciona el cliente</option>
      {clients.data?.results.map(c => <option key={c.id} value={c.id}>{c.full_name} · {c.customer_id}</option>)}</select></div><Status query={clients} />
      {coach.data && <p className="rounded-md bg-indigo-50 p-3 text-sm text-indigo-900"><strong>Coach:</strong> {coach.data.script}</p>}
      {!!rec.data?.products.length && <p className="text-sm text-slate-600">Recomendados: {rec.data.products.map(p => `${p.name} (${p.why})`).join(", ")}</p>}</Box>}
    {notice && <p role="status" className="rounded bg-indigo-50 p-3">{notice}</p>}
    {!inventory && <Box title="Carrito"><Table headings={["Producto","Precio","Cantidad",""]} rows={basket.map(r => [r.name,r.price,
      <input type="number" aria-label={`Cantidad ${r.name}`} min="0" max={r.quantity} value={cart[r.product]} onChange={e => setCart({...cart,[r.product]:Math.min(r.quantity, Math.max(0,Math.floor(Number(e.target.value))))})}/>,
      <button onClick={() => setCart({...cart,[r.product]:0})}>Quitar</button>])}/>
      <div className="flex flex-wrap items-center gap-3"><label>Canjear puntos <input className="w-24" type="number" min="0" value={redeemed} onChange={e => redeem(Math.max(0,Math.floor(Number(e.target.value))))}/></label>
      <button disabled={!customer || !basket.length || mutate.isPending || histMode} onClick={() => mutate.mutate(null)}>Cobrar {(basket.reduce((s,r) => s+r.price*cart[r.product],0)-redeemed/100).toFixed(2)}</button>
      <button disabled={!customer || !basket.length || mutate.isPending} onClick={() => api.post("/sales/cart/", {store, customer, items: basket.map(r => ({product:r.product, quantity:cart[r.product]}))}).then(() => {setCart({}); setNotice("Carrito aparcado para seguimiento.");}).catch(e => setNotice(feedback(e)))}>Aparcar</button>
      <button disabled={!customer} onClick={() => api.get("/sales/cart/", {params:{store, customer}}).then(({data}) => {setCart(Object.fromEntries(data.items.map(i => [i.product, i.quantity]))); setNotice(data.items.length ? "Carrito recuperado." : "Sin carrito aparcado.");}).catch(e => setNotice(feedback(e)))}>Recuperar</button></div></Box>}
    <Box title={inventory ? "Stock y demanda semanal" : "Catálogo"}><input placeholder="Buscar producto o SKU" aria-label="Buscar producto" value={search} onChange={e => setSearch(e.target.value)}/>
      <Status query={catalog}/><Table headings={histMode ? ["Producto","SKU","Precio","Unidades vendidas (hist.)",""] : inventory ? ["Producto","SKU","Stock","Mín.","Pronóstico","Reponer",""] : ["Producto","SKU","Precio","Disponible",""]}
      rows={rows.filter(r => `${r.name} ${r.sku}`.toLowerCase().includes(search.toLowerCase())).map(r => histMode ?
        [r.name,r.sku,r.price,r.historical_units,""] : inventory ?
        [r.name,r.sku,r.quantity,r.minimum,r.forecast,r.order, r.order>0 && ["Gerente","Admin"].includes(user.role) && <button disabled={mutate.isPending} onClick={() => mutate.mutate(r)}>Recibir {r.order}</button>] :
        [r.name,r.sku,r.price,r.quantity,!histMode && <button disabled={(cart[r.product]||0)>=r.quantity} onClick={() => add(r)}>Añadir</button>])}/></Box>
  </Page>;
}
