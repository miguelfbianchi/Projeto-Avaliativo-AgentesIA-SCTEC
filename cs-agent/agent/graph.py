import ast
import os
from typing import Literal
from langchain_core.messages import AIMessage, SystemMessage, ToolMessage
from langchain_groq import ChatGroq
from langgraph.graph import END, START, StateGraph
from langgraph.prebuilt import ToolNode

from agent.prompts import SYSTEM_PROMPT
from agent.state import CSAgentState
from agent.tools import LIMITE_MAXIMO_CREDITOS_API, SAAS_B2B_TOOLS

MAX_ITERATIONS = int(os.getenv("AGENT_MAX_ITERATIONS", "10"))

def _get_llm():
    model_name = os.getenv("LLM_MODEL", "openai/gpt-oss-120b")
    llm = ChatGroq(model=model_name, temperature=0)
    return llm.bind_tools(SAAS_B2B_TOOLS)


def reasoning_node(state: CSAgentState) -> dict:
    """Nó de raciocínio e planejamento ReAct com controle explícito de iterações."""
    iteracao_atual = state.get("iteracoes", 0) + 1
    if iteracao_atual > MAX_ITERATIONS:
        return {
            "iteracoes": iteracao_atual,
            "status_operacao": "LIMITE_ITERACOES_EXCEDIDO",
            "messages": [
                AIMessage(
                    content=(
                        f"Execução encerrada por segurança após atingir o limite máximo de {MAX_ITERATIONS} iterações."
                        "Verifique a disponibilidade da API Saas B2B ou reformule a solicitação."
                    )
                )
            ],
        }

    llm = _get_llm()
    messages = [SystemMessage(content=SYSTEM_PROMPT)] + state["messages"]
    response = llm.invoke(messages)
    return {"messages": [response], "iteracoes": iteracao_atual}

def rule_validation_node(state: CSAgentState) -> dict:
    """
    Nó intermediário de validação:
    1. Sincroniza os dados estruturados retornados pelas tools anteriores no State.
    2. Bloqueia qualquer tentativa de chamada a `add_api_credits` se o contrato não estiver ATIVO
       ou se os créditos ultrapassarem 3000 unidades / forem inválidos.
    """
    updates: dict = {"violacao_regra": None}

    # 1. Extrai dados operacionais das observações (ToolMessages) já executadas
    for msg in state["messages"]:
        if not isinstance(msg, ToolMessage):
            continue
        text = str(msg.content)
        if text.startswith("CLIENTES_ENCONTRADOS:"):
            try:
                lista = ast.literal_eval(text.split(":", 1)[1].strip())
                if len(lista) == 1:
                    updates["empresa_id"] = lista[0]["id"]
                    updates["nome_fantasia"] = lista[0]["nome_fantasia"]
                    updates["cnpj"] = lista[0]["cnpj"]
            except Exception:
                pass
        elif text.startswith("ASSINATURAS_ENCONTRADAS:"):  
            try:  
                assinaturas = ast.literal_eval(text.split(":", 1)[1].strip())
                if assinaturas:
                    a = assinaturas[0]
                    updates["assinatura_id"] = a["id"]
                    updates["plano_assinatura"] = a["plano"]
                    updates["status_assinatura"] = a["status"]
                    updates["saldo_atual_api"] = a["saldo_creditos_api"]
            except Exception:
                pass
        elif text.startswith("CREDITOS_INCLUIDOS_SUCESSO:"):
            try:
                c = ast.literal_eval(text.split(":", 1)[1].strip())
                updates["saldo_atual_api"] = c["saldo_creditos_api"]
                updates["status_operacao"] = "CREDITOS_INCLUIDOS"
            except Exception as e:
                pass

    status_assinatura_atual = updates.get("status_assinatura", state.get("status_assinatura"))

    # 2. Valida argumentos da chamada de ferramenta solicitada pelo LLM
    last_message = state["messages"][-1]
    if isinstance(last_message, AIMessage) and last_message.tool_calls:
        bloqueios: list[ToolMessage] = []
        motivo_bloqueio = None

        for tc in last_message.tool_calls:
            if tc["name"] == "add_api_credits":
                args = tc["args"]
                qtd = int(args.get("creditos_api", 0))
                updates["creditos_solicitados"] = qtd

                if qtd <= 0 or qtd > LIMITE_MAXIMO_CREDITOS_API:
                    motivo_bloqueio = (
                        f"Quantidade solicitada ({qtd} unidades) fora da faixa permitida (1 a {LIMITE_MAXIMO_CREDITOS_API})."
                    )
                elif status_assinatura_atual and status_assinatura_atual.upper() != "ATIVA":
                    motivo_bloqueio = (
                        f"A assinatura encontra-se com status '{status_assinatura_atual}'. Apenas assinaturas ATIVAS podem receber créditos."
                    )

            if motivo_bloqueio:
                bloqueios.append(
                    ToolMessage(
                        tool_call_id=tc["id"],
                        name=tc["name"],
                        content=f"BLOQUEIO_REGRA_NEGOCIO: {motivo_bloqueio} Não prossiga com a inclusão.",
                    )
                )

        if bloqueios:
            updates["violacao_regra"] = motivo_bloqueio
            updates["status_operacao"] = "RECUSADO_REGRA_NEGOCIO"
            updates["messages"] = bloqueios

    return updates


tool_execution_node = ToolNode(SAAS_B2B_TOOLS)

# Nó final de consolidação do status da execução antes do encerramento
def final_response_node(state: CSAgentState) -> dict:
    """Consolida o status final da execução antes do encerramento (END)."""
    status_atual = state.get("status_operacao", "CONCLUIDO")
    if status_atual == "EM_PROCESSAMENTO":
        if state.get("violacao_regra"):
            status_atual = "RECUSADO_REGRA_NEGOCIO"
        else:
            status_atual = "CONCLUIDO_CONSULTA_OU_RECUSA_ESCOPO"
    return {"status_operacao": status_atual}

# Funções de roteamento entre os nós do grafo
def route_after_reasoning(state: CSAgentState) -> Literal["validate_rules", "final_response"]:
    if state.get("iteracoes", 0) > MAX_ITERATIONS:
        return "final_response"
    last_message = state["messages"][-1]
    if isinstance(last_message, AIMessage) and last_message.tool_calls:
        return "validate_rules"
    return "final_response"

# Função de roteamento após a validação de regras de negócio
def route_after_validation(state: CSAgentState) -> Literal["reasoning", "execute_tools"]:
     # Se houve violação de regra OU se acabou de voltar da execução de uma tool (ToolMessage), vai para o reasoning
    if state.get("violacao_regra") or isinstance(state["messages"][-1], ToolMessage):
    #if state.get("violacao_regra"):
        return "reasoning"
    return "execute_tools"

def build_cs_graph():
    workflow = StateGraph(CSAgentState)

    workflow.add_node("reasoning", reasoning_node)
    workflow.add_node("validate_rules", rule_validation_node)
    workflow.add_node("execute_tools", tool_execution_node)
    workflow.add_node("final_response", final_response_node)

    workflow.add_edge(START, "reasoning")
    workflow.add_conditional_edges(
        "reasoning",
        route_after_reasoning,
        {
            "validate_rules":"validate_rules",
            "final_response":"final_response",
        },
    )
    workflow.add_conditional_edges(
        "validate_rules",
        route_after_validation,
        {
            "reasoning":"reasoning",
            "execute_tools":"execute_tools",
        },
    )
    #workflow.add_edge("execute_tools", "reasoning")
    workflow.add_edge("execute_tools", "validate_rules")
    workflow.add_edge("final_response", END)

    return workflow.compile()
