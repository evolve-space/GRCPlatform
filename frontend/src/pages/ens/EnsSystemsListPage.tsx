import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { Badge } from "../../components/Badge";
import { useAuth } from "../../context/auth-context";
import { obtenerMensajeError } from "../../lib/api";
import {
  DIMENSIONES_ENS,
  ETIQUETAS_CATEGORIA_ENS,
  ETIQUETAS_NIVEL_ENS,
  TONO_CATEGORIA_ENS,
  importarMarcoEns,
  listarSistemas,
  type SistemaInformacion,
} from "../../lib/ens";
import { puedeEscribir, puedeGestionarEns } from "../../lib/permisos";

export function EnsSystemsListPage() {
  const { usuario } = useAuth();
  const [sistemas, setSistemas] = useState<SistemaInformacion[]>([]);
  const [cargando, setCargando] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [mensaje, setMensaje] = useState<string | null>(null);
  const [importando, setImportando] = useState(false);

  useEffect(() => {
    listarSistemas()
      .then(setSistemas)
      .catch((err) => setError(obtenerMensajeError(err)))
      .finally(() => setCargando(false));
  }, []);

  async function importarCatalogo() {
    setError(null);
    setMensaje(null);
    setImportando(true);
    try {
      const resultado = await importarMarcoEns();
      setMensaje(
        resultado.requirements_created > 0
          ? `Catálogo importado: ${resultado.requirements_created} medidas añadidas al marco ENS.`
          : "El marco ENS ya contenía todas las medidas del catálogo. No se ha cambiado nada.",
      );
    } catch (err) {
      setError(obtenerMensajeError(err));
    } finally {
      setImportando(false);
    }
  }

  return (
    <div>
      <div className="flex flex-wrap items-center justify-between gap-3">
        <h1 className="text-2xl font-semibold text-slate-900">Esquema Nacional de Seguridad</h1>
        <div className="flex gap-2">
          {puedeGestionarEns(usuario?.role) && (
            <button
              type="button"
              disabled={importando}
              onClick={importarCatalogo}
              className="rounded-md border border-slate-300 px-4 py-2 text-sm font-medium text-slate-700 hover:bg-slate-100 disabled:opacity-60"
            >
              {importando ? "Importando…" : "Importar catálogo ENS"}
            </button>
          )}
          {puedeEscribir(usuario?.role) && (
            <Link
              to="/ens/sistemas/nuevo"
              className="rounded-md bg-slate-900 px-4 py-2 text-sm font-medium text-white hover:bg-slate-800"
            >
              Nuevo sistema
            </Link>
          )}
        </div>
      </div>

      <p className="mt-2 max-w-3xl text-sm text-slate-600">
        Cada sistema de información se categoriza según el Anexo I del Real Decreto 311/2022 (niveles de las
        dimensiones de seguridad). A partir de su categoría se obtiene la Declaración de Aplicabilidad con las
        medidas del Anexo II que le corresponden. La categoría la calcula siempre el servidor.
      </p>

      {mensaje && <p className="mt-4 rounded-md bg-emerald-50 px-3 py-2 text-sm text-emerald-800">{mensaje}</p>}
      {error && <p className="mt-4 rounded-md bg-red-50 px-3 py-2 text-sm text-red-700">{error}</p>}

      {cargando ? (
        <p className="mt-6 text-slate-400">Cargando…</p>
      ) : sistemas.length === 0 ? (
        <p className="mt-6 text-slate-400">Aún no hay sistemas de información registrados.</p>
      ) : (
        <div className="mt-6 overflow-hidden rounded-lg border border-slate-200 bg-white">
          <table className="min-w-full divide-y divide-slate-200 text-sm">
            <thead className="bg-slate-50 text-left text-xs uppercase tracking-wide text-slate-500">
              <tr>
                <th className="px-4 py-3">Código</th>
                <th className="px-4 py-3">Sistema</th>
                <th className="px-4 py-3">Responsable</th>
                <th className="px-4 py-3">Categoría</th>
                <th className="px-4 py-3">Dimensiones</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {sistemas.map((sistema) => (
                <tr key={sistema.id} className="hover:bg-slate-50">
                  <td className="px-4 py-3 font-medium text-slate-900">
                    <Link to={`/ens/sistemas/${sistema.id}`} className="hover:underline">
                      {sistema.code}
                    </Link>
                  </td>
                  <td className="px-4 py-3 text-slate-700">{sistema.name}</td>
                  <td className="px-4 py-3 text-slate-600">{sistema.owner}</td>
                  <td className="px-4 py-3">
                    {sistema.category && (
                      <Badge tono={TONO_CATEGORIA_ENS[sistema.category]}>
                        {ETIQUETAS_CATEGORIA_ENS[sistema.category]}
                      </Badge>
                    )}
                  </td>
                  <td className="px-4 py-3 text-xs text-slate-600">
                    {DIMENSIONES_ENS.filter((d) => sistema[d.campo] !== null)
                      .map((d) => `${d.sigla}: ${ETIQUETAS_NIVEL_ENS[sistema[d.campo] as keyof typeof ETIQUETAS_NIVEL_ENS]}`)
                      .join(" · ")}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}
