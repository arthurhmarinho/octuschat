"""Schemas dos pedidos de acesso."""

from datetime import datetime

from pydantic import BaseModel, Field

# Tipos "crus" com teto largo: a validação com mensagem em português é feita na
# rota, para o `detail` do 422 ser um texto que a tela mostra direto.


class AccessRequestIn(BaseModel):
    name: str = Field(max_length=1000)
    email: str = Field(max_length=1000)
    ig_username: str = Field(max_length=1000)
    message: str | None = Field(default=None, max_length=5000)


# ── Administração ───────────────────────────────────────────


class AccessRequestRead(BaseModel):
    id: int
    name: str
    email: str
    ig_username: str
    message: str | None
    status: str
    # Andamento calculado (ver services.access_requests.request_stage).
    stage: str
    created_at: datetime
    decided_at: datetime | None
    admin_note: str | None
    invite_id: int | None
    invite_expires_at: datetime | None
    meta_tester_added: bool
    has_account: bool
    user_id: int | None
    # @ conectado do usuário (None se ainda não conectou).
    instagram_connected: str | None


class AccessRequestApproved(BaseModel):
    request: AccessRequestRead
    # Só aparece nesta resposta: no banco fica o hash.
    token: str


class RejectIn(BaseModel):
    note: str | None = Field(default=None, max_length=5000)


class NoteIn(BaseModel):
    admin_note: str | None = Field(default=None, max_length=5000)


class AdminSummary(BaseModel):
    pending_requests: int
    approved_waiting_meta: int
    waiting_signup: int
    users_total: int
    users_without_instagram: int
    accounts_needing_reconnect: int
    config_problems: list[str]
    # True com 200 ou mais pedidos pendentes: o formulário público fecha.
    requests_closed: bool
    # Não é segredo (vai na URL do OAuth). None se não tiver cara de ID.
    meta_app_id: str | None
