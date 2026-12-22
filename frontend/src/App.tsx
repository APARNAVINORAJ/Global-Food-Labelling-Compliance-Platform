import { useEffect, useState } from "react";
import { Navigate, Route, Routes } from "react-router-dom";
import { clearToken, getToken, onSignedOut } from "./api/auth";
import { getCurrentUser } from "./api/client";
import Layout from "./components/Layout";
import AdminAccessRequestsPage from "./pages/AdminAccessRequestsPage";
import AskQuestionPage from "./pages/AskQuestionPage";
import IngredientCheckPage from "./pages/IngredientCheckPage";
import LabelCheckPage from "./pages/LabelCheckPage";
import LoginPage from "./pages/LoginPage";
import NutritionClaimsPage from "./pages/NutritionClaimsPage";
import SignupPage from "./pages/SignupPage";
import type { Jurisdiction, UserRole } from "./types/api";

export default function App() {
  const [jurisdiction, setJurisdiction] = useState<Jurisdiction>("FSANZ");

  // The stored access token is the real signal: initialising from it means a
  // reload with a still-valid session in sessionStorage does not bounce the
  // user to /login. onSignedOut keeps this in sync afterwards, whether sign
  // out was explicit or a failed token refresh forced it.
  const [signedIn, setSignedIn] = useState(() => Boolean(getToken()));

  // Not persisted: sessionStorage only holds tokens, so a reload restores
  // signedIn but not this, and it is fetched fresh below whenever a session
  // starts or is found already restored.
  const [role, setRole] = useState<UserRole | null>(null);

  async function fetchRole() {
    try {
      const user = await getCurrentUser();
      setRole(user.role);
    } catch {
      // Whoami failing does not sign anyone out on its own; the admin nav
      // entry and route just stay unavailable until it succeeds.
      setRole(null);
    }
  }

  useEffect(() => {
    // Runs once, against the initial (possibly session-restored) signedIn
    // value: a fresh sign-in triggers its own fetch through onSignIn below.
    if (signedIn) void fetchRole();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  useEffect(
    () =>
      onSignedOut(() => {
        setSignedIn(false);
        setRole(null);
      }),
    []
  );

  return (
    <Routes>
      <Route
        path="/login"
        element={
          signedIn ? (
            <Navigate to="/" replace />
          ) : (
            <LoginPage
              onSignIn={() => {
                setSignedIn(true);
                void fetchRole();
              }}
            />
          )
        }
      />
      <Route
        path="/signup"
        element={
          signedIn ? (
            <Navigate to="/" replace />
          ) : (
            <SignupPage />
          )
        }
      />
      <Route
        path="/*"
        element={
          signedIn ? (
            <Layout
              jurisdiction={jurisdiction}
              onJurisdictionChange={setJurisdiction}
              onSignOut={() => clearToken()}
              isAdmin={role === "ADMIN"}
            >
              <Routes>
                <Route
                  path="/"
                  element={<AskQuestionPage jurisdiction={jurisdiction} />}
                />
                <Route
                  path="/ingredient-check"
                  element={<IngredientCheckPage jurisdiction={jurisdiction} />}
                />
                <Route
                  path="/label-check"
                  element={<LabelCheckPage jurisdiction={jurisdiction} />}
                />
                <Route
                  path="/nutrition-claims"
                  element={<NutritionClaimsPage jurisdiction={jurisdiction} />}
                />
                <Route
                  path="/admin/access-requests"
                  // Checked here too, not just hidden from the nav: visiting
                  // the URL directly as a non-admin must not reach the table.
                  element={<AdminAccessRequestsPage isAdmin={role === "ADMIN"} />}
                />
                <Route path="*" element={<Navigate to="/" replace />} />
              </Routes>
            </Layout>
          ) : (
            <Navigate to="/login" replace />
          )
        }
      />
    </Routes>
  );
}
