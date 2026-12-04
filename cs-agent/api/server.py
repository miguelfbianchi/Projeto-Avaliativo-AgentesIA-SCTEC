import os
from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException
from langchain_core.messages import AIMessage, HumanMessage
from pydantic import BaseModel, Field

load_dotenv()

from agent.graph import MAX_ITERATIONS, build_cs_graph

app = FastAPI(
    title="SaaS B2B Agent API (LangChain + LangGraph)",
    description="API REST do Assistente Operacional de Atendimento SaaS B2B para consulta de assinaturas e inclusão de créditos.",
    version="1.0.0",
)

cs_graph = build_cs_graph()


class ExecucaoRequest(BaseModel):
    instrucao: str = Field (
        ...,
        min_length=3,
        examples = ["Consulte o saldo da Alpha Varejo e adicione 2000 créditos de API por bônus de fidelidade"],
        description="Solicitação operacional em linguagem natural enviada pelo analista."
    )

class DadosOperacionaisOut(BaseModel):
    empresa_id: int | None = None
    nome_fantasia: str | None = None
    cnpj: str | None = None
    assinatura_id: int | None = None
    plano_assinatura: str | None = None
    status_assinatura: str | None = None
    saldo_atual_api: int | None = None
    creditos_solicitados: int | None = None

class ExecucaoResponse(BaseModel):
    status_operacao: str
    parecer_agente: str
    violacao_regra: str | None = None
    dados_operacionais: DadosOperacionaisOut
    ferramentas_acionadas: list[str]
    iteracoes_executadas: int

@app.get("/health")
def health_check():
    return {
        "status": "ok",
        "modelo_llm": os.getenv("LLM_MODEL", "openai/gpt-oss-120b"),
        "cs_api_base": os.getenv("SAAS_B2B_API_BASE_URL", "http://localhost:8000"),
    }

@app.post("/agent/executar", response_model=ExecucaoResponse)
def executar_agente(payload: ExecucaoRequest):
    initial_state = {
        "messages": [HumanMessage(content=payload.instrucao)],
        "empresa_id": None,
        "nome_fantasia": None,
        "cnpj": None,
        "assinatura_id": None,
        "plano_assinatura": None,
        "status_assinatura": None,
        "saldo_atual_api": None,
        "creditos_solicitados": None,
        "violacao_regra": None,
        "status_operacao": "EM_PROCESSAMENTO",
        "iteracoes": 0,
    }

    try:
        final_state = cs_graph.invoke(
            initial_state,
            config={"recursion_limit": MAX_ITERATIONS * 3},
        )
    except Exception as exc:
        raise HTTPException(
            status_code=500,
            detail=f"Falha interna durante a execução do grafo LangGraph: {str(exc)}",
        )

    ferramentas = []
    parecer = ""
    for msg in final_state.get("messages", []):
        if isinstance(msg, AIMessage) and msg.tool_calls:
            for tc in msg.tool_calls:
                ferramentas.append(f"{tc['name']}({tc['args']})")

    for msg in reversed(final_state.get("messages", [])):
        if isinstance(msg, AIMessage) and msg.content:
            parecer = str(msg.content)
            break

    return ExecucaoResponse(
        status_operacao=final_state.get("status_operacao", "CONCLUIDO"),
        parecer_agente=parecer,
        violacao_regra=final_state.get("violacao_regra", None),
        dados_operacionais=DadosOperacionaisOut(
            empresa_id=final_state.get("empresa_id"),
            nome_fantasia=final_state.get("nome_fantasia"),
            cnpj=final_state.get("cnpj"),
            assinatura_id=final_state.get("assinatura_id"),
            plano_assinatura=final_state.get("plano_assinatura"),
            status_assinatura=final_state.get("status_assinatura"),
            saldo_atual_api=final_state.get("saldo_atual_api"),
            creditos_solicitados=final_state.get("creditos_solicitados"),
        ),
        ferramentas_acionadas=ferramentas,
        iteracoes_executadas=final_state.get("iteracoes", 0),
    )

