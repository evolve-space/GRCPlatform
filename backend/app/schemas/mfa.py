from pydantic import BaseModel, Field, model_validator


class MfaChallenge(BaseModel):
    """Respuesta de ``/auth/login`` cuando el usuario tiene MFA activado: aún
    no hay token de acceso, solo un token intermedio de corta duración."""

    mfa_required: bool = True
    mfa_token: str


class _SegundoFactor(BaseModel):
    """Un código TOTP o un código de recuperación (exactamente uno de los dos)."""

    code: str | None = Field(default=None, max_length=16)
    recovery_code: str | None = Field(default=None, max_length=32)

    @model_validator(mode="after")
    def _exactamente_uno(self):
        if bool(self.code) == bool(self.recovery_code):
            raise ValueError("Indica un código de verificación o un código de recuperación, pero no ambos.")
        return self


class MfaVerifyRequest(_SegundoFactor):
    mfa_token: str = Field(min_length=1, max_length=2048)


class MfaStatus(BaseModel):
    enabled: bool
    recovery_codes_remaining: int


class MfaSetupRequest(BaseModel):
    """Reautenticación: sin la contraseña actual una sesión robada podría
    registrar un autenticador del atacante."""

    password: str = Field(min_length=1, max_length=128)


class MfaSetupResponse(BaseModel):
    secret: str
    otpauth_uri: str


class MfaEnableRequest(BaseModel):
    code: str = Field(min_length=6, max_length=16)


class MfaRecoveryCodes(BaseModel):
    recovery_codes: list[str]


class MfaDisableRequest(_SegundoFactor):
    password: str = Field(min_length=1, max_length=128)


class MfaRegenerateRequest(BaseModel):
    code: str = Field(min_length=6, max_length=16)


class MfaStepUpRequest(BaseModel):
    code: str = Field(min_length=6, max_length=16)


class MfaStepUpResponse(BaseModel):
    step_up_token: str
    expires_in: int


class MfaAdminResetRequest(BaseModel):
    reason: str = Field(min_length=10, max_length=500)
    step_up_token: str | None = Field(default=None, max_length=2048)


class ChangePasswordRequest(BaseModel):
    current_password: str = Field(min_length=1, max_length=128)
    new_password: str = Field(min_length=8, max_length=128)
    code: str | None = Field(default=None, max_length=16)
    recovery_code: str | None = Field(default=None, max_length=32)
