from agent import build_graph

if __name__ == "__main__":
    graph = build_graph()
    final = graph.invoke({"topic": "BlockChain", "attempts": 0})
    print("\nRESULT:", final["result"])