"""Schemas dos pedidos de acesso."""

from pydantic import BaseModel, Field

# Tipos "crus" com teto largo: a validação com mensagem em português é feita na
# rota, para o `detail` do 422 ser um texto que a tela mostra direto.


class AccessRequestIn(BaseModel):
    name: str = Field(max_length=1000)
    email: str = Field(max_length=1000)
    ig_username: str = Field(max_length=1000)
    message: str | None = Field(default=None, max_length=5000)
