import os
from langchain_community.document_loaders import PyPDFDirectoryLoader
from langchain_text_splitters import RecursiveCharacterTextSplitter
from langchain_chroma import Chroma
from langchain_huggingface import HuggingFaceEmbeddings

def run_local_rag_ingestion(pdf_dir: str, persist_dir: str):
    print("1. Loading raw PDF disclosures from directory...")
    # PyPDFDirectoryLoader automatically processes all PDFs in the folder
    loader = PyPDFDirectoryLoader(pdf_dir)
    raw_documents = loader.load()
    print(f"Loaded {len(raw_documents)} raw page-level documents.")

    print("\n2. Enhancing page metadata with explicit source contexts...")
    for doc in raw_documents:
        # Extract filename to identify the firm automatically
        source_path = doc.metadata.get("source", "")
        file_name = os.path.basename(source_path)
        
        # Parse out clean company names based on your file naming convention
        # E.g., "Apple_ESG_2025.pdf" -> "Apple"
        firm_name = file_name.split("_")[0] if "_" in file_name else file_name.replace(".pdf", "")
        
        # Inject metadata directly onto the document object
        doc.metadata["firm"] = firm_name
        doc.metadata["data_type"] = "structured_text"

    print("\n3. Executing semantic text chunking...")
    # Using small chunks with decent overlap to preserve continuous narrative context
    text_splitter = RecursiveCharacterTextSplitter(
        chunk_size=1000,
        chunk_overlap=200,
        length_function=len,
        add_start_index=True
    )
    chunked_docs = text_splitter.split_documents(raw_documents)
    print(f"Created {len(chunked_docs)} independent chunks from text.")

    print("\n4. Initializing local embedding architecture...")
    # Using a standard, performant local open-source embedding model
    embedding_model = HuggingFaceEmbeddings(
        model_name="sentence-transformers/all-MiniLM-L6-v2"
    )

    print("\n5. Writing chunks to local persistent ChromaDB instance...")
    vector_store = Chroma.from_documents(
        documents=chunked_docs,
        embedding=embedding_model,
        persist_directory=persist_dir
    )
    print(f"Successfully built local vector index at: {persist_dir}")
    return vector_store

if __name__ == "__main__":
    # Define directories relative to your workspace
    DATA_INPUT_DIR = "data/raw_reports"
    VECTOR_STORE_DIR = "data/vector_store"
    
    # Ensure raw directory exists for your 14 files
    os.makedirs(DATA_INPUT_DIR, exist_ok=True)
    
    # Run the processing pipeline
    db = run_local_rag_ingestion(DATA_INPUT_DIR, VECTOR_STORE_DIR)