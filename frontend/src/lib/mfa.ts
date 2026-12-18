import { api } from "./api";

export interface EstadoMfa {
  enabled: boolean;
  recovery_codes_remaining: number;
}

export interface ConfiguracionMfa {
  secret: string;
  otpauth_uri: string;
}

export interface SegundoFactor {
  code?: string;
  recovery_code?: string;
}

export async function obtenerEstadoMfa(): Promise<EstadoMfa> {
  const respuesta = await api.get<EstadoMfa>("/api/v1/auth/mfa/status");
  return respuesta.data;
}

export async function iniciarConfiguracionMfa(password: string): Promise<ConfiguracionMfa> {
  const respuesta = await api.post<ConfiguracionMfa>("/api/v1/auth/mfa/setup", { password });
  return respuesta.data;
}

export async function activarMfa(code: string): Promise<string[]> {
  const respuesta = await api.post<{ recovery_codes: string[] }>("/api/v1/auth/mfa/enable", { code });
  return respuesta.data.recovery_codes;
}

// Desactivar el MFA revoca todas las sesiones: el servidor devuelve un token nuevo para esta.
export async function desactivarMfa(password: string, segundoFactor: SegundoFactor): Promise<string> {
  const respuesta = await api.post<{ access_token: string }>("/api/v1/auth/mfa/disable", { password, ...segundoFactor });
  return respuesta.data.access_token;
}

export async function cambiarContrasena(
  actual: string,
  nueva: string,
  segundoFactor?: SegundoFactor,
): Promise<string> {
  const respuesta = await api.post<{ access_token: string }>("/api/v1/auth/change-password", {
    current_password: actual,
    new_password: nueva,
    ...segundoFactor,
  });
  return respuesta.data.access_token;
}

export async function regenerarCodigosRecuperacion(code: string): Promise<string[]> {
  const respuesta = await api.post<{ recovery_codes: string[] }>("/api/v1/auth/mfa/recovery-codes", { code });
  return respuesta.data.recovery_codes;
}
