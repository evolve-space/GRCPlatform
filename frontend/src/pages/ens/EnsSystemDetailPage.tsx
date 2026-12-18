import { Fragment, useCallback, useEffect, useMemo, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { Badge } from "../../components/Badge";
import { useAuth } from "../../context/auth-context";
import { obtenerMensajeError } from "../../lib/api";
import {
  DIMENSIONES_ENS,
  ETIQUETAS_CATEGORIA_ENS,
  ETIQUETAS_NIVEL_ENS,
  TONO_CATEGORIA_ENS,
  descargarDdaCsv,
  eliminarSistema,
  excluirMedida,
  importarMarcoEns,
  obtenerDda,
  obtenerMedida,
  quitarExclusion,
  type Dda,
  type DetalleMedida,
  type EstadoCobertura,
  type EstadoMedida,
  type MedidaDda,
} from "../../lib/ens";
import type { Tono } from "../../lib/labels";
import { puedeEliminar, puedeEscribir, puedeGestionarEns } from "../../lib/permisos";

const ETIQUETA_ESTADO: Record<EstadoMedida, string> = {
  applicable: "Aplica",
  excluded: "Excluida",
  not_applicable: "No aplica",
};
const TONO_ESTADO: Record<EstadoMedida, Tono> = { applicable: "azul", excluded: "ambar", not_applicable: "gris" };
const ETIQUETA_MOTIVO: Record<string, string> = {
  not_applicable_by_level: "No exigible para la categoría o el nivel del sistema (n.a. en el Anexo II).",
  dimension_not_relevant: "Ninguna dimensión de esta medida es relevante en el sistema.",
};
const ETIQUETA_COBERTURA: Record<EstadoCobertura, string> = {
  implemented: "Implementada",
  partially_implemented: "Parcial",
  not_implemented: "No implementada",
  without_control: "Sin control",
};
const TONO_COBERTURA: Record<EstadoCobertura, Tono> = {
  implemented: "verde",
  partially_implemented: "ambar",
  not_implemented: "rojo",
  without_control: "gris",
};
const ETIQUETA_GRUPO: Record<string, string> = {
  org: "Marco organizativo",
  op: "Marco operacional",
  mp: "Medidas de protección",
};

function textoRefuerzos(medida: MedidaDda): string {
  const partes = [...medida.reinforcements];
  for (const grupo of medida.reinforcement_choices) partes.push(`${grupo.join(" o ")} (a elegir)`);
  return partes.join(", ");
}

function TarjetaResumen({ titulo, valor, tono }: { titulo: string; valor: number; tono?: string }) {
  return (
    <div className="rounded-lg border border-slate-200 bg-white px-4 py-3">
      <p className="text-xs text-slate-500">{titulo}</p>
      <p className={`mt-1 text-2xl font-semibold ${tono ?? "text-slate-900"}`}>{valor}</p>
    </div>
  );
}

function DetalleFila({
  medida,
  sistemaId,
  puedeGestionar,
  alCambiar,
}: {
  medida: MedidaDda;
  sistemaId: string;
  puedeGestionar: boolean;
  alCambiar: () => Promise<void>;
}) {
  const [detalle, setDetalle] = useState<DetalleMedida | null>(null);
  const [justificacion, setJustificacion] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [trabajando, setTrabajando] = useState(false);

  useEffect(() => {
    obtenerMedida(medida.code)
      .then(setDetalle)
      .catch((err) => setError(obtenerMensajeError(err)));
  }, [medida.code]);

  async function ejecutar(accion: () => Promise<void>) {
    setError(null);
    setTrabajando(true);
    try {
      await accion();
      setJustificacion("");
      await alCambiar();
    } catch (err) {
      setError(obtenerMensajeError(err));
    } finally {
      setTrabajando(false);
    }
  }

  const exigidos = new Set([...medida.reinforcements, ...medida.reinforcement_choices.flat()]);

  return (
    <div className="space-y-4 bg-slate-50 px-4 py-4 text-sm">
      {medida.status === "not_applicable" && medida.reason && (
        <p className="text-slate-600">{ETIQUETA_MOTIVO[medida.reason] ?? medida.reason}</p>
      )}
      {medida.driving_dimensions.length > 0 && (
        <p className="text-xs text-slate-500">
          Determinada por las dimensiones: {medida.driving_dimensions.join(", ")} (columna de nivel{" "}
          {medida.level_column === "low" ? "bajo" : medida.level_column === "medium" ? "medio" : "alto"}).
        </p>
      )}

      {detalle ? (
        <div className="space-y-3">
          <div>
            <p className="font-semibold text-slate-900">Requisitos base</p>
            {detalle.requirements_intro.map((texto) => (
              <p key={texto} className="mt-1 text-slate-700">
                {texto}
              </p>
            ))}
            <ul className="mt-1 space-y-1">
              {detalle.requirements.map((req) => (
                <li key={req.code} className="whitespace-pre-line text-slate-700">
                  <span className="font-mono text-xs text-slate-500">[{req.code}]</span> {req.text}
                </li>
              ))}
            </ul>
          </div>
          {detalle.reinforcements
            .filter((refuerzo) => exigidos.has(refuerzo.code))
            .map((refuerzo) => (
              <div key={refuerzo.code}>
                <p className="font-semibold text-slate-900">
                  Refuerzo {refuerzo.code}: {refuerzo.name}
                </p>
                <ul className="mt-1 space-y-1">
                  {refuerzo.items.map((item) => (
                    <li key={item.code} className="whitespace-pre-line text-slate-700">
                      <span className="font-mono text-xs text-slate-500">[{item.code}]</span> {item.text}
                    </li>
                  ))}
                </ul>
              </div>
            ))}
        </div>
      ) : (
        !error && <p className="text-slate-400">Cargando requisitos…</p>
      )}

      {medida.status === "excluded" && medida.exclusion && (
        <div className="rounded-md border border-amber-200 bg-amber-50 px-3 py-2">
          <p className="font-semibold text-amber-900">Exclusión justificada</p>
          <p className="mt-1 whitespace-pre-line text-amber-900">{medida.exclusion.justification}</p>
          {puedeGestionar && (
            <button
              type="button"
              disabled={trabajando}
              onClick={() => ejecutar(() => quitarExclusion(sistemaId, medida.code))}
              className="mt-2 rounded-md border border-amber-300 px-3 py-1.5 text-xs font-medium text-amber-900 hover:bg-amber-100"
            >
              Quitar exclusión
            </button>
          )}
        </div>
      )}

      {medida.status === "applicable" && puedeGestionar && (
        <div>
          <label htmlFor={`exclusion-${medida.code}`} className="block text-xs font-medium text-slate-700">
            Excluir esta medida (justificación obligatoria)
          </label>
          <textarea
            id={`exclusion-${medida.code}`}
            rows={2}
            value={justificacion}
            onChange={(e) => setJustificacion(e.target.value)}
            className="mt-1 w-full max-w-xl rounded-md border border-slate-300 px-3 py-2 text-sm"
          />
          <button
            type="button"
            disabled={trabajando || justificacion.trim().length < 10}
            onClick={() => ejecutar(() => excluirMedida(sistemaId, medida.code, justificacion.trim()).then(() => undefined))}
            className="mt-1 rounded-md border border-slate-300 px-3 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-100 disabled:opacity-50"
          >
            Excluir medida
          </button>
        </div>
      )}

      {error && <p className="rounded-md bg-red-50 px-3 py-2 text-red-700">{error}</p>}
    </div>
  );
}

export function EnsSystemDetailPage() {
  const { id } = useParams();
  const navigate = useNavigate();
  const { usuario } = useAuth();
  const [dda, setDda] = useState<Dda | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [filtroEstado, setFiltroEstado] = useState<EstadoMedida | "todas">("todas");
  const [filtroGrupo, setFiltroGrupo] = useState("todos");
  const [busqueda, setBusqueda] = useState("");
  const [abierta, setAbierta] = useState<string | null>(null);
  const [exportando, setExportando] = useState(false);

  const cargar = useCallback(async () => {
    if (!id) return;
    try {
      setDda(await obtenerDda(id));
    } catch (err) {
      setError(obtenerMensajeError(err));
    }
  }, [id]);

  useEffect(() => {
    cargar();
  }, [cargar]);

  const medidas = useMemo(() => {
    if (!dda) return [];
    const texto = busqueda.trim().toLowerCase();
    return dda.measures.filter(
      (m) =>
        (filtroEstado === "todas" || m.status === filtroEstado) &&
        (filtroGrupo === "todos" || m.group === filtroGrupo) &&
        (texto === "" || m.code.toLowerCase().includes(texto) || m.name.toLowerCase().includes(texto)),
    );
  }, [dda, filtroEstado, filtroGrupo, busqueda]);

  if (error && !dda) return <p className="rounded-md bg-red-50 px-3 py-2 text-sm text-red-700">{error}</p>;
  if (!dda || !id) return <p className="text-slate-400">Cargando…</p>;

  const sistema = dda.system;
  const resumen = dda.summary;
  const gestionar = puedeGestionarEns(usuario?.role);

  async function exportar() {
    setError(null);
    setExportando(true);
    try {
      await descargarDdaCsv(sistema.id, sistema.code);
    } catch (err) {
      setError(obtenerMensajeError(err));
    } finally {
      setExportando(false);
    }
  }

  async function importar() {
    setError(null);
    try {
      await importarMarcoEns();
      await cargar();
    } catch (err) {
      setError(obtenerMensajeError(err));
    }
  }

  async function eliminar() {
    if (!window.confirm(`¿Eliminar el sistema ${sistema.code}? Se perderán también sus exclusiones justificadas.`)) return;
    try {
      await eliminarSistema(sistema.id);
      navigate("/ens");
    } catch (err) {
      setError(obtenerMensajeError(err));
    }
  }

  return (
    <div>
      <Link to="/ens" className="text-sm text-slate-500 hover:text-slate-900">
        ← Volver a ENS
      </Link>
      <div className="mt-2 flex flex-wrap items-start justify-between gap-3">
        <div>
          <h1 className="text-2xl font-semibold text-slate-900">
            {sistema.code} · {sistema.name}
          </h1>
          <p className="mt-1 text-sm text-slate-500">Responsable: {sistema.owner}</p>
        </div>
        <div className="flex flex-wrap gap-2">
          <button
            type="button"
            disabled={exportando}
            onClick={exportar}
            className="rounded-md bg-slate-900 px-4 py-2 text-sm font-medium text-white hover:bg-slate-800 disabled:opacity-60"
          >
            {exportando ? "Exportando…" : "Exportar CSV"}
          </button>
          {puedeEscribir(usuario?.role) && (
            <Link to={`/ens/sistemas/${sistema.id}/editar`} className="rounded-md border border-slate-300 px-4 py-2 text-sm font-medium text-slate-700 hover:bg-slate-100">
              Editar
            </Link>
          )}
          {puedeEliminar(usuario?.role) && (
            <button type="button" onClick={eliminar} className="rounded-md border border-red-300 px-4 py-2 text-sm font-medium text-red-700 hover:bg-red-50">
              Eliminar
            </button>
          )}
        </div>
      </div>

      <div className="mt-4 flex flex-wrap items-center gap-x-6 gap-y-2 rounded-lg border border-slate-200 bg-white px-4 py-3 text-sm">
        <span className="flex items-center gap-2 text-slate-700">
          Categoría
          <Badge tono={TONO_CATEGORIA_ENS[dda.category]}>{ETIQUETAS_CATEGORIA_ENS[dda.category]}</Badge>
        </span>
        {DIMENSIONES_ENS.map((dimension) => {
          const nivel = sistema[dimension.campo];
          return (
            <span key={dimension.campo} className="text-slate-600" title={dimension.nombre}>
              <strong className="text-slate-900">{dimension.sigla}</strong>{" "}
              {nivel ? ETIQUETAS_NIVEL_ENS[nivel] : <span className="text-slate-400">no relevante</span>}
            </span>
          );
        })}
      </div>
      {sistema.categorization_justification && (
        <p className="mt-2 text-xs text-slate-500">Justificación de la categorización: {sistema.categorization_justification}</p>
      )}

      <div className="mt-4 grid grid-cols-2 gap-3 sm:grid-cols-4">
        <TarjetaResumen titulo="Medidas que aplican" valor={resumen.applicable} />
        <TarjetaResumen titulo="Excluidas (justificadas)" valor={resumen.excluded} tono="text-amber-700" />
        <TarjetaResumen titulo="No aplican" valor={resumen.not_applicable} tono="text-slate-500" />
        <TarjetaResumen titulo="Total del catálogo" valor={resumen.total_measures} />
      </div>

      {dda.framework_imported ? (
        <div className="mt-3 grid grid-cols-2 gap-3 sm:grid-cols-4">
          <TarjetaResumen titulo="Implementadas" valor={resumen.implemented} tono="text-emerald-700" />
          <TarjetaResumen titulo="Parcialmente" valor={resumen.partially_implemented} tono="text-amber-700" />
          <TarjetaResumen titulo="No implementadas" valor={resumen.not_implemented} tono="text-red-700" />
          <TarjetaResumen titulo="Sin control vinculado" valor={resumen.without_control} tono="text-slate-500" />
        </div>
      ) : (
        <div className="mt-3 rounded-md border border-slate-200 bg-white px-4 py-3 text-sm text-slate-600">
          Para ver el estado de implementación hay que importar el catálogo ENS como marco de cumplimiento y vincular
          controles a sus medidas (aparecerá también en Marcos de cumplimiento y en el Compliance Score).
          {gestionar && (
            <button type="button" onClick={importar} className="ml-2 font-medium text-slate-900 underline">
              Importar catálogo ENS
            </button>
          )}
        </div>
      )}
      {dda.framework_imported && (
        <p className="mt-2 text-xs text-slate-400">
          El estado de implementación se calcula con los controles de la organización vinculados a cada medida, no con
          controles específicos de este sistema.
        </p>
      )}

      {error && <p className="mt-4 rounded-md bg-red-50 px-3 py-2 text-sm text-red-700">{error}</p>}

      <div className="mt-6 flex flex-wrap gap-3">
        <input
          type="search"
          placeholder="Buscar por código o nombre"
          aria-label="Buscar medida"
          value={busqueda}
          onChange={(e) => setBusqueda(e.target.value)}
          className="w-64 rounded-md border border-slate-300 px-3 py-2 text-sm"
        />
        <select aria-label="Filtrar por estado" value={filtroEstado} onChange={(e) => setFiltroEstado(e.target.value as EstadoMedida | "todas")} className="rounded-md border border-slate-300 px-3 py-2 text-sm">
          <option value="todas">Todos los estados</option>
          <option value="applicable">Aplican</option>
          <option value="excluded">Excluidas</option>
          <option value="not_applicable">No aplican</option>
        </select>
        <select aria-label="Filtrar por grupo" value={filtroGrupo} onChange={(e) => setFiltroGrupo(e.target.value)} className="rounded-md border border-slate-300 px-3 py-2 text-sm">
          <option value="todos">Todos los grupos</option>
          {Object.entries(ETIQUETA_GRUPO).map(([codigo, etiqueta]) => (
            <option key={codigo} value={codigo}>
              {etiqueta}
            </option>
          ))}
        </select>
        <span className="self-center text-sm text-slate-500">{medidas.length} medidas</span>
      </div>

      <div className="mt-3 overflow-hidden rounded-lg border border-slate-200 bg-white">
        <table className="min-w-full divide-y divide-slate-200 text-sm">
          <thead className="bg-slate-50 text-left text-xs uppercase tracking-wide text-slate-500">
            <tr>
              <th className="px-4 py-3">Medida</th>
              <th className="px-4 py-3">Aplicabilidad</th>
              <th className="px-4 py-3">Refuerzos</th>
              <th className="px-4 py-3">Implementación</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-slate-100">
            {medidas.map((medida) => (
              <Fragment key={medida.code}>
                <tr
                  className="cursor-pointer hover:bg-slate-50"
                  onClick={() => setAbierta(abierta === medida.code ? null : medida.code)}
                >
                  <td className="px-4 py-2.5">
                    <span className="font-mono text-xs text-slate-500">{medida.code}</span>
                    <span className="ml-2 text-slate-800">{medida.name}</span>
                  </td>
                  <td className="px-4 py-2.5">
                    <Badge tono={TONO_ESTADO[medida.status]}>{ETIQUETA_ESTADO[medida.status]}</Badge>
                  </td>
                  <td className="px-4 py-2.5 text-xs text-slate-600">{textoRefuerzos(medida) || "—"}</td>
                  <td className="px-4 py-2.5">
                    {medida.coverage ? (
                      <Badge tono={TONO_COBERTURA[medida.coverage.status]}>{ETIQUETA_COBERTURA[medida.coverage.status]}</Badge>
                    ) : (
                      <span className="text-slate-300">—</span>
                    )}
                  </td>
                </tr>
                {abierta === medida.code && (
                  <tr>
                    <td colSpan={4} className="p-0">
                      <DetalleFila medida={medida} sistemaId={sistema.id} puedeGestionar={gestionar} alCambiar={cargar} />
                    </td>
                  </tr>
                )}
              </Fragment>
            ))}
          </tbody>
        </table>
      </div>
      <p className="mt-3 text-xs text-slate-400">
        Catálogo: Anexo II del Real Decreto 311/2022 (BOE-A-2022-7191). La selección de medidas es una ayuda para la
        Declaración de Aplicabilidad y no sustituye la evaluación según las guías CCN-STIC.
      </p>
    </div>
  );
}
