from agent.graph import build_cs_graph

cs_graph = build_cs_graph()

# Gera os bytes da imagem PNG usando a API pública mermaid.ink
png_bytes = cs_graph.get_graph().draw_mermaid_png()

with open("grafo_cs.png", "wb") as f:
    f.write(png_bytes)

print("Diagrama salvo com sucesso em grafo_cs.png")
