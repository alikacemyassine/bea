"""
ChromaDB RAG ingestion and retrieval for BEA customer digital identities.

Stores ID card extraction, biometric/age-gap metadata, KYC document checks,
and minimum identity Q&A pairs under collection `customer_{user_id}`.
"""
import json
import os
from pathlib import Path
from pipeline.config_loader import init_env


class _LocalChunkStore:
    """Lightweight JSON fallback when ChromaDB/OpenTelemetry cannot initialize."""

    def __init__(self, path: Path):
        self.path = path
        self.path.parent.mkdir(parents=True, exist_ok=True)

    def _read(self) -> dict[str, str]:
        if not self.path.exists():
            return {}
        return json.loads(self.path.read_text(encoding="utf-8"))

    def get(self, ids: list[str] | None = None) -> dict:
        data = self._read()
        if ids is None:
            return {"ids": list(data.keys()), "documents": list(data.values())}
        matched = [i for i in ids if i in data]
        return {"ids": matched, "documents": [data[i] for i in matched]}

    def delete(self, ids: list[str]) -> None:
        data = self._read()
        for i in ids:
            data.pop(i, None)
        self.path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")

    def add(self, documents: list[str], ids: list[str]) -> None:
        data = self._read()
        for doc_id, doc in zip(ids, documents):
            data[doc_id] = doc
        self.path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def _get_collection(user_id: str):
    init_env()
    db_path = os.getenv("CHROMA_DB_PATH", "./db")
    try:
        import chromadb
        from chromadb.utils import embedding_functions

        client = chromadb.PersistentClient(path=db_path)
        ef = embedding_functions.SentenceTransformerEmbeddingFunction(model_name="all-MiniLM-L6-v2")
        return client.get_or_create_collection(name=f"customer_{user_id}", embedding_function=ef)
    except Exception:
        return _LocalChunkStore(Path(db_path) / f"customer_{user_id}.json")


def ingest_customer_dossier(
    user_id: str,
    id_card_data: dict,
    kyc_profile: dict,
    biometric_summary: dict,
    identity_qa: list | None = None,
) -> list[str]:
    """Chunk customer identity & KYC dossier data into ChromaDB."""
    collection = _get_collection(user_id)
    identity_qa = identity_qa or []

    chunks = {
        "identity_card": (
            f"Customer Name: {id_card_data.get('full_name_latin') or kyc_profile.get('full_name', '?')}. "
            f"Arabic Name: {id_card_data.get('full_name_arabic', 'unknown')}. "
            f"NIN: {id_card_data.get('nin', 'unknown')}. "
            f"Date of Birth: {id_card_data.get('date_of_birth', 'unknown')}. "
            f"Place of Birth: {id_card_data.get('place_of_birth', 'unknown')}. "
            f"Card Issue Date: {id_card_data.get('issue_date', 'unknown')}. "
            f"Card Expiry Date: {id_card_data.get('expiry_date', 'unknown')}. "
            f"MRZ Valid: {id_card_data.get('mrz_valid')}."
        ),
        "kyc_dossier": (
            f"Declared/Extracted Address: {kyc_profile.get('address', 'unknown')}. "
            f"Wilaya/City: {kyc_profile.get('city_or_wilaya', 'unknown')}. "
            f"Employer: {kyc_profile.get('employer', 'unknown')}. "
            f"Occupation: {kyc_profile.get('occupation', 'unknown')}. "
            f"Document Flags: {', '.join(kyc_profile.get('document_flags', [])) or 'none'}. "
            f"Anomalies: {', '.join(kyc_profile.get('anomalies', [])) or 'none'}."
        ),
        "biometric_age_gap": (
            f"Biometric Status: {biometric_summary.get('verified_status', 'unknown')}. "
            f"Mode: {biometric_summary.get('mode', 'unknown')}. "
            f"Age at Card Issue: {biometric_summary.get('age_at_issue_years', 'unknown')}. "
            f"Card Age (years): {biometric_summary.get('card_age_years', 'unknown')}. "
            f"Liveness Passed: {biometric_summary.get('liveness_passed')}. "
            f"Cosine Distance: {biometric_summary.get('cosine_distance')}."
        ),
    }

    for item in identity_qa:
        qid = item.get("id", "iq?")
        chunks[f"identity_qa_{qid}"] = (
            f"Identity Q&A {qid} ({item.get('category', 'identity')}):\n"
            f"Question: {item.get('question', '')}\n"
            f"User answered: {item.get('answer', '')}"
        )

    ids = list(chunks.keys())
    docs = list(chunks.values())
    try:
        existing = collection.get(ids=ids)
        if existing.get("ids"):
            collection.delete(ids=existing["ids"])
    except Exception:
        pass

    collection.add(documents=docs, ids=ids)
    return ids


def get_customer_context(user_id: str) -> str:
    """Return all stored dossier chunks for a customer."""
    collection = _get_collection(user_id)
    all_docs = collection.get()
    docs = all_docs.get("documents") or []
    return "\n\n".join(docs)
