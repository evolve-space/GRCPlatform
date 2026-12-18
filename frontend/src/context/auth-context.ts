import { createContext, useContext } from "react";
import type { CurrentUser } from "../types";

export type ResultadoInicioSesion = { mfaRequerido: false } | { mfaRequerido: true; mfaToken: string };

export interface AuthContextValue {
  usuario: CurrentUser | null;
  cargando: boolean;
  iniciarSesion: (email: string, password: string) => Promise<ResultadoInicioSesion>;
  verificarMfa: (mfaToken: string, segundoFactor: { code?: string; recovery_code?: string }) => Promise<void>;
  recargarUsuario: () => Promise<void>;
  cerrarSesion: () => void;
}

export const AuthContext = createContext<AuthContextValue | undefined>(undefined);

export function useAuth(): AuthContextValue {
  const context = useContext(AuthContext);
  if (!context) {
    throw new Error("useAuth debe usarse dentro de AuthProvider");
  }
  return context;
}
