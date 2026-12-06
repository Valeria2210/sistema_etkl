import { Navigate, Route, Routes } from "react-router-dom";
import { AuthProvider, useAuth } from "./context/AuthContext.jsx";
import Layout from "./components/Layout.jsx";
import LoginPage from "./pages/LoginPage.jsx";
import CustomersPage from "./pages/CustomersPage.jsx";
import HealthPage from "./pages/HealthPage.jsx";
import TradingPage from "./pages/TradingPage.jsx";
import { Alerts, Analytics, Campaigns, CustomerDetail, Loyalty } from "./pages/Insights.jsx";
import AgentChat from "./pages/AgentChat.jsx";
import { modules, visible } from "./modules.js";

function Home() {
  const { user } = useAuth();
  return <Navigate to={visible(user.role)[0][0]} replace />;
}

function Allowed({ path, children }) {
  const { user } = useAuth();
  return visible(user.role).some(([p]) => p === path) ? children : <Home />;
}

const screens = [<CustomersPage />, <TradingPage key="pos" />, <TradingPage key="stock" inventory />, <Analytics />, <Campaigns />, <Alerts />, <Loyalty />, <HealthPage />, <AgentChat />];

function Protected({ children }) {
  const { user, loading } = useAuth();
  if (loading) return <p className="p-8 text-slate-500">Cargando…</p>;
  return user ? children : <Navigate to="/login" replace />;
}

export default function App() {
  return (
    <AuthProvider>
      <Routes>
        <Route path="/login" element={<LoginPage />} />
        <Route
          element={
            <Protected>
              <Layout />
            </Protected>
          }
        >
          <Route path="/" element={<Home />} />
          {modules.map(([path], i) => <Route key={path} path={path} element={<Allowed path={path}>{screens[i]}</Allowed>} />)}
          <Route path="/clientes/:id" element={<Allowed path="/clientes"><CustomerDetail /></Allowed>} />
        </Route>
        <Route path="*" element={<Navigate to="/" replace />} />
      </Routes>
    </AuthProvider>
  );
}
