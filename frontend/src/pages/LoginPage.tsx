import { useState, type FormEvent } from "react";
import { Navigate } from "react-router-dom";
import { useAuth } from "../context/auth-context";
import { obtenerMensajeError } from "../lib/api";

const CLASE_INPUT =
  "mt-1 w-full rounded-md border border-slate-300 px-3 py-2 text-sm focus:border-slate-500 focus:outline-none focus:ring-1 focus:ring-slate-500";

export function LoginPage() {
  const { usuario, iniciarSesion, verificarMfa } = useAuth();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [mfaToken, setMfaToken] = useState<string | null>(null);
  const [codigo, setCodigo] = useState("");
  const [usarRecuperacion, setUsarRecuperacion] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [enviando, setEnviando] = useState(false);

  if (usuario) {
    return <Navigate to="/" replace />;
  }

  async function manejarEnvioCredenciales(evento: FormEvent) {
    evento.preventDefault();
    setError(null);
    setEnviando(true);
    try {
      const resultado = await iniciarSesion(email, password);
      if (resultado.mfaRequerido) {
        setMfaToken(resultado.mfaToken);
        setPassword("");
      }
    } catch (err) {
      setError(obtenerMensajeError(err));
    } finally {
      setEnviando(false);
    }
  }

  async function manejarEnvioCodigo(evento: FormEvent) {
    evento.preventDefault();
    if (!mfaToken) return;
    setError(null);
    setEnviando(true);
    try {
      const valor = codigo.trim();
      await verificarMfa(mfaToken, usarRecuperacion ? { recovery_code: valor } : { code: valor });
    } catch (err) {
      setError(obtenerMensajeError(err));
    } finally {
      setEnviando(false);
    }
  }

  function volverALasCredenciales() {
    setMfaToken(null);
    setCodigo("");
    setUsarRecuperacion(false);
    setError(null);
  }

  return (
    <div className="flex min-h-screen items-center justify-center bg-slate-50 px-4">
      <div className="w-full max-w-sm rounded-lg border border-slate-200 bg-white p-8 shadow-sm">
        <h1 className="text-center text-2xl font-semibold text-slate-900">GRCPlatform</h1>
        <p className="mt-1 text-center text-sm text-slate-500">
          {mfaToken ? "Verificación en dos pasos" : "Inicia sesión para acceder a la plataforma"}
        </p>

        {!mfaToken ? (
          <form onSubmit={manejarEnvioCredenciales} className="mt-6 space-y-4">
            <div>
              <label htmlFor="email" className="block text-sm font-medium text-slate-700">
                Correo electrónico
              </label>
              <input
                id="email"
                type="email"
                required
                autoComplete="username"
                value={email}
                onChange={(evento) => setEmail(evento.target.value)}
                className={CLASE_INPUT}
              />
            </div>
            <div>
              <label htmlFor="password" className="block text-sm font-medium text-slate-700">
                Contraseña
              </label>
              <input
                id="password"
                type="password"
                required
                autoComplete="current-password"
                value={password}
                onChange={(evento) => setPassword(evento.target.value)}
                className={CLASE_INPUT}
              />
            </div>

            {error && <p className="rounded-md bg-red-50 px-3 py-2 text-sm text-red-700">{error}</p>}

            <button
              type="submit"
              disabled={enviando}
              className="w-full rounded-md bg-slate-900 px-3 py-2 text-sm font-medium text-white hover:bg-slate-800 disabled:opacity-60"
            >
              {enviando ? "Accediendo…" : "Iniciar sesión"}
            </button>
          </form>
        ) : (
          <form onSubmit={manejarEnvioCodigo} className="mt-6 space-y-4">
            <div>
              <label htmlFor="codigo-mfa" className="block text-sm font-medium text-slate-700">
                {usarRecuperacion ? "Código de recuperación" : "Código de tu aplicación autenticadora"}
              </label>
              <input
                id="codigo-mfa"
                type="text"
                required
                autoFocus
                autoComplete="one-time-code"
                inputMode={usarRecuperacion ? "text" : "numeric"}
                maxLength={usarRecuperacion ? 32 : 7}
                placeholder={usarRecuperacion ? "XXXX-XXXXXX-XXXXXX-XXXXXX" : "123456"}
                value={codigo}
                onChange={(evento) => setCodigo(evento.target.value)}
                className={`${CLASE_INPUT} tracking-widest`}
              />
              <p className="mt-1 text-xs text-slate-500">
                {usarRecuperacion
                  ? "Cada código de recuperación solo puede usarse una vez."
                  : "Introduce el código de 6 dígitos que muestra la aplicación."}
              </p>
            </div>

            {error && <p className="rounded-md bg-red-50 px-3 py-2 text-sm text-red-700">{error}</p>}

            <button
              type="submit"
              disabled={enviando}
              className="w-full rounded-md bg-slate-900 px-3 py-2 text-sm font-medium text-white hover:bg-slate-800 disabled:opacity-60"
            >
              {enviando ? "Verificando…" : "Verificar"}
            </button>

            <div className="flex items-center justify-between text-sm">
              <button
                type="button"
                onClick={() => {
                  setUsarRecuperacion((valor) => !valor);
                  setCodigo("");
                  setError(null);
                }}
                className="text-slate-600 underline hover:text-slate-900"
              >
                {usarRecuperacion ? "Usar el código de la aplicación" : "Usar un código de recuperación"}
              </button>
              <button
                type="button"
                onClick={volverALasCredenciales}
                className="text-slate-500 hover:text-slate-900"
              >
                Volver
              </button>
            </div>
          </form>
        )}
      </div>
    </div>
  );
}
