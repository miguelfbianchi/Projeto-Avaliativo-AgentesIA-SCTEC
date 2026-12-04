from typing import Annotated, Optional
from typing_extensions import TypedDict
from langchain_core.messages import AnyMessage
from langgraph.graph.message import add_messages

class CSAgentState(TypedDict):
    # Histórico conversacional do LangGraph
    messages: Annotated[list[AnyMessage], add_messages]

    # Dados operacionais extraídos durante a execução 
    empresa_id: Optional[int]
    nome_fantasia: Optional[str]
    cnpj: Optional[str]
    assinatura_id: Optional[int]
    plano_assinatura: Optional[str]
    status_assinatura: Optional[str]
    saldo_atual_api: Optional[int]
    creditos_solicitados: Optional[int]

    # Controle de validação, desfecho e iterações
    violacao_regra: Optional[str]
    status_operacao: str
    iteracoes: int