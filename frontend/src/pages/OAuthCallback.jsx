import { useEffect, useRef, useState } from "react";
import { apiFetch } from "../services/apiClient";
import { PasswordRecovery } from "../components/PasswordRecovery";

export default function OAuthCallback() {
  const started = useRef(false);
  const [error, setError] = useState("");
  const [verified, setVerified] = useState(null);

  useEffect(() => {
    if (started.current) return;
    started.current = true;
    async function finish() {
      const params = new URLSearchParams(window.location.search);
      window.history.replaceState(null, "", "/oauth/callback");
      const saved = sessionStorage.getItem("hrGoogle");
      sessionStorage.removeItem("hrGoogle");
      const flow = saved && JSON.parse(saved);
      if (!flow?.state || params.get("state") !== flow.state || Date.now() - flow.started > 600000) {
        throw new Error("Sign-in expired or could not be verified. Start again.");
      }
      if (params.has("error") || !params.get("code")) {
        throw new Error("Google sign-in was canceled or declined.");
      }
      const result = await apiFetch("/hr/google", {
        method: "POST",
        body: JSON.stringify({
          code: params.get("code"), verifier: flow.verifier, role: flow.role, recovery: !!flow.recovery,
          redirect: window.location.origin + "/oauth/callback",
        }),
      });
      if (flow.recovery && result.resetCode) {
        setVerified(result);
        return;
      }
      if (result.pending) {
        sessionStorage.setItem("hrGoogleNotice", "Google account verified. HR must approve your access before you can sign in.");
      } else if (result.token) {
        sessionStorage.setItem("hrSession", result.token);
      } else {
        throw new Error("Google sign-in did not complete.");
      }
      window.location.replace("/");
    }
    finish().catch(e => setError(e.message));
  }, []);

  if (verified) return <main className="rx rx-login">
    <div className="rx-card"><PasswordRecovery verified={verified}/></div>
  </main>;
  return <main className="rx rx-login">
    <div className="rx-card">
      <h1>Google sign-in</h1>
      {error ? <><p role="alert">{error}</p><a href="/login">Back to sign in</a></> :
        <p role="status">Verifying your Google account…</p>}
    </div>
  </main>;
}

