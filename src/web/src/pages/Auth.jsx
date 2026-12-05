import { useState } from "react";
import { useLocation, useNavigate } from "react-router";
import { useQueryClient } from "@tanstack/react-query";
import { errorMessage, post } from "../lib/api";
import { Button, Field, Input } from "../components/ui";

function AuthFrame({ title, children, intro }) {
  return (
    <main className="grid min-h-full place-items-center p-6">
      <div className="w-full max-w-sm">
        <p className="mb-6 text-lead font-semibold">
          Pwn<span className="text-signal">Cortex</span>
        </p>
        <h1 className="text-title">{title}</h1>
        {intro && <p className="mt-1 text-body text-ink-2">{intro}</p>}
        <div className="mt-6">{children}</div>
      </div>
    </main>
  );
}

export function LoginPage() {
  const qc = useQueryClient();
  const navigate = useNavigate();
  const from = useLocation().state?.from || "/";
  const [password, setPassword] = useState("");
  const [error, setError] = useState(null);
  const [busy, setBusy] = useState(false);

  const submit = async (e) => {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      const s = await post("/auth/login", { password });
      qc.setQueryData(["auth"], s);
      navigate(from, { replace: true });
    } catch (err) {
      setError(errorMessage(err));
      setPassword("");
    } finally {
      setBusy(false);
    }
  };

  return (
    <AuthFrame title="Entrar">
      <form onSubmit={submit} className="flex flex-col gap-4">
        <Field label="Senha do operador" error={error}>
          <Input type="password" autoComplete="current-password" autoFocus value={password} onChange={(e) => setPassword(e.target.value)} required />
        </Field>
        <Button type="submit" variant="primary" loading={busy} disabled={!password}>
          Entrar
        </Button>
      </form>
    </AuthFrame>
  );
}

export function SetupPage() {
  const qc = useQueryClient();
  const navigate = useNavigate();
  const [form, setForm] = useState({ token: "", password: "", confirm: "" });
  const [error, setError] = useState(null);
  const [busy, setBusy] = useState(false);
  const mismatch = form.confirm && form.password !== form.confirm;

  const submit = async (e) => {
    e.preventDefault();
    if (mismatch) return;
    setBusy(true);
    setError(null);
    try {
      const s = await post("/auth/setup", { token: form.token.trim(), password: form.password });
      qc.setQueryData(["auth"], s);
      navigate("/", { replace: true });
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setBusy(false);
    }
  };
  const set = (k) => (e) => setForm({ ...form, [k]: e.target.value });

  return (
    <AuthFrame
      title="Definir a senha do operador"
      intro={
        <>
          O token de configuração foi impresso no log da API no primeiro boot. Veja com{" "}
          <code className="font-mono text-ink">docker compose logs api</code>.
        </>
      }
    >
      <form onSubmit={submit} className="flex flex-col gap-4">
        <Field label="Token de configuração">
          <Input mono autoFocus autoComplete="off" value={form.token} onChange={set("token")} required />
        </Field>
        <Field label="Nova senha" hint="Pelo menos 10 caracteres.">
          <Input type="password" autoComplete="new-password" minLength={10} value={form.password} onChange={set("password")} required />
        </Field>
        <Field label="Repita a senha" error={mismatch ? "As senhas não conferem." : error}>
          <Input type="password" autoComplete="new-password" value={form.confirm} onChange={set("confirm")} required />
        </Field>
        <Button type="submit" variant="primary" loading={busy} disabled={mismatch || form.password.length < 10 || !form.token}>
          Salvar senha e entrar
        </Button>
      </form>
    </AuthFrame>
  );
}
