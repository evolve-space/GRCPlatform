import { api } from "./api";
import type { Tono } from "./labels";

export type NivelEns = "low" | "medium" | "high";
export type CategoriaEns = "basic" | "medium" | "high";

export type CampoNivel =
  | "confidentiality_level"
  | "integrity_level"
  | "traceability_level"
  | "authenticity_level"
  | "availability_level";

// Orden y siglas del Anexo I del RD 311/2022.
export const DIMENSIONES_ENS: { campo: CampoNivel; sigla: string; nombre: string }[] = [
  { campo: "confidentiality_level", sigla: "C", nombre: "Confidencialidad" },
  { campo: "integrity_level", sigla: "I", nombre: "Integridad" },
  { campo: "traceability_level", sigla: "T", nombre: "Trazabilidad" },
  { campo: "authenticity_level", sigla: "A", nombre: "Autenticidad" },
  { campo: "availability_level", sigla: "D", nombre: "Disponibilidad" },
];

export const ETIQUETAS_NIVEL_ENS: Record<NivelEns, string> = { low: "Bajo", medium: "Medio", high: "Alto" };
export const ETIQUETAS_CATEGORIA_ENS: Record<CategoriaEns, string> = {
  basic: "Básica",
  medium: "Media",
  high: "Alta",
};
export const TONO_CATEGORIA_ENS: Record<CategoriaEns, Tono> = { basic: "verde", medium: "ambar", high: "rojo" };

export type NivelesEns = Record<CampoNivel, NivelEns | null>;

const ORDEN: Record<NivelEns, number> = { low: 1, medium: 2, high: 3 };
const CATEGORIA_DE_NIVEL: Record<NivelEns, CategoriaEns> = { low: "basic", medium: "medium", high: "high" };

// Solo para la vista previa del formulario: el servidor deriva siempre la categoría real.
export function categoriaDerivada(niveles: NivelesEns): CategoriaEns | null {
  const valorados = Object.values(niveles).filter((n): n is NivelEns => n !== null);
  if (valorados.length === 0) return null;
  return CATEGORIA_DE_NIVEL[valorados.reduce((a, b) => (ORDEN[b] > ORDEN[a] ? b : a))];
}

export interface SistemaInformacion extends NivelesEns {
  id: string;
  organization_id: string;
  code: string;
  name: string;
  description: string | null;
  owner: string;
  category: CategoriaEns | null;
  categorization_justification: string | null;
  categorization_date: string | null;
  created_at: string;
  updated_at: string;
}

export interface SistemaInput extends NivelesEns {
  code: string;
  name: string;
  description: string | null;
  owner: string;
  categorization_justification: string | null;
  categorization_date: string | null;
}

export type EstadoMedida = "applicable" | "excluded" | "not_applicable";
export type EstadoCobertura = "implemented" | "partially_implemented" | "not_implemented" | "without_control";

export interface Exclusion {
  measure_code: string;
  justification: string;
  created_by_id: string | null;
  created_at: string;
}

export interface MedidaDda {
  code: string;
  name: string;
  group: string;
  subgroup: string;
  applies_by: string;
  dimensions: string[];
  status: EstadoMedida;
  reason: string | null;
  level_column: string | null;
  reinforcements: string[];
  reinforcement_choices: string[][];
  driving_dimensions: string[];
  exclusion: Exclusion | null;
  coverage: { controls: number; status: EstadoCobertura } | null;
}

export interface ResumenDda {
  total_measures: number;
  applicable: number;
  excluded: number;
  not_applicable: number;
  with_controls: number;
  implemented: number;
  partially_implemented: number;
  not_implemented: number;
  without_control: number;
}

export interface Dda {
  system: SistemaInformacion;
  category: CategoriaEns;
  framework_imported: boolean;
  generated_at: string;
  summary: ResumenDda;
  measures: MedidaDda[];
}

export interface DetalleMedida {
  code: string;
  name: string;
  requirements_intro: string[];
  requirements: { code: string; text: string }[];
  reinforcements: { code: string; name: string; intro: string[]; items: { code: string; text: string }[] }[];
}

export interface ResultadoImportacion {
  framework_id: string;
  framework_created: boolean;
  requirements_created: number;
  requirements_existing: number;
}

const BASE = "/api/v1/ens";

export async function listarSistemas(): Promise<SistemaInformacion[]> {
  return (await api.get<SistemaInformacion[]>(`${BASE}/systems`)).data;
}

export async function obtenerSistema(id: string): Promise<SistemaInformacion> {
  return (await api.get<SistemaInformacion>(`${BASE}/systems/${id}`)).data;
}

export async function crearSistema(datos: SistemaInput): Promise<SistemaInformacion> {
  return (await api.post<SistemaInformacion>(`${BASE}/systems`, datos)).data;
}

export async function actualizarSistema(id: string, datos: Partial<SistemaInput>): Promise<SistemaInformacion> {
  return (await api.patch<SistemaInformacion>(`${BASE}/systems/${id}`, datos)).data;
}

export async function eliminarSistema(id: string): Promise<void> {
  await api.delete(`${BASE}/systems/${id}`);
}

export async function obtenerDda(id: string): Promise<Dda> {
  return (await api.get<Dda>(`${BASE}/systems/${id}/applicability`)).data;
}

export async function excluirMedida(sistemaId: string, codigo: string, justificacion: string): Promise<Exclusion> {
  return (await api.put<Exclusion>(`${BASE}/systems/${sistemaId}/exclusions/${codigo}`, { justification: justificacion }))
    .data;
}

export async function quitarExclusion(sistemaId: string, codigo: string): Promise<void> {
  await api.delete(`${BASE}/systems/${sistemaId}/exclusions/${codigo}`);
}

export async function obtenerMedida(codigo: string): Promise<DetalleMedida> {
  return (await api.get<DetalleMedida>(`${BASE}/catalog/${codigo}`)).data;
}

export async function importarMarcoEns(): Promise<ResultadoImportacion> {
  return (await api.post<ResultadoImportacion>(`${BASE}/framework/import`)).data;
}

export async function descargarDdaCsv(sistemaId: string, codigoSistema: string): Promise<void> {
  const respuesta = await api.get<Blob>(`${BASE}/systems/${sistemaId}/applicability.csv`, { responseType: "blob" });
  const url = URL.createObjectURL(respuesta.data);
  const enlace = document.createElement("a");
  enlace.href = url;
  enlace.download = `declaracion-aplicabilidad-${codigoSistema}.csv`;
  enlace.click();
  URL.revokeObjectURL(url);
}
