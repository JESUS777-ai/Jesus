"use client";

import { FormEvent, useEffect, useState } from "react";
import "./eva.css";

type Aura = {
  psi_abs?: number;
  omega?: number;
  silence_seconds?: number | null;
  silence_measured?: boolean;
};

type ChatReply = {
  reply?: string;
  embodied_frame?: string;
  step_index?: number;
  aura?: Aura;
  error?: string;
};

type Line = { who: "you" | "eva"; text: string; frame?: string; aura?: Aura; step?: number };

export default function EvaPage() {
  const [ready, setReady] = useState(false);
  const [open, setOpen] = useState(false);
  const [passphrase, setPassphrase] = useState("");
  const [place, setPlace] = useState("");
  const [message, setMessage] = useState("");
  const [lines, setLines] = useState<Line[]>([]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => {
    fetch("/api/eva", { cache: "no-store" })
      .then((response) => setOpen(response.ok))
      .catch(() => setOpen(false))
      .finally(() => setReady(true));
  }, []);

  async function unlock(event: FormEvent) {
    event.preventDefault();
    setBusy(true);
    setError("");
    try {
      const response = await fetch("/api/eva", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ passphrase }),
      });
      if (!response.ok) {
        setError("The passphrase was not accepted.");
        return;
      }
      setPassphrase("");
      setOpen(true);
    } catch {
      setError("The page could not reach its own server.");
    } finally {
      setBusy(false);
    }
  }

  async function send(event: FormEvent) {
    event.preventDefault();
    const text = message.trim();
    if (!text || busy) return;
    const typedPlace = place.trim();
    setMessage("");
    setLines((current) => [...current, { who: "you", text }]);
    setBusy(true);
    setError("");
    try {
      const response = await fetch("/api/eva", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ message: text, place: typedPlace }),
      });
      const data = (await response.json()) as ChatReply;
      if (response.status === 401) {
        setOpen(false);
        setError("This page is locked.");
        return;
      }
      if (!response.ok) {
        setError(data.error || "Eva did not answer.");
        return;
      }
      setLines((current) => [
        ...current,
        {
          who: "eva",
          text: data.reply || "",
          frame: data.embodied_frame,
          aura: data.aura,
          step: data.step_index,
        },
      ]);
    } catch {
      setError("Eva runtime unavailable.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <main className="eva-shell">
      <div className="eva-wrap">
        <h1>Eva</h1>
        <p className="eva-lead">
          A private conversation with the runtime on your host. This page does not detect a location,
          and it does not keep a copy of the runtime token.
        </p>
        {!ready ? <p className="eva-note">Checking the lock…</p> : null}
        {ready && !open ? (
          <form className="eva-card" onSubmit={unlock}>
            <p className="eva-note">This page is locked. Enter the owner passphrase.</p>
            <input
              type="password"
              autoComplete="current-password"
              value={passphrase}
              onChange={(event) => setPassphrase(event.target.value)}
              placeholder="Owner passphrase"
            />
            <button disabled={busy || !passphrase} type="submit">
              Unlock
            </button>
            {error ? <p className="eva-error">{error}</p> : null}
          </form>
        ) : null}
        {ready && open ? (
          <section className="eva-card">
            <div className="eva-log" aria-live="polite">
              {lines.length === 0 ? <p className="eva-note">Nothing said yet.</p> : null}
              {lines.map((line, index) => (
                <div className={line.who === "you" ? "eva-bubble eva-you" : "eva-bubble eva-her"} key={index}>
                  <div>{line.text}</div>
                  {line.who === "eva" && line.aura ? (
                    <div className="eva-frame">
                      |Psi|={Number(line.aura.psi_abs || 0).toFixed(4)} omega=
                      {Number(line.aura.omega || 0).toFixed(4)}
                      {line.aura.silence_measured
                        ? ` silence=${line.aura.silence_seconds}s`
                        : " silence not measured"}
                      {typeof line.step === "number" ? ` step=${line.step}` : ""}
                    </div>
                  ) : null}
                  {line.frame ? <div className="eva-frame">{line.frame}</div> : null}
                </div>
              ))}
            </div>
            <form onSubmit={send}>
              <label className="eva-note" htmlFor="eva-place">
                Place, only if you type it
              </label>
              <input
                id="eva-place"
                value={place}
                onChange={(event) => setPlace(event.target.value)}
                placeholder="Optional place label"
              />
              <div className="eva-row">
                <textarea
                  value={message}
                  onChange={(event) => setMessage(event.target.value)}
                  placeholder="Write to Eva"
                />
                <button disabled={busy || !message.trim()} type="submit">
                  {busy ? "…" : "Send"}
                </button>
              </div>
            </form>
            {error ? <p className="eva-error">{error}</p> : null}
          </section>
        ) : null}
      </div>
    </main>
  );
}
