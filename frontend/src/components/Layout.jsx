import { NavLink, Outlet } from "react-router-dom";
import { useAuth } from "../context/AuthContext.jsx";
import { useData } from "./Desk.jsx";

import { visible } from "../modules.js";

export default function Layout() {
  const { user, logout } = useAuth();
  const staff = ["Admin", "Gerente", "Cajero", "Marketing"].includes(user?.role);
  const notif = useData("/notifications/", {}, staff, 30000);
  const pending = notif.data ? notif.data.alerts + notif.data.actions + notif.data.orders + notif.data.tickets : 0;
  return (
    <div className="flex min-h-screen flex-col md:flex-row">
      <aside className="shrink-0 bg-slate-900 text-slate-200 md:w-60">
        <div className="px-5 py-6">
          <p className="text-lg font-bold text-white">Elite 360 Solutions</p>
          <p className="text-xs text-slate-400">Plataforma unificada</p>
        </div>
        <nav className="flex flex-wrap gap-1 px-3 pb-3 md:block md:space-y-1">
          {visible(user.role).map(([to, label]) => (
            <NavLink
              key={to}
              to={to}
              className={({ isActive }) =>
                `block rounded-md px-3 py-2 text-sm ${isActive ? "bg-indigo-600 text-white" : "hover:bg-slate-800"}`
              }
            >
              {label}
            </NavLink>
          ))}
        </nav>
      </aside>
      <div className="min-w-0 flex-1">
        <header className="flex items-center justify-end gap-4 border-b border-slate-200 bg-white px-8 py-3">
          {pending > 0 && <span className="rounded-full bg-indigo-100 px-3 py-1 text-xs font-semibold text-indigo-800"
            title="Alertas + propuestas del agente + pedidos + tickets">{pending} pendientes de revisión</span>}
          <span className="text-sm text-slate-600">👤 {user?.username}</span>
          <button onClick={logout} className="rounded-md border border-slate-300 px-3 py-1 text-sm hover:bg-slate-100">
            Salir
          </button>
        </header>
        <main className="p-4 md:p-8">
          <Outlet />
        </main>
      </div>
    </div>
  );
}
