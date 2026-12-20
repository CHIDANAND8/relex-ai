import React, { useEffect, useState } from "react";

const groups = [
  ["Personal details", [["name","Full name"],["dob","Date of birth","date"],["phone","Mobile number","tel"],
    ["email","Contact email","email"],["city","City"],["address","Address"]]],
  ["Education and work", [["education","Qualification / degree"],["institution","School or university"],
    ["graduation","Graduation year","number"],["department","Department"],["title","Job title"],["skills","Skills"]]],
  ["Emergency contact", [["emergency_name","Contact name"],["emergency_phone","Contact number","tel"]]],
];

function age(dob) {
  if (!dob) return "";
  const [year, month, day] = dob.split("-").map(Number);
  const now = new Date();
  const birthdayPending = now.getMonth()+1 < month || (now.getMonth()+1 === month && now.getDate() < day);
  const years = now.getFullYear() - year - Number(birthdayPending);
  return years >= 0 && years <= 125 ? "Age · " + years : "Check the date";
}

export default function MyProfile({ request, account }) {
  const [saved, setSaved] = useState(null);
  const [details, setDetails] = useState({});
  const [confirmed, setConfirmed] = useState(false);
  const [sent, setSent] = useState(false);
  const [code, setCode] = useState("");
  const [busy, setBusy] = useState(false);
  const [feedback, setFeedback] = useState({});
  useEffect(() => {
    let active = true;
    request("profile").then(data => {
      if (active) { setSaved(data); setDetails(data.details); }
    }).catch(e => { if (active) setFeedback({error:e.message}); });
    return () => { active = false; };
  }, [request]);

  async function run(section, action) {
    setBusy(true);
    setFeedback({});
    try { setFeedback({section, message:await action()}); }
    catch (e) { setFeedback({section, error:e.message}); }
    finally { setBusy(false); }
  }
  function notice(section) {
    return feedback.section === section && (feedback.error ?
      <p role="alert">{feedback.error}</p> : <p role="status">{feedback.message}</p>);
  }
  function save(e) {
    e.preventDefault();
    run("details", async () => {
      const result = await request("profile", {...details, confirmed});
      setSaved(result);
      setDetails(result.details);
      setConfirmed(false);
      return "Profile saved.";
    });
  }
  function verify(value) {
    run("phone", async () => {
      const result = await request("profile/verify", {code:value});
      setSaved(result);
      setSent(!result.verified);
      setCode("");
      return result.verified ? "Mobile number verified." : "Check your phone for a verification code.";
    });
  }
  function password(e) {
    e.preventDefault();
    const form = e.currentTarget;
    const values = new FormData(form);
    run("password", async () => {
      if (values.get("new_password") !== values.get("confirm")) throw new Error("Passwords do not match.");
      const result = await request("profile/password", {
        current_password:values.get("current_password"), new_password:values.get("new_password"),
      });
      form.reset();
      return result.message;
    });
  }
  if (!saved) return <p role={feedback.error ? "alert" : "status"}>{feedback.error || "Loading profile…"}</p>;
  const numberSaved = saved.details.phone && details.phone === saved.details.phone;
  return <>
    <form className="rx-card rx-profile" onSubmit={save}>
      <b>Sign-in account · {account}</b>
      <p>These details are private to your profile. Contact information does not change your sign-in account.</p>
      {groups.map(([title, fields]) => <fieldset key={title} disabled={busy}>
        <legend>{title}</legend>
        <div className="rx-profile-grid">{fields.map(([id,label,type]) =>
          <label key={id}>{label}
            <input type={type || "text"} name={id} value={details[id] || ""} maxLength={200}
              placeholder={type === "tel" ? "+91 98765 43210" : undefined}
              onChange={e => {
                setDetails({...details,[id]:e.target.value});
                setConfirmed(false);
                setFeedback({});
                if (id === "phone") { setSent(false); setCode(""); }
              }}/>
            {id === "dob" && details.dob && <span>{age(details.dob)}</span>}
            {id === "phone" && numberSaved && <span>{saved.verified ? "Verified by SMS" : "Self-confirmed"}</span>}
          </label>)}</div>
      </fieldset>)}
      <label className="rx-confirm"><input type="checkbox" required disabled={busy} checked={confirmed}
        onChange={e => setConfirmed(e.target.checked)}/>I reviewed these details and confirm they are accurate.</label>
      <button className="primary" disabled={busy || !confirmed}>Save profile</button>
      {notice("details")}
    </form>
    {numberSaved && !saved.verified && <article className="rx-card">
      <h2>Mobile verification</h2>
      {saved.sms ? <>
        <button disabled={busy} onClick={() => verify("")}>{sent ? "Resend code" : "Text me a code"}</button>
        {sent && <form onSubmit={e => { e.preventDefault(); verify(code); }}>
          <label>SMS code<input inputMode="numeric" autoComplete="one-time-code" required pattern="[0-9]{4,10}"
            value={code} onChange={e => setCode(e.target.value)}/></label>
          <button disabled={busy}>Verify number</button>
        </form>}
      </> : <p>Your number is self-confirmed. SMS verification is not configured.</p>}
      {notice("phone")}
    </article>}
    <form className="rx-card" onSubmit={password}>
      <h2>Change password</h2>
      <p>If you use Google and have no password, use Forgot password on the sign-in screen to set one.</p>
      <label>Current password<input type="password" autoComplete="current-password" name="current_password" required/></label>
      <div className="rx-profile-grid">
        <label>New password<input type="password" autoComplete="new-password" name="new_password" required minLength={10} placeholder="At least 10 characters"/></label>
        <label>Confirm new password<input type="password" autoComplete="new-password" name="confirm" required minLength={10}/></label>
      </div>
      <button disabled={busy}>Change password</button>
      {notice("password")}
    </form>
  </>;
}
