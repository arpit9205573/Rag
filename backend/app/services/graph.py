import os

from neo4j import GraphDatabase


def _driver():
    uri, username, password = (
        os.getenv("NEO4J_URI"),
        os.getenv("NEO4J_USERNAME"),
        os.getenv("NEO4J_PASSWORD"),
    )
    if not uri or not username or not password:
        return None
    return GraphDatabase.driver(uri, auth=(username, password))


def add_document_links(user_id: str, document_id: str, filename: str, references):
    driver = _driver()
    if driver is None:
        return
    try:
        with driver.session(database=os.getenv("NEO4J_DATABASE") or None) as session:
            session.execute_write(
                lambda tx: tx.run(
                    """
                    MERGE (source:Document {user_id: $user_id, id: $source_id})
                    SET source.filename = $source_name
                    WITH source
                    UNWIND $references AS ref
                    MERGE (target:Document {user_id: $user_id, id: ref.id})
                    SET target.filename = ref.filename
                    MERGE (source)-[:REFERENCES]->(target)
                    """,
                    user_id=user_id,
                    source_id=document_id,
                    source_name=filename,
                    references=references,
                ).consume()
            )
    finally:
        driver.close()


def related_documents(user_id: str, document_id: str):
    driver = _driver()
    if driver is None:
        return []
    try:
        with driver.session(database=os.getenv("NEO4J_DATABASE") or None) as session:
            result = session.run(
                """
                MATCH (d:Document {user_id: $user_id, id: $document_id})
                      -[:REFERENCES]-(related:Document {user_id: $user_id})
                RETURN DISTINCT related.id AS id, related.filename AS filename
                """,
                user_id=user_id,
                document_id=document_id,
            )
            return [record.data() for record in result]
    finally:
        driver.close()


def remove_document_links(user_id: str, document_id: str):
    driver = _driver()
    if driver is None:
        return
    try:
        with driver.session(database=os.getenv("NEO4J_DATABASE") or None) as session:
            session.run(
                """
                MATCH (d:Document {user_id: $user_id, id: $document_id})
                DETACH DELETE d
                """,
                user_id=user_id,
                document_id=document_id,
            ).consume()
    finally:
        driver.close()
