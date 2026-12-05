import os
import kuzu
from pathlib import Path
from typing import List
from pydantic import BaseModel, Field
from dotenv import load_dotenv

from langchain_chroma import Chroma
from langchain_huggingface import HuggingFaceEmbeddings
from langchain_openai import ChatOpenAI
from langchain_core.prompts import ChatPromptTemplate

from langchain_google_genai import ChatGoogleGenerativeAI
# ---------------------------------------------------------------------------
# 1. Environment & Paths Configuration
# ---------------------------------------------------------------------------
PROJECT_ROOT = Path(__file__).resolve().parents[2]
ENV_PATH = PROJECT_ROOT / ".env"
load_dotenv(dotenv_path=ENV_PATH)

VECTOR_STORE_DIR = str(PROJECT_ROOT / "data" / "vector_store")
# Change from directory to a specific Kùzu database file
GRAPH_STORE_DIR = PROJECT_ROOT / "data" / "graph_store"
GRAPH_DB_FILE = str(GRAPH_STORE_DIR / "esg_graph.kuzu")

# Ensure parent directory exists (not the file itself)
os.makedirs(GRAPH_STORE_DIR, exist_ok=True)


# ---------------------------------------------------------------------------
# 2. Pydantic Extraction Schemas
# ---------------------------------------------------------------------------
class Entity(BaseModel):
    id: str = Field(
        description="Unique identifier or normalized name of the entity (e.g., 'Apple', 'Scope 3 Emissions', '2030 Net Zero Target')."
    )
    category: str = Field(
        description="Type of entity. Must be one of: 'COMPANY', 'METRIC', 'TARGET', 'REGULATION', or 'FACILITY'."
    )

class Relationship(BaseModel):
    source_id: str = Field(description="The source entity ID.")
    target_id: str = Field(description="The target entity ID.")
    relation_type: str = Field(
        description="Type of relationship. Must be one of: 'HAS_TARGET', 'REPORTS_METRIC', 'EXCLUDES', 'CONTRADICTS', or 'GOVERNED_BY'."
    )
    evidence: str = Field(description="Short sentence or statement supporting this relationship.")

class ExtractedKnowledgeGraph(BaseModel):
    entities: List[Entity] = Field(description="List of extracted ESG entities.")
    relationships: List[Relationship] = Field(description="List of extracted structural relationships between entities.")


# ---------------------------------------------------------------------------
# 3. Kùzu Schema Setup
# ---------------------------------------------------------------------------
def init_kuzu_schema(conn: kuzu.Connection):
    """Creates Node and Relationship tables in KùzuDB if they don't exist."""
    print("Initializing Kùzu Graph Schema...")
    
    # 1. Entity Node Table
    try:
        conn.execute("""
            CREATE NODE TABLE ESGEntity (
                id STRING,
                category STRING,
                PRIMARY KEY (id)
            )
        """)
        print("  ✓ Created NODE TABLE: ESGEntity")
    except Exception:
        # Schema already exists
        pass

    # 2. Structural Relationship Table
    try:
        conn.execute("""
            CREATE REL TABLE ESGRelation (
                FROM ESGEntity TO ESGEntity,
                rel_type STRING,
                evidence STRING
            )
        """)
        print("  ✓ Created REL TABLE: ESGRelation")
    except Exception:
        pass


# ---------------------------------------------------------------------------
# 4. Kùzu Ingestion Engine
# ---------------------------------------------------------------------------
def ingest_graph_to_kuzu(conn: kuzu.Connection, graph_data: ExtractedKnowledgeGraph):
    """Inserts nodes and edges safely into Kùzu DB using Cypher queries."""
    
    # Track inserted entities to prevent primary key duplicates in the batch
    inserted_nodes = set()

    # Step A: Insert Entities (Nodes)
    for ent in graph_data.entities:
        clean_id = ent.id.strip().replace("'", "\\'")
        clean_cat = ent.category.strip().upper()
        
        if not clean_id or clean_id in inserted_nodes:
            continue

        # Check if entity already exists in DB before inserting
        check_res = conn.execute(f"MATCH (e:ESGEntity) WHERE e.id = '{clean_id}' RETURN e.id")
        if not check_res.has_next():
            query = f"CREATE (:ESGEntity {{id: '{clean_id}', category: '{clean_cat}'}})"
            conn.execute(query)
            inserted_nodes.add(clean_id)

    # Step B: Insert Relationships (Edges)
    for rel in graph_data.relationships:
        src = rel.source_id.strip().replace("'", "\\'")
        tgt = rel.target_id.strip().replace("'", "\\'")
        r_type = rel.relation_type.strip().upper()
        evid = rel.evidence.strip().replace("'", "\\'")

        if not src or not tgt:
            continue

        # Ensure both endpoints exist before attaching a relationship
        src_check = conn.execute(f"MATCH (e:ESGEntity) WHERE e.id = '{src}' RETURN e.id")
        tgt_check = conn.execute(f"MATCH (e:ESGEntity) WHERE e.id = '{tgt}' RETURN e.id")

        if src_check.has_next() and tgt_check.has_next():
            rel_query = f"""
                MATCH (a:ESGEntity), (b:ESGEntity)
                WHERE a.id = '{src}' AND b.id = '{tgt}'
                CREATE (a)-[:ESGRelation {{rel_type: '{r_type}', evidence: '{evid}'}}]->(b)
            """
            conn.execute(rel_query)


# ---------------------------------------------------------------------------
# 5. Pipeline Orchestrator
# ---------------------------------------------------------------------------
def build_graph_tier(target_firm: str = None, sample_chunks: int = 10):
    print("\n" + "=" * 60)
    print("ESG GRAPH TIER BUILDER (ChromaDB -> LLM -> KùzuDB)")
    print("=" * 60)

    # A. Initialize Kùzu DB Connection

    db = kuzu.Database(GRAPH_DB_FILE)
    conn = kuzu.Connection(db)
    init_kuzu_schema(conn)

    # B. Load Chroma Vector Store
    embedding_model = HuggingFaceEmbeddings(model_name="sentence-transformers/all-MiniLM-L6-v2")
    vector_store = Chroma(
        persist_directory=VECTOR_STORE_DIR,
        embedding_function=embedding_model
    )

    # C. Extract Chunks from Vector Store
    print(f"\n[1/3] Querying context chunks from ChromaDB...")
    if target_firm:
        docs = vector_store.similarity_search("emissions carbon target energy scope", k=sample_chunks, filter={"firm": target_firm})
    else:
        docs = vector_store.similarity_search("emissions carbon target energy scope", k=sample_chunks)

    print(f"  ✓ Fetched {len(docs)} text chunks for Graph Extraction.")

    # D. Initialize Structured LLM Engine
    # llm = ChatOpenAI(model="gpt-4o-mini", temperature=0.0)
    # structured_llm = llm.with_structured_output(ExtractedKnowledgeGraph)


    llm = ChatGoogleGenerativeAI(
        model="gemini-2.0-flash-lite",
        api_key=os.getenv("GEMINI_API_KEY"),
        temperature=0.0
    )
    structured_llm = llm.with_structured_output(ExtractedKnowledgeGraph)

    prompt = ChatPromptTemplate.from_messages([
        ("system", 
         "You are an expert ESG Knowledge Graph Extraction Engine. "
         "Extract explicit entities (Company, Metric, Target, Facility, Regulation) "
         "and the relationships connecting them from the provided document chunk.\n"
         "Keep Entity IDs concise, standardized, and normalized (e.g., 'Scope 1 Emissions', 'Apple', '2030 Carbon Neutrality')."
        ),
        ("user", "Document Text Chunk:\n{text_chunk}")
    ])

    chain = prompt | structured_llm

    # E. Run Graph Extraction and Population Loop
    print("\n[2/3] Extracting Entities & Triples using LLM...")
    for idx, doc in enumerate(docs, 1):
        print(f"  Processing chunk {idx}/{len(docs)}...", end="\r")
        try:
            res: ExtractedKnowledgeGraph = chain.invoke({"text_chunk": doc.page_content})
            ingest_graph_to_kuzu(conn, res)
        except Exception as e:
            print(f"\n  [Error processing chunk {idx}]: {e}")
            continue

    print(f"\n  ✓ Successfully populated Knowledge Graph in Kùzu!")

    # F. Query Kùzu to Verify
    print("\n[3/3] Graph Summary & Sanity Check Query:")
    print("-" * 60)

    node_count = conn.execute("MATCH (e:ESGEntity) RETURN COUNT(e) AS cnt").get_as_df()
    rel_count = conn.execute("MATCH ()-[r:ESGRelation]->() RETURN COUNT(r) AS cnt").get_as_df()

    print(f"Total Nodes (ESG Entities):         {node_count['cnt'][0]}")
    print(f"Total Edges (Relationships):        {rel_count['cnt'][0]}")

    print("\nSample Graph Triples from Kùzu:")
    sample_query = """
        MATCH (a:ESGEntity)-[r:ESGRelation]->(b:ESGEntity)
        RETURN a.id AS Source, r.rel_type AS Relation, b.id AS Target, r.evidence AS Evidence
        LIMIT 5
    """
    df_triples = conn.execute(sample_query).get_as_df()
    print(df_triples.to_string(index=False))
    print("=" * 60)


if __name__ == "__main__":
    # Runs the extraction pipeline on 8 chunks
    build_graph_tier(target_firm="apple", sample_chunks=8)