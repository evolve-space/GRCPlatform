import { useEffect, useState, type FormEvent } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { Badge } from "../../components/Badge";
import { obtenerMensajeError } from "../../lib/api";
import {
  DIMENSIONES_ENS,
  ETIQUETAS_CATEGORIA_ENS,
  ETIQUETAS_NIVEL_ENS,
  TONO_CATEGORIA_ENS,
  actualizarSistema,
  categoriaDerivada,
  crearSistema,
  obtenerSistema,
  type CampoNivel,
  type NivelEns,
  type NivelesEns,
} from "../../lib/ens";

const CLASE_INPUT =
  "mt-1 w-full rounded-md border border-slate-300 px-3 py-2 text-sm focus:border-slate-500 focus:outline-none focus:ring-1 focus:ring-slate-500";

const NIVELES_VACIOS: NivelesEns = {
  confidentiality_level: null,
  integrity_level: null,
  traceability_level: null,
  authenticity_level: null,
  availability_level: null,
};

export function EnsSystemFormPage({ modo }: { modo: "crear" | "editar" }) {
  const { id } = useParams();
  const navigate = useNavigate();
  const [codigo, setCodigo] = useState("");
  const [nombre, setNombre] = useState("");
  const [descripcion, setDescripcion] = useState("");
  const [responsable, setResponsable] = useState("");
  const [niveles, setNiveles] = useState<NivelesEns>(NIVELES_VACIOS);
  const [justificacion, setJustificacion] = useState("");
  const [fecha, setFecha] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [cargando, setCargando] = useState(modo === "editar");
  const [enviando, setEnviando] = useState(false);

  useEffect(() => {
    if (modo !== "editar" || !id) return;
    obtenerSistema(id)
      .then((s) => {
        setCodigo(s.code);
        setNombre(s.name);
        setDescripcion(s.description ?? "");
        setResponsable(s.owner);
        setNiveles({
          confidentiality_level: s.confidentiality_level,
          integrity_level: s.integrity_level,
          traceability_level: s.traceability_level,
          authenticity_level: s.authenticity_level,
          availability_level: s.availability_level,
        });
        setJustificacion(s.categorization_justification ?? "");
        setFecha(s.categorization_date ?? "");
      })
      .catch((err) => setError(obtenerMensajeError(err)))
      .finally(() => setCargando(false));
  }, [modo, id]);

  const categoria = categoriaDerivada(niveles);

  function cambiarNivel(campo: CampoNivel, valor: string) {
    setNiveles((actuales) => ({ ...actuales, [campo]: valor === "" ? null : (valor as NivelEns) }));
  }

  async function manejarEnvio(evento: FormEvent) {
    evento.preventDefault();
    setError(null);
    if (!categoria) {
      setError("Indica el nivel de al menos una dimensión de seguridad.");
      return;
    }
    setEnviando(true);
    try {
      const datos = {
        code: codigo.trim(),
        name: nombre.trim(),
        description: descripcion.trim() || null,
        owner: responsable.trim(),
        ...niveles,
        categorization_justification: justificacion.trim() || null,
        categorization_date: fecha || null,
      };
      const sistema = modo === "crear" ? await crearSistema(datos) : await actualizarSistema(id as string, datos);
      navigate(`/ens/sistemas/${sistema.id}`);
    } catch (err) {
      setError(obtenerMensajeError(err));
      setEnviando(false);
    }
  }

  if (cargando) return <p className="text-slate-400">Cargando…</p>;

  return (
    <div className="max-w-2xl">
      <Link to={modo === "editar" && id ? `/ens/sistemas/${id}` : "/ens"} className="text-sm text-slate-500 hover:text-slate-900">
        ← Volver
      </Link>
      <h1 className="mt-2 text-2xl font-semibold text-slate-900">
        {modo === "crear" ? "Nuevo sistema de información" : "Editar sistema de información"}
      </h1>

      <form onSubmit={manejarEnvio} className="mt-6 space-y-5">
        <div className="grid grid-cols-1 gap-4 sm:grid-cols-3">
          <div>
            <label htmlFor="codigo" className="block text-sm font-medium text-slate-700">
              Código
            </label>
            <input id="codigo" required maxLength={50} value={codigo} onChange={(e) => setCodigo(e.target.value)} className={CLASE_INPUT} placeholder="SIS-001" />
          </div>
          <div className="sm:col-span-2">
            <label htmlFor="nombre" className="block text-sm font-medium text-slate-700">
              Nombre
            </label>
            <input id="nombre" required maxLength={255} value={nombre} onChange={(e) => setNombre(e.target.value)} className={CLASE_INPUT} />
          </div>
        </div>
        <div>
          <label htmlFor="responsable" className="block text-sm font-medium text-slate-700">
            Responsable del sistema
          </label>
          <input id="responsable" required maxLength={255} value={responsable} onChange={(e) => setResponsable(e.target.value)} className={CLASE_INPUT} />
        </div>
        <div>
          <label htmlFor="descripcion" className="block text-sm font-medium text-slate-700">
            Descripción
          </label>
          <textarea id="descripcion" rows={3} value={descripcion} onChange={(e) => setDescripcion(e.target.value)} className={CLASE_INPUT} />
        </div>

        <fieldset className="rounded-lg border border-slate-200 bg-white p-4">
          <legend className="px-1 text-sm font-semibold text-slate-900">Categorización (Anexo I)</legend>
          <p className="text-xs text-slate-500">
            Nivel de seguridad requerido en cada dimensión. Deja «No relevante» las dimensiones que no afecten al
            sistema. La categoría es la del nivel más alto.
          </p>
          <div className="mt-3 grid grid-cols-1 gap-3 sm:grid-cols-2">
            {DIMENSIONES_ENS.map((dimension) => (
              <div key={dimension.campo}>
                <label htmlFor={dimension.campo} className="block text-sm font-medium text-slate-700">
                  {dimension.nombre} [{dimension.sigla}]
                </label>
                <select
                  id={dimension.campo}
                  value={niveles[dimension.campo] ?? ""}
                  onChange={(e) => cambiarNivel(dimension.campo, e.target.value)}
                  className={CLASE_INPUT}
                >
                  <option value="">No relevante</option>
                  {(Object.keys(ETIQUETAS_NIVEL_ENS) as NivelEns[]).map((nivel) => (
                    <option key={nivel} value={nivel}>
                      {ETIQUETAS_NIVEL_ENS[nivel]}
                    </option>
                  ))}
                </select>
              </div>
            ))}
          </div>
          <p className="mt-4 text-sm text-slate-700">
            Categoría resultante:{" "}
            {categoria ? (
              <Badge tono={TONO_CATEGORIA_ENS[categoria]}>{ETIQUETAS_CATEGORIA_ENS[categoria]}</Badge>
            ) : (
              <span className="text-slate-400">sin determinar</span>
            )}
          </p>
        </fieldset>

        <div className="grid grid-cols-1 gap-4 sm:grid-cols-3">
          <div className="sm:col-span-2">
            <label htmlFor="justificacion" className="block text-sm font-medium text-slate-700">
              Justificación de la categorización
            </label>
            <textarea id="justificacion" rows={3} value={justificacion} onChange={(e) => setJustificacion(e.target.value)} className={CLASE_INPUT} />
          </div>
          <div>
            <label htmlFor="fecha" className="block text-sm font-medium text-slate-700">
              Fecha de categorización
            </label>
            <input id="fecha" type="date" value={fecha} onChange={(e) => setFecha(e.target.value)} className={CLASE_INPUT} />
          </div>
        </div>

        {error && <p className="rounded-md bg-red-50 px-3 py-2 text-sm text-red-700">{error}</p>}

        <button
          type="submit"
          disabled={enviando}
          className="rounded-md bg-slate-900 px-4 py-2 text-sm font-medium text-white hover:bg-slate-800 disabled:opacity-60"
        >
          {enviando ? "Guardando…" : "Guardar"}
        </button>
      </form>
    </div>
  );
}
