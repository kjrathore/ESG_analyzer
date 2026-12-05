import os
from langchain_chroma import Chroma
from langchain_huggingface import HuggingFaceEmbeddings

def run_retrieval_audit(persist_dir: str, search_query: str, target_firm: str = None):
    print("1. Reconnecting to local embedding model architecture...")
    embedding_model = HuggingFaceEmbeddings(
        model_name="sentence-transformers/all-MiniLM-L6-v2"
    )
    
    print("2. Opening connection to local persistent ChromaDB cluster...")
    vector_store = Chroma(
        persist_directory=persist_dir,
        embedding_function=embedding_model
    )
    
    print(f"\n3. Executing vector query: '{search_query}'")
    
    # Apply a hard metadata filter if a specific company is targeted
    search_filter = {"firm": target_firm} if target_firm else None
    
    if search_filter:
        print(f"[Filter Active] Restricting lookups strictly to: {target_firm}")
        
    results = vector_store.similarity_search(
        search_query,
        k=3,
        filter=search_filter
    )
    
    print("\n--- AUDIT RETRIEVAL RESULTS ---")
    if not results:
        print("No matching text fragments found.")
        return
        
    for idx, doc in enumerate(results, 1):
        print(f"\n[Match #{idx}] Firm: {doc.metadata.get('firm')} | Page: {doc.metadata.get('page')}")
        print(f"Source Document: {doc.metadata.get('source_file', doc.metadata.get('source', 'Unknown'))}")
        print("-" * 60)
        # Display the first 300 characters of the text chunk
        snippet = doc.page_content.strip().replace('\n', ' ')
        print(f"{snippet[:300]}...")
        print("-" * 60)

if __name__ == "__main__":
    VECTOR_STORE_DIR = "data/vector_store"
    
    # Test a general cross-firm query
    run_retrieval_audit(
        persist_dir=VECTOR_STORE_DIR,
        search_query="net zero emissions targets and carbon offset strategy"
    )