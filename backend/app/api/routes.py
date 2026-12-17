import logging
import mimetypes
import uuid
from pathlib import Path

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from fastapi.responses import FileResponse
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.deps import current_user
from app.core.config import ALLOWED_EXTENSIONS, MAX_UPLOAD_BYTES, STORAGE_DIR
from app.core.database import get_db
from app.core.security import create_access_token, hash_password, verify_password
from app.models import Conversation, ConversationDocument, Document, Message, User
from app.schemas import ChatRequest, ChatResponse, ConversationView, Credentials, DocumentView, TokenView
from app.services.chat import answer, referenced_filenames
from app.services.graph import add_document_links, related_documents, remove_document_links
from app.services.ingestion import extract_chunks
from app.services.vectors import delete_document_vectors, index_document

router = APIRouter()
logger = logging.getLogger(__name__)


@router.post("/auth/register", response_model=TokenView, status_code=201)
def register(payload: Credentials, db: Session = Depends(get_db)):
    user = User(email=payload.email.lower(), password_hash=hash_password(payload.password))
    db.add(user)
    try:
        db.commit()
        db.refresh(user)
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(status_code=409, detail="An account with that email already exists") from exc
    return {"access_token": create_access_token(user.id), "user": user}


@router.post("/auth/login", response_model=TokenView)
def login(payload: Credentials, db: Session = Depends(get_db)):
    user = db.scalar(select(User).where(User.email == payload.email.lower()))
    if user is None or not verify_password(payload.password, user.password_hash):
        raise HTTPException(status_code=401, detail="Incorrect email or password")
    return {"access_token": create_access_token(user.id), "user": user}


@router.get("/auth/me")
def me(user: User = Depends(current_user)):
    return {"id": user.id, "email": user.email}


@router.post("/documents", response_model=list[DocumentView], status_code=201)
async def upload_documents(
    files: list[UploadFile] = File(...),
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    if not files:
        raise HTTPException(status_code=400, detail="Choose at least one file")
    if len(files) > 10:
        raise HTTPException(status_code=400, detail="Upload at most 10 files at once")
    user_dir = (STORAGE_DIR / user.id).resolve()
    user_dir.mkdir(parents=True, exist_ok=True)
    results = []

    for upload in files:
        filename = Path(upload.filename or "upload").name
        extension = Path(filename).suffix.lower()
        if extension not in ALLOWED_EXTENSIONS:
            raise HTTPException(status_code=415, detail=f"Unsupported file type: {extension}")
        content = await upload.read(MAX_UPLOAD_BYTES + 1)
        if not content:
            raise HTTPException(status_code=400, detail=f"{filename} is empty")
        if len(content) > MAX_UPLOAD_BYTES:
            raise HTTPException(status_code=413, detail=f"{filename} exceeds the 30 MB limit")

        document_id = str(uuid.uuid4())
        stored_path = user_dir / f"{document_id}{extension}"
        stored_path.write_bytes(content)
        document = Document(
            id=document_id,
            user_id=user.id,
            filename=filename,
            media_type=upload.content_type or "application/octet-stream",
        )
        db.add(document)
        db.commit()
        index_attempted = False
        graph_attempted = False
        try:
            records = extract_chunks(stored_path)
            index_attempted = True
            index_document(user.id, document.id, filename, records)
            document.status = "ready"
            db.commit()

            existing = db.scalars(
                select(Document).where(
                    Document.user_id == user.id,
                    Document.status == "ready",
                    Document.id != document.id,
                )
            ).all()
            mentions = referenced_filenames(
                "\n".join(text for _, text in records),
                [(item.id, item.filename) for item in existing],
            )
            graph_attempted = True
            add_document_links(user.id, document.id, filename, mentions)
            results.append(document)
        except Exception as exc:
            logger.exception("Document processing failed for user %s, document %s", user.id, document_id)
            db.rollback()
            failed = db.get(Document, document_id)
            if failed is not None and failed.user_id == user.id:
                failed.status = "failed"
                failed.error = "Document processing failed. Check backend logs for details."
                db.commit()
            if index_attempted:
                try:
                    delete_document_vectors(user.id, document_id)
                except Exception:
                    logger.exception("Could not clean up vectors for failed document %s", document_id)
            if graph_attempted:
                try:
                    remove_document_links(user.id, document_id)
                except Exception:
                    logger.exception("Could not clean up graph links for failed document %s", document_id)
            stored_path.unlink(missing_ok=True)
            raise HTTPException(
                status_code=500, detail=f"Failed to process {filename}. Check service configuration and backend logs."
            ) from exc
    return results


@router.get("/documents", response_model=list[DocumentView])
def list_documents(user: User = Depends(current_user), db: Session = Depends(get_db)):
    return db.scalars(
        select(Document).where(Document.user_id == user.id).order_by(Document.created_at.desc())
    ).all()


@router.get("/documents/{document_id}/related")
def get_related(
    document_id: str,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    document = db.scalar(select(Document).where(
        Document.id == document_id, Document.user_id == user.id
    ))
    if document is None:
        raise HTTPException(status_code=404, detail="Document not found")
    return {"items": related_documents(user.id, document_id)}


@router.get("/documents/{document_id}/file")
def get_document_file(
    document_id: str,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    document = db.scalar(select(Document).where(
        Document.id == document_id, Document.user_id == user.id
    ))
    if document is None:
        raise HTTPException(status_code=404, detail="Document not found")
    file_dir = (STORAGE_DIR / user.id).resolve()
    matches = list(file_dir.glob(f"{document_id}.*"))
    if not matches or matches[0].resolve().parent != file_dir:
        raise HTTPException(status_code=404, detail="Original document file not found")
    is_pdf = matches[0].suffix.lower() == ".pdf"
    media_type = "application/pdf" if is_pdf else (
        mimetypes.guess_type(document.filename)[0] or "application/octet-stream"
    )
    return FileResponse(
        matches[0],
        media_type=media_type,
        filename=document.filename,
        content_disposition_type="inline" if is_pdf else "attachment",
        headers={"X-Content-Type-Options": "nosniff"},
    )


@router.delete("/documents/{document_id}", status_code=204)
def remove_document(
    document_id: str,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    document = db.scalar(select(Document).where(
        Document.id == document_id, Document.user_id == user.id
    ))
    if document is None:
        raise HTTPException(status_code=404, detail="Document not found")
    delete_document_vectors(user.id, document_id)
    remove_document_links(user.id, document_id)
    file_dir = (STORAGE_DIR / user.id).resolve()
    for path in file_dir.glob(f"{document_id}.*"):
        if path.resolve().parent == file_dir:
            path.unlink()
    db.delete(document)
    db.commit()


@router.get("/conversations", response_model=list[ConversationView])
def list_conversations(user: User = Depends(current_user), db: Session = Depends(get_db)):
    return db.scalars(
        select(Conversation).where(Conversation.user_id == user.id)
        .order_by(Conversation.created_at.desc())
    ).all()


@router.get("/conversations/{conversation_id}")
def get_conversation(
    conversation_id: str,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    conversation = db.scalar(select(Conversation).where(
        Conversation.id == conversation_id, Conversation.user_id == user.id
    ))
    if conversation is None:
        raise HTTPException(status_code=404, detail="Conversation not found")
    return {
        "id": conversation.id,
        "title": conversation.title,
        "messages": [
            {
                "id": m.id,
                "role": m.role,
                "content": m.content,
                "citations": m.citations,
                "created_at": m.created_at,
            }
            for m in conversation.messages
        ],
        "document_ids": [link.document_id for link in conversation.documents],
    }


@router.post("/chat", response_model=ChatResponse)
def chat(
    payload: ChatRequest,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    if payload.conversation_id:
        conversation = db.scalar(select(Conversation).where(
            Conversation.id == payload.conversation_id, Conversation.user_id == user.id
        ))
        if conversation is None:
            raise HTTPException(status_code=404, detail="Conversation not found")
    else:
        conversation = Conversation(user_id=user.id, title=payload.question[:80])
        db.add(conversation)
        db.commit()
        db.refresh(conversation)

    if payload.document_ids is not None:
        documents = db.scalars(select(Document).where(
            Document.user_id == user.id,
            Document.id.in_(payload.document_ids),
            Document.status == "ready",
        )).all()
        if len({d.id for d in documents}) != len(set(payload.document_ids)):
            raise HTTPException(status_code=404, detail="One or more documents were not found")
        conversation.documents.clear()
        conversation.documents.extend(
            ConversationDocument(document_id=document.id) for document in documents
        )
        db.commit()

    selected_ids = [link.document_id for link in conversation.documents]
    if not selected_ids:
        raise HTTPException(status_code=400, detail="Select at least one document to chat with")

    history = [(message.role, message.content)
               for message in conversation.messages[-8:]]
    user_message = Message(
        conversation_id=conversation.id, role="user", content=payload.question
    )
    db.add(user_message)
    db.commit()
    try:
        response_text, excerpts = answer(
            user.id, payload.question, selected_ids, history
        )
    except Exception as exc:
        db.delete(user_message)
        db.commit()
        logger.exception("Chat failed for user %s and conversation %s", user.id, conversation.id)
        raise HTTPException(status_code=502, detail="Chat provider failed. Check backend configuration and logs.") from exc

    citations = [
        {
            "id": number,
            "document_id": item["document_id"],
            "filename": item["filename"],
            "location": item["location"],
            "excerpt": item["text"],
            "score": round(item["score"], 3),
        }
        for number, item in enumerate(excerpts, start=1)
    ]
    db.add(Message(
        conversation_id=conversation.id,
        role="assistant",
        content=response_text,
        citations=citations,
    ))
    db.commit()
    return {
        "conversation_id": conversation.id,
        "answer": response_text,
        "citations": citations,
    }
