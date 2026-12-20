import React, { useRef, useState } from "react";
import { apiFetch } from "../services/apiClient";

export function PasswordRecovery({ verified, username, onGoogle, busy }) {
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState("");
  async function submit(event) {
    event.preventDefault();
    const fields = new FormData(event.currentTarget);
    const password = fields.get("password");
    if (fields.get("confirm") !== password) return setError("Passwords do not match.");
    setError("");
    setSaving(true);
    try {
      const result = await apiFetch("/hr/reset-password", {
        method: "POST",
        body: JSON.stringify({
          username: verified?.username || fields.get("username"),
          code: verified?.resetCode || fields.get("code"), password,
        }),
      });
      sessionStorage.removeItem("hrSession");
      sessionStorage.setItem("hrGoogleNotice", result.message);
      window.location.replace("/login");
    } catch (e) {
      setError(e.message);
      setSaving(false);
    }
  }
  return <>
    <h1>{verified ? "Set a new password" : "Forgot password?"}</h1>
    {verified ? <p>Google verified {verified.username}. Finish within 15 minutes.</p> : <>
      <p>Verify the Google account that matches your RELEX email.</p>
      <button type="button" className="primary" disabled={busy || saving} onClick={onGoogle}>Verify with Google</button>
      <div className="rx-divider">or</div>
      <p>Employees can ask HR for a one-time code. It expires in 15 minutes.</p>
    </>}
    <form onSubmit={submit}>
      {!verified && <>
        <label>Username or email<input name="username" required autoComplete="username" defaultValue={username}/></label>
        <label>Recovery code<input name="code" required autoComplete="one-time-code" spellCheck={false}/></label>
      </>}
      <label>New password<input type="password" name="password" required minLength={10}
        placeholder="At least 10 characters" autoComplete="new-password"/></label>
      <label>Confirm new password<input type="password" name="confirm" required minLength={10} autoComplete="new-password"/></label>
      {error && <p role="alert">{error}</p>}
      <button className="primary" disabled={saving || busy}>{saving ? "Updating…" : "Reset password"}</button>
    </form>
    <button className="rx-switch" type="button" onClick={() => window.location.replace("/login")}>Back to sign in</button>
  </>;
}

export function IssueCode({ username, request }) {
  const dialog = useRef(null);
  const [code, setCode] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  async function issue() {
    setBusy(true);
    setError("");
    try {
      const result = await request("recovery-code", {username});
      if (dialog.current?.open) setCode(result.resetCode);
    } catch (e) {
      setError(e.message);
    } finally {
      setBusy(false);
    }
  }
  return <>
    <button onClick={() => dialog.current.showModal()}>Password recovery</button>
    <dialog className="rx-reset-dialog" ref={dialog} onClose={() => { setCode(""); setError(""); }}>
      <h2>Recover access for {username}</h2>
      {code ? <>
        <p>Share this code privately with the verified employee. It expires in 15 minutes.</p>
        <code>{code}</code>
      </> : <>
        <p>Verify the employee’s identity first. A new code replaces any previous code.</p>
        <button className="primary" disabled={busy} onClick={issue}>Issue one-time code</button>
      </>}
      {error && <p role="alert">{error}</p>}
      <button onClick={() => dialog.current.close()}>Close</button>
    </dialog>
  </>;
}
