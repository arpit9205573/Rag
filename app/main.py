import json
from fastapi import FastAPI, HTTPException
from pathlib import Path
from docu_ingestion.data_to_document import build_document
from docu_ingestion.load.extracter import extract
from docu_ingestion.data_to_document import main
# from docu_ingestion.chunker import main as chunker_main
from docu_ingestion.chunker import chunk_file
from docu_ingestion.vector_storage import index_chunks, search
from retriver.retriver import answer

app = FastAPI()
OUTPUT_DIR = Path("output")
BASE_DIR = Path("output").resolve()
@app.get("/")
def home():
    return {
        "message": "Hello from the document processing API!"
    }

@app.get("/health")
def health():
    return {
        "status": "healthy"
    }

@app.post("/extract")
def extract_pdf(pdf_path: str, output_dir: str = "output", password: str = None):
    try:
        extract(pdf_path, output_dir, password)
        return {
            "message": "PDF extraction completed successfully.",
            "output_dir": output_dir
        }
    except Exception as e:
        return {
            "message": "An error occurred during PDF extraction.",
            "error": str(e)
        }

@app.post("/data_to_document")
def convert_data_to_document(folder: str = ""):
    data_json = (BASE_DIR / folder / "data.json").resolve()
    if not data_json.is_relative_to(BASE_DIR):
        raise HTTPException(400, "Folder must be inside output/")
    if not data_json.is_file():
        raise HTTPException(404, f"Not found: {data_json}")

    result = build_document(data_json)
    return {"file": str(result), "content": result.read_text(encoding="utf-8")}



# @app.post("/chunk")
# def chunk_document():
#     try:
#         chunker_main()
#         return {
#             "message": "Document chunking completed successfully.",
#             "output_file": "chunks.json"
#         }
#     except Exception as e:
#         return {
#             "message": "An error occurred during document chunking.",
#             "error": str(e)
#         }


@app.post("/chunk")
def chunk_document():
    source = OUTPUT_DIR / "final_document.md"
    if not source.is_file():
        raise HTTPException(404, f"Not found: {source}. Run /data_to_document first.")

    parents, children = chunk_file(source)
    result = {"parents": parents, "children": children}

    (OUTPUT_DIR / "chunks.json").write_text(
        json.dumps(result, indent=2, ensure_ascii=False), encoding="utf-8"
    )
    return {"parent_count": len(parents), "child_count": len(children), **result}



@app.post("/index")
def index_document():
    return index_chunks("output/chunks.json")


@app.get("/search")
def search_document(question: str, top_k: int = 5):
    return search(question, top_k)


@app.get("/ask")
def ask(question: str):
    try:
        return answer(question) 
    except Exception as e:
        raise HTTPException(500, f"An error occurred while processing the question: {str(e)}")