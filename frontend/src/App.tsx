import { lazy, Suspense } from "react";
import { BrowserRouter as Router, Routes, Route, Link, NavLink, Navigate, useLocation } from "react-router-dom";
const ProblemList = lazy(() => import("./pages/ProblemList"));
const ProblemSolve = lazy(() => import("./pages/ProblemSolve"));
const Leaderboard = lazy(() => import("./pages/Leaderboard"));
const Admin = lazy(() => import("./pages/Admin"));
const Profile = lazy(() => import("./pages/Profile"));
import "./studio.css";
import "./theme.css";
import { Library, Trophy, ChartNoAxesColumn, CircleUserRound, LogOut, Settings2 } from "lucide-react";
const Contests = lazy(() => import("./pages/Contests"));
const Login = lazy(() => import("./pages/Login"));
import { AuthProvider, useAuth } from "./contexts/AuthContext";

const ProtectedRoute = ({ children }: { children: React.ReactNode }) => {
  const { token } = useAuth();
  if (!token) return <Navigate to="/login" replace />;
  return <>{children}</>;
};

const ProtectedAdminRoute = ({ children }: { children: React.ReactNode }) => {
  const { token, isAdmin } = useAuth();
  if (!token) return <Navigate to="/login" replace />;
  if (!isAdmin) return <Navigate to="/" replace />;
  return <>{children}</>;
};

const Navbar = () => {
  const { token, isAdmin, logout } = useAuth();
  
  const { pathname } = useLocation();
  if (!token) return null;
  return <header className="topbar"><div className="nav-wrap">
    <Link className="brand" to="/"><img src="/assets/mark.svg" alt=""/>Online Judge</Link>
    <nav aria-label="Main navigation">
      <NavLink to="/" end className={pathname.startsWith("/problems/")?"active":undefined}><Library/>Problems</NavLink>
      <NavLink to="/contests"><Trophy/>Contests</NavLink>
      <NavLink to="/leaderboard"><ChartNoAxesColumn/>Leaderboard</NavLink>
    </nav>
    <div className="account">
      {isAdmin?<NavLink to="/admin" aria-label="Admin"><Settings2/><span>Admin</span></NavLink>:<NavLink to="/profile" aria-label="Profile"><CircleUserRound/><span>Profile</span></NavLink>}
      <button onClick={logout} title="Sign out" aria-label="Sign out"><LogOut/></button>
    </div>
  </div></header>;
};

function App() {
  return (
    <AuthProvider>
      <Router>
        <div className="shell min-h-screen flex flex-col">
          <Navbar />
          <main className="flex-1 flex flex-col">
            <Suspense fallback={<p className="p-6" role="status">Loading...</p>}>
            <Routes>
              <Route path="/login" element={<Login />} />
              <Route path="/" element={<ProtectedRoute><ProblemList /></ProtectedRoute>} />
              <Route path="/problems/:id" element={<ProtectedRoute><ProblemSolve /></ProtectedRoute>} />
              <Route path="/contests" element={<ProtectedRoute><Contests /></ProtectedRoute>} />
              <Route path="/leaderboard" element={<ProtectedRoute><Leaderboard /></ProtectedRoute>} />
              <Route path="/profile" element={<ProtectedRoute><Profile /></ProtectedRoute>} />
              <Route path="/admin" element={<ProtectedAdminRoute><Admin /></ProtectedAdminRoute>} />
            </Routes>
            </Suspense>
          </main>
        </div>
      </Router>
    </AuthProvider>
  );
}

export default App;
