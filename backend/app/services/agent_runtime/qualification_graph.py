from typing import Annotated, TypedDict
from langgraph.graph import StateGraph, START, END
from langchain_groq import ChatGroq
from langchain_core.messages import BaseMessage, HumanMessage, AIMessage
from langgraph.graph.message import add_messages
from app.core.config import settings

# Define the state for the LangGraph
class QualificationState(TypedDict):
    messages: Annotated[list[BaseMessage], add_messages]
    lead_id: str
    budget_min: int | None
    budget_max: int | None
    configuration: str | None
    location: str | None
    disclosure_confirmed: bool

# Initialize the Groq LLM
# Note: You need to set ESTATE360_GROQ_API_KEY in your .env
llm = ChatGroq(
    model="llama3-8b-8192", # Or any other Groq model like mixtral-8x7b-32768
    temperature=0.3,
    api_key=settings.estate360_groq_api_key
)

def disclosure_node(state: QualificationState):
    """Hardcoded disclosure statement per Architecture Doc 5.2"""
    # If disclosure already delivered, skip
    if state.get("disclosure_confirmed"):
        return state
    
    disclosure_msg = AIMessage(
        content="Hello, I am an AI assistant representing Estate360. This call is being recorded for quality and training purposes. Are you looking to buy a property?"
    )
    return {"messages": [disclosure_msg], "disclosure_confirmed": True}

def qualify_node(state: QualificationState):
    """The main LLM conversation node for budget, configuration, and location."""
    # We pass the conversation history to the LLM to decide the next response
    # In a fully fleshed out version, this would be a structured prompt with Tool Binding
    response = llm.invoke(state["messages"])
    return {"messages": [response]}

def should_continue(state: QualificationState):
    """Determine if qualification is complete or needs more turns."""
    # Dummy logic: if we have 5 messages, we end it.
    if len(state["messages"]) > 5:
        return "end"
    return "continue"

# Build the LangGraph
workflow = StateGraph(QualificationState)

# Add nodes
workflow.add_node("disclosure", disclosure_node)
workflow.add_node("qualify", qualify_node)

# Set up edges
workflow.add_edge(START, "disclosure")
workflow.add_edge("disclosure", "qualify")

# Add conditional edges
workflow.add_conditional_edges(
    "qualify",
    should_continue,
    {
        "continue": "qualify",
        "end": END
    }
)

qualification_app = workflow.compile()
