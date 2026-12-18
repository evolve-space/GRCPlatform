import { useCallback, useEffect, useState, type FormEvent } from "react";
import { QRCodeSVG } from "qrcode.react";
import { useAuth } from "../../context/auth-context";
import { obtenerMensajeError, setToken } from "../../lib/api";
import {
  activarMfa,
  cambiarContrasena,
  desactivarMfa,
  iniciarConfiguracionMfa,
  obtenerEstadoMfa,
  regenerarCodigosRecuperacion,
  type ConfiguracionMfa,
  type EstadoMfa,
} from "../../lib/mfa";

const CLASE_INPUT =
  "mt-1 w-full max-w-xs rounded-md border border-slate-300 px-3 py-2 text-sm focus:border-slate-500 focus:outline-none focus:ring-1 focus:ring-slate-500";
const CLASE_BOTON_PRIMARIO =
  "rounded-md bg-slate-900 px-4 py-2 text-sm font-medium text-white hover:bg-slate-800 disabled:opacity-60";
const CLASE_BOTON_SECUNDARIO =
  "rounded-md border border-slate-300 px-4 py-2 text-sm font-medium text-slate-700 hover:bg-slate-100 disabled:opacity-60";

type Panel = "ninguno" | "regenerar" | "desactivar";

function agruparSecreto(secreto: string): string {
  return secreto.replace(/(.{4})/g, "$1 ").trim();
}

function CodigosDeRecuperacion({ codigos, alTerminar }: { codigos: string[]; alTerminar: () => void }) {
  const [guardados, setGuardados] = useState(false);
  const [copiado, setCopiado] = useState(false);

  async function copiar() {
    try {
      await navigator.clipboard.writeText(codigos.join("\n"));
      setCopiado(true);
    } catch {
      setCopiado(false);
    }
  }

  function descargar() {
    const contenido = `Códigos de recuperación de GRCPlatform\nCada código solo puede usarse una vez.\n\n${codigos.join("\n")}\n`;
    const url = URL.createObjectURL(new Blob([contenido], { type: "text/plain" }));
    const enlace = document.createElement("a");
    enlace.href = url;
    enlace.download = "grcplatform-codigos-de-recuperacion.txt";
    enlace.click();
    URL.revokeObjectURL(url);
  }

  return (
    <div className="space-y-4">
      <p className="rounded-md bg-amber-50 px-3 py-2 text-sm text-amber-800">
        Guarda estos códigos en un lugar seguro. Se muestran solo ahora y no podrás volver a verlos. Cada uno permite
        entrar una vez si pierdes el acceso a tu aplicación autenticadora.
      </p>
      <ul className="grid max-w-md grid-cols-2 gap-2 font-mono text-sm text-slate-900">
        {codigos.map((codigo) => (
          <li key={codigo} className="rounded border border-slate-200 bg-slate-50 px-3 py-1.5 tracking-wider">
            {codigo}
          </li>
        ))}
      </ul>
      <div className="flex flex-wrap gap-2">
        <button type="button" onClick={copiar} className={CLASE_BOTON_SECUNDARIO}>
          {copiado ? "Copiados" : "Copiar"}
        </button>
        <button type="button" onClick={descargar} className={CLASE_BOTON_SECUNDARIO}>
          Descargar como archivo
        </button>
      </div>
      <label className="flex items-center gap-2 text-sm text-slate-700">
        <input type="checkbox" checked={guardados} onChange={(evento) => setGuardados(evento.target.checked)} />
        He guardado los códigos de recuperación
      </label>
      <button type="button" disabled={!guardados} onClick={alTerminar} className={CLASE_BOTON_PRIMARIO}>
        Hecho
      </button>
    </div>
  );
}


function CambiarContrasena({ mfaActivo, alCambiar }: { mfaActivo: boolean; alCambiar: () => Promise<void> }) {
  const [actual, setActual] = useState("");
  const [nueva, setNueva] = useState("");
  const [repetida, setRepetida] = useState("");
  const [codigo, setCodigo] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [mensaje, setMensaje] = useState<string | null>(null);
  const [trabajando, setTrabajando] = useState(false);

  async function enviar(evento: FormEvent) {
    evento.preventDefault();
    setError(null);
    setMensaje(null);
    if (nueva !== repetida) {
      setError("Las contraseñas nuevas no coinciden.");
      return;
    }
    setTrabajando(true);
    try {
      const tokenNuevo = await cambiarContrasena(actual, nueva, mfaActivo ? { code: codigo.trim() } : undefined);
      setToken(tokenNuevo);
      setActual("");
      setNueva("");
      setRepetida("");
      setCodigo("");
      setMensaje("Contraseña cambiada. Se han cerrado el resto de tus sesiones.");
      await alCambiar();
    } catch (err) {
      setError(obtenerMensajeError(err));
    } finally {
      setTrabajando(false);
    }
  }

  return (
    <section className="rounded-lg border border-slate-200 bg-white p-6">
      <h2 className="text-lg font-semibold text-slate-900">Cambiar contraseña</h2>
      <p className="mt-1 text-sm text-slate-600">Al cambiarla se cierran todas las demás sesiones abiertas de tu cuenta.</p>
      <form onSubmit={enviar} className="mt-4 space-y-3">
        <div>
          <label htmlFor="password-actual" className="block text-sm font-medium text-slate-700">
            Contraseña actual
          </label>
          <input id="password-actual" type="password" required autoComplete="current-password" value={actual} onChange={(e) => setActual(e.target.value)} className={CLASE_INPUT} />
        </div>
        <div>
          <label htmlFor="password-nueva" className="block text-sm font-medium text-slate-700">
            Contraseña nueva (mínimo 8 caracteres)
          </label>
          <input id="password-nueva" type="password" required minLength={8} autoComplete="new-password" value={nueva} onChange={(e) => setNueva(e.target.value)} className={CLASE_INPUT} />
        </div>
        <div>
          <label htmlFor="password-repetida" className="block text-sm font-medium text-slate-700">
            Repite la contraseña nueva
          </label>
          <input id="password-repetida" type="password" required minLength={8} autoComplete="new-password" value={repetida} onChange={(e) => setRepetida(e.target.value)} className={CLASE_INPUT} />
        </div>
        {mfaActivo && (
          <div>
            <label htmlFor="password-codigo" className="block text-sm font-medium text-slate-700">
              Código de la aplicación autenticadora
            </label>
            <input id="password-codigo" type="text" required autoComplete="one-time-code" inputMode="numeric" maxLength={7} value={codigo} onChange={(e) => setCodigo(e.target.value)} className={`${CLASE_INPUT} tracking-widest`} />
          </div>
        )}
        {error && <p className="rounded-md bg-red-50 px-3 py-2 text-sm text-red-700">{error}</p>}
        {mensaje && <p className="rounded-md bg-emerald-50 px-3 py-2 text-sm text-emerald-800">{mensaje}</p>}
        <button type="submit" disabled={trabajando} className={CLASE_BOTON_PRIMARIO}>
          {trabajando ? "Guardando…" : "Cambiar contraseña"}
        </button>
      </form>
    </section>
  );
}

export function SecurityPage() {
  const { recargarUsuario } = useAuth();
  const [estado, setEstado] = useState<EstadoMfa | null>(null);
  const [configuracion, setConfiguracion] = useState<ConfiguracionMfa | null>(null);
  const [pidiendoPassword, setPidiendoPassword] = useState(false);
  const [codigosNuevos, setCodigosNuevos] = useState<string[] | null>(null);
  const [panel, setPanel] = useState<Panel>("ninguno");
  const [codigo, setCodigo] = useState("");
  const [password, setPassword] = useState("");
  const [usarRecuperacion, setUsarRecuperacion] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [trabajando, setTrabajando] = useState(false);

  const cargarEstado = useCallback(async () => {
    try {
      setEstado(await obtenerEstadoMfa());
    } catch (err) {
      setError(obtenerMensajeError(err));
    }
  }, []);

  useEffect(() => {
    cargarEstado();
  }, [cargarEstado]);

  function limpiarFormulario() {
    setCodigo("");
    setPassword("");
    setUsarRecuperacion(false);
    setError(null);
  }

  async function ejecutar(accion: () => Promise<void>) {
    setError(null);
    setTrabajando(true);
    try {
      await accion();
    } catch (err) {
      setError(obtenerMensajeError(err));
    } finally {
      setTrabajando(false);
    }
  }

  function empezarConfiguracion(evento: FormEvent) {
    evento.preventDefault();
    return ejecutar(async () => {
      setConfiguracion(await iniciarConfiguracionMfa(password));
      setPidiendoPassword(false);
      limpiarFormulario();
    });
  }

  function confirmarActivacion(evento: FormEvent) {
    evento.preventDefault();
    return ejecutar(async () => {
      const codigos = await activarMfa(codigo.trim());
      setConfiguracion(null);
      setCodigo("");
      setCodigosNuevos(codigos);
      await cargarEstado();
      await recargarUsuario();
    });
  }

  function confirmarRegeneracion(evento: FormEvent) {
    evento.preventDefault();
    return ejecutar(async () => {
      const codigos = await regenerarCodigosRecuperacion(codigo.trim());
      setPanel("ninguno");
      limpiarFormulario();
      setCodigosNuevos(codigos);
      await cargarEstado();
    });
  }

  function confirmarDesactivacion(evento: FormEvent) {
    evento.preventDefault();
    return ejecutar(async () => {
      const valor = codigo.trim();
      const tokenNuevo = await desactivarMfa(password, usarRecuperacion ? { recovery_code: valor } : { code: valor });
      setToken(tokenNuevo);
      setPanel("ninguno");
      limpiarFormulario();
      await cargarEstado();
      await recargarUsuario();
    });
  }

  function abrirPanel(nuevo: Panel) {
    limpiarFormulario();
    setPanel(nuevo);
  }

  return (
    <div className="max-w-2xl space-y-6">
      <div>
        <h1 className="text-2xl font-semibold text-slate-900">Seguridad de la cuenta</h1>
        <p className="mt-1 text-sm text-slate-500">Gestiona cómo se protege el acceso a tu cuenta.</p>
      </div>

      <section className="rounded-lg border border-slate-200 bg-white p-6">
        <div className="flex items-start justify-between gap-4">
          <div>
            <h2 className="text-lg font-semibold text-slate-900">Verificación en dos pasos</h2>
            <p className="mt-1 text-sm text-slate-600">
              Además de la contraseña, se pide un código temporal generado por una aplicación autenticadora (Google
              Authenticator, Microsoft Authenticator, FreeOTP u otra compatible con TOTP).
            </p>
          </div>
          {estado && (
            <span
              className={`shrink-0 rounded-full px-3 py-1 text-xs font-medium ${
                estado.enabled ? "bg-emerald-100 text-emerald-800" : "bg-slate-100 text-slate-600"
              }`}
            >
              {estado.enabled ? "Activada" : "Desactivada"}
            </span>
          )}
        </div>

        {error && <p className="mt-4 rounded-md bg-red-50 px-3 py-2 text-sm text-red-700">{error}</p>}

        <div className="mt-5">
          {codigosNuevos ? (
            <CodigosDeRecuperacion codigos={codigosNuevos} alTerminar={() => setCodigosNuevos(null)} />
          ) : configuracion ? (
            <form onSubmit={confirmarActivacion} className="space-y-4">
              <p className="text-sm text-slate-700">
                1. Escanea este código QR con tu aplicación autenticadora.
              </p>
              <div className="inline-block rounded-md border border-slate-200 bg-white p-3">
                <QRCodeSVG value={configuracion.otpauth_uri} size={176} />
              </div>
              <p className="text-sm text-slate-700">
                Si no puedes escanearlo, introduce esta clave manualmente:
              </p>
              <p className="break-all rounded bg-slate-50 px-3 py-2 font-mono text-sm tracking-wider text-slate-900">
                {agruparSecreto(configuracion.secret)}
              </p>
              <div>
                <label htmlFor="codigo-activacion" className="block text-sm font-medium text-slate-700">
                  2. Introduce el código de 6 dígitos que muestra la aplicación
                </label>
                <input
                  id="codigo-activacion"
                  type="text"
                  required
                  autoComplete="one-time-code"
                  inputMode="numeric"
                  maxLength={7}
                  value={codigo}
                  onChange={(evento) => setCodigo(evento.target.value)}
                  className={`${CLASE_INPUT} tracking-widest`}
                />
              </div>
              <div className="flex gap-2">
                <button type="submit" disabled={trabajando} className={CLASE_BOTON_PRIMARIO}>
                  {trabajando ? "Comprobando…" : "Confirmar y activar"}
                </button>
                <button
                  type="button"
                  onClick={() => {
                    setConfiguracion(null);
                    limpiarFormulario();
                  }}
                  className={CLASE_BOTON_SECUNDARIO}
                >
                  Cancelar
                </button>
              </div>
            </form>
          ) : estado && !estado.enabled ? (
            pidiendoPassword ? (
              <form onSubmit={empezarConfiguracion} className="space-y-3">
                <label htmlFor="password-setup" className="block text-sm font-medium text-slate-700">
                  Confirma tu contraseña para continuar
                </label>
                <input
                  id="password-setup"
                  type="password"
                  required
                  autoComplete="current-password"
                  value={password}
                  onChange={(evento) => setPassword(evento.target.value)}
                  className={CLASE_INPUT}
                />
                <div className="flex gap-2">
                  <button type="submit" disabled={trabajando} className={CLASE_BOTON_PRIMARIO}>
                    Continuar
                  </button>
                  <button
                    type="button"
                    onClick={() => {
                      setPidiendoPassword(false);
                      limpiarFormulario();
                    }}
                    className={CLASE_BOTON_SECUNDARIO}
                  >
                    Cancelar
                  </button>
                </div>
              </form>
            ) : (
              <button
                type="button"
                onClick={() => {
                  limpiarFormulario();
                  setPidiendoPassword(true);
                }}
                className={CLASE_BOTON_PRIMARIO}
              >
                Activar verificación en dos pasos
              </button>
            )
          ) : estado ? (
            <div className="space-y-4">
              <p className="text-sm text-slate-700">
                Códigos de recuperación disponibles:{" "}
                <strong className={estado.recovery_codes_remaining <= 3 ? "text-red-700" : "text-slate-900"}>
                  {estado.recovery_codes_remaining}
                </strong>
                {estado.recovery_codes_remaining <= 3 && " (quedan pocos, genera un juego nuevo)"}
              </p>

              {panel === "ninguno" && (
                <div className="flex flex-wrap gap-2">
                  <button type="button" onClick={() => abrirPanel("regenerar")} className={CLASE_BOTON_SECUNDARIO}>
                    Generar códigos de recuperación nuevos
                  </button>
                  <button type="button" onClick={() => abrirPanel("desactivar")} className={CLASE_BOTON_SECUNDARIO}>
                    Desactivar
                  </button>
                </div>
              )}

              {panel === "regenerar" && (
                <form onSubmit={confirmarRegeneracion} className="space-y-3">
                  <p className="text-sm text-slate-600">
                    Los códigos anteriores dejarán de ser válidos. Confirma con un código de tu aplicación.
                  </p>
                  <label htmlFor="codigo-regenerar" className="block text-sm font-medium text-slate-700">
                    Código de la aplicación
                  </label>
                  <input
                    id="codigo-regenerar"
                    type="text"
                    required
                    autoComplete="one-time-code"
                    inputMode="numeric"
                    maxLength={7}
                    value={codigo}
                    onChange={(evento) => setCodigo(evento.target.value)}
                    className={`${CLASE_INPUT} tracking-widest`}
                  />
                  <div className="flex gap-2">
                    <button type="submit" disabled={trabajando} className={CLASE_BOTON_PRIMARIO}>
                      Generar
                    </button>
                    <button type="button" onClick={() => abrirPanel("ninguno")} className={CLASE_BOTON_SECUNDARIO}>
                      Cancelar
                    </button>
                  </div>
                </form>
              )}

              {panel === "desactivar" && (
                <form onSubmit={confirmarDesactivacion} className="space-y-3">
                  <p className="text-sm text-slate-600">
                    Tu cuenta quedará protegida solo por la contraseña. Confirma con tu contraseña y un código.
                  </p>
                  <div>
                    <label htmlFor="password-desactivar" className="block text-sm font-medium text-slate-700">
                      Contraseña
                    </label>
                    <input
                      id="password-desactivar"
                      type="password"
                      required
                      autoComplete="current-password"
                      value={password}
                      onChange={(evento) => setPassword(evento.target.value)}
                      className={CLASE_INPUT}
                    />
                  </div>
                  <div>
                    <label htmlFor="codigo-desactivar" className="block text-sm font-medium text-slate-700">
                      {usarRecuperacion ? "Código de recuperación" : "Código de la aplicación"}
                    </label>
                    <input
                      id="codigo-desactivar"
                      type="text"
                      required
                      autoComplete="one-time-code"
                      inputMode={usarRecuperacion ? "text" : "numeric"}
                      maxLength={usarRecuperacion ? 32 : 7}
                      value={codigo}
                      onChange={(evento) => setCodigo(evento.target.value)}
                      className={`${CLASE_INPUT} tracking-widest`}
                    />
                    <button
                      type="button"
                      onClick={() => {
                        setUsarRecuperacion((valor) => !valor);
                        setCodigo("");
                      }}
                      className="mt-1 block text-xs text-slate-500 underline hover:text-slate-900"
                    >
                      {usarRecuperacion ? "Usar el código de la aplicación" : "Usar un código de recuperación"}
                    </button>
                  </div>
                  <div className="flex gap-2">
                    <button
                      type="submit"
                      disabled={trabajando}
                      className="rounded-md bg-red-600 px-4 py-2 text-sm font-medium text-white hover:bg-red-700 disabled:opacity-60"
                    >
                      Desactivar verificación en dos pasos
                    </button>
                    <button type="button" onClick={() => abrirPanel("ninguno")} className={CLASE_BOTON_SECUNDARIO}>
                      Cancelar
                    </button>
                  </div>
                </form>
              )}
            </div>
          ) : (
            <p className="text-sm text-slate-500">Cargando…</p>
          )}
        </div>
      </section>

      <CambiarContrasena mfaActivo={!!estado?.enabled} alCambiar={recargarUsuario} />
    </div>
  );
}
