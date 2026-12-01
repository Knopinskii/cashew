import { useEffect } from "react";
import { BrowserRouter, Routes, Route, Navigate } from "react-router-dom";
import { useAuthStore } from "./store/useAuthStore";
import { restoreSession } from "./services/api/session";
import Landing from "./pages/Landing";
import Login from "./pages/Login";
import Dashboard from "./pages/Dashboard";
import Register from "./pages/Register";
import Settings from "./pages/Settings";
import Stats from "./pages/Stats";
import Report from "./pages/Report";
import NotFound from "./pages/NotFound";
import Bank from "./pages/Bank";
import BankCallback from "./pages/BankCallback";
import Inbox from "./pages/Inbox";
import Privacy from "./pages/Privacy";
import Terms from "./pages/Terms";

// A returning visitor's session is restored from the cookie before anything
// that needs a login is shown; until then there is nothing to decide yet.
function SessionLoading() {
  return (
    <div className="min-h-screen bg-stone-50 flex items-center justify-center">
      <p className="text-sm text-stone-400">Loading…</p>
    </div>
  );
}

function ProtectedRoute({ element }: { element: React.ReactElement }) {
  const status = useAuthStore((s) => s.status);
  if (status === "loading") return <SessionLoading />;
  return status === "in" ? element : <Navigate to="/login" replace />;
}

// The inverse of ProtectedRoute: a logged-in visitor hitting "/" should land
// on their data, not read a pitch for an app they already use every day.
function PublicRoute({ element }: { element: React.ReactElement }) {
  const status = useAuthStore((s) => s.status);
  if (status === "loading") return <SessionLoading />;
  return status === "in" ? <Navigate to="/dashboard" replace /> : element;
}

function AppRoutes() {
  useEffect(() => {
    restoreSession();
  }, []);

  return (
    <Routes>
      <Route path="/" element={<PublicRoute element={<Landing />} />} />
      <Route path="/login" element={<Login />} />
      <Route
        path="/dashboard"
        element={<ProtectedRoute element={<Dashboard />} />}
      />
      <Route path="/register" element={<Register />} />
      <Route
        path="/settings"
        element={<ProtectedRoute element={<Settings />} />}
      />
      <Route path="/plan" element={<ProtectedRoute element={<Stats />} />} />
      <Route path="/report" element={<ProtectedRoute element={<Report />} />} />
      <Route path="/bank" element={<ProtectedRoute element={<Bank />} />} />
      <Route
        path="/bank/callback"
        element={<ProtectedRoute element={<BankCallback />} />}
      />
      <Route path="/inbox" element={<ProtectedRoute element={<Inbox />} />} />
      <Route path="/privacy" element={<Privacy />} />
      <Route path="/terms" element={<Terms />} />
      <Route path="*" element={<NotFound />} />
    </Routes>
  );
}

export default function App() {
  return (
    <BrowserRouter>
      <AppRoutes />
    </BrowserRouter>
  );
}
