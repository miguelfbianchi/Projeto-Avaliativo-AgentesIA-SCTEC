import os
import httpx
from langchain_core.tools import tool
from pydantic import BaseModel, Field

SAAS_B2B_API_URL = os.getenv("SOLAR_API_BASE_URL", "http://localhost:8000")
LIMITE_MAXIMO_CREDITOS_API = 3000

class BuscarClienteInput(BaseModel):
    nome: str = Field(..., min_length=2, description="Nome fantasia ou termo de busca do cliente.")

def _format_http_error(exc: Exception) -> str:
    if isinstance(exc, httpx.HTTPStatusError):
        status = exc.response.status_code
        detail = exc.response.text
        if status == 404:
            return f"Erro HTTP 404 (Não Encontrado): Recurso inexistente na API SaaS B2B. Detalhe: {detail}"
        if status == 422:
            return f"Erro HTTP 422 (Dados Inválidos): Parâmetros rejeitados pelo contrato da API. Detalhe: {detail}"
        return f"Erro HTTP {status} na API Solar: {detail}"
    if isinstance(exc, httpx.TimeoutException):
        return "Erro de Timeout: A API SaaS B2B excedeu o tempo limite de resposta (10s)."
    return f"Erro de conexão com a API SaaS B2B: {str(exc)}"

@tool(args_schema=BuscarClienteInput)
def buscar_cliente(nome: str) -> str:
    """Busca clientes cadastrados pelo nome fantasia (GET /empresas?nome=...) para obter ID do cliente e CNPJ."""
    try:
        with httpx.Client(base_url=SAAS_B2B_API_URL, timeout=10.0) as client:
            response = client.get("/empresas", params={"nome_fantasia": nome.strip()})
            response.raise_for_status()
            clientes = response.json()
            if not clientes:
                return f"RESULTADO_VAZIO: Nenhum cliente encontrado para '{nome}'."
            return f"CLIENTES_ENCONTRADOS: {clientes}"
    except Exception as exc:
        return _format_http_error(exc)

class ConsultarAssinaturaInput(BaseModel):
    cooperado_id: int = Field(..., gt=0, description="ID numérico positivo do cooperado.")

@tool(args_schema=ConsultarAssinaturaInput)
def consultar_assinatura(empresa_id: int) -> str:
    """Consulta o plano de assinatura de créditos de API vigente do clienteo (GET /assinaturas/{empresa_id}),
    retornando assinatura_id, plano, status e saldo_creditos_api."""
    try:
        with httpx.Client(base_url=SAAS_B2B_API_URL, timeout=10.0) as client:
            response = client.get(f"/assinaturas/{empresa_id}")
            response.raise_for_status()
            return f"ASSINATURAS_ENCONTRADAS: {response.json()}"
    except Exception as exc:
        return _format_http_error(exc)

class IncluirCreditosInput(BaseModel):
    assinatura_id: int = Field(..., gt=0, description="ID numérico positivo do contrato de assinatura de uso da API.")
    creditos_api: int = Field(
        ...,
        gt=0,
        le=LIMITE_MAXIMO_CREDITOS_API,
        description="Quantidade positiva de créditos para uso da API (máximo permitido: 3000 unidades por operação).",
    )
    motivo: str = Field(..., min_length=5, description="Motivo operacional da concessão de créditos.")

@tool(args_schema=IncluirCreditosInput)
def incluir_creditos_api(assinatura_id: int, creditos_api: int, motivo: str) -> str:
    """Inclui créditos extras para uso da API em uma assinatura ativa (POST /assinaturas/{assinatura_id}/creditos). Limite máximo: 3000 unidades."""
    if creditos_api <= 0:
        return "VALIDACAO_RECUSADA: A quantidade de créditos deve ser estritamente maior que zero."
    if creditos_api > LIMITE_MAXIMO_CREDITOS_API:
        return (
            f"VALIDACAO_RECUSADA: A quantidade solicitada ({creditos_api} unidades) excede o teto operacional "
            f"de {LIMITE_MAXIMO_CREDITOS_API} unidades por operação."
        )

    try:
        with httpx.Client(base_url=SAAS_B2B_API_URL, timeout=10.0) as client:
            response = client.post(
                f"/assinaturas/{assinatura_id}/creditos",
                json={"creditos_api": creditos_api, "motivo": motivo.strip()},
            )
            response.raise_for_status()
            return f"CREDITOS_INCLUIDOS_SUCESSO: {response.json()}"
    except Exception as exc:
        return _format_http_error(exc)

SAAS_B2B_TOOLS = [
    buscar_cliente,
    consultar_assinatura,
    incluir_creditos_api
]