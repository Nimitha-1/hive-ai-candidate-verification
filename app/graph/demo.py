"""Isolated offline demo. Use synthetic data only."""
import os
from pathlib import Path
from tempfile import gettempdir

from langgraph.checkpoint.sqlite import SqliteSaver
from langgraph.types import Command
from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker


def main():
    folder = Path(gettempdir()) / "candidate-phase6-local"
    folder.mkdir(exist_ok=True)
    url = "sqlite:///" + (folder / "demo.db").as_posix()
    os.environ.update(AI_ENABLED="false", DATABASE_URL=url, LANGSMITH_TRACING="false",
                      LANGCHAIN_TRACING_V2="false")
    from app.database.connection import Base
    from app.database.repository import CandidateRepository
    from app.graph.checks import InterviewChecks
    from app.graph.workflow import build_graph, create_session, FIRST_QUESTION
    from app.schemas.candidate import CandidateRecord
    from uuid import uuid4

    engine = create_engine(url)
    @event.listens_for(engine, "connect")
    def foreign_keys(conn, _):
        conn.execute("PRAGMA foreign_keys=ON")
    Base.metadata.create_all(engine)
    factory = sessionmaker(engine, expire_on_commit=False)
    pointer = folder / "last.txt"
    with SqliteSaver.from_conn_string(str(folder / "progress.db")) as saver:
        graph = build_graph(factory, InterviewChecks(region="IN"), saver)
        if pointer.exists() and input("Resume previous demo? [y/N] ").lower() == "y":
            sid = pointer.read_text().strip()
            payload = None
        else:
            cid = str(uuid4())
            with factory.begin() as db:
                CandidateRepository(db).create_candidate(CandidateRecord(
                    candidate_id=cid, name="Rahul Kumar", email="hiii",
                    phone="98765432101", address="Kochi"))
            sid = create_session(factory, cid)
            pointer.write_text(sid)
            payload = {"session_id": sid}
        config = {"configurable": {"thread_id": sid}}
        print("Synthetic data only. Type /pause to exit and resume later.")
        while True:
            if payload is not None:
                graph.invoke(payload, config)
            snapshot = graph.get_state(config)
            pauses = [i for task in snapshot.tasks for i in task.interrupts]
            if not pauses:
                if snapshot.next:
                    graph.invoke(None, config)
                    payload = None
                    continue
                if snapshot.values.get("stage") == "HR":
                    print("HR interview |", FIRST_QUESTION)
                else:
                    print("Manual review required. No further questions.")
                break
            item = pauses[0].value
            if item["kind"] == "confirm":
                print("Confirm", item["field"], "=", item["value"])
                answer = input("Save this value? [yes/no] ").strip()
                if answer == "/pause":
                    break
                if answer.lower() not in {"yes", "no"}:
                    print("Please type yes or no.")
                    payload = None
                    continue
                answer = answer.lower() == "yes"
            else:
                print(item["feedback"] or item["question"])
                if item.get("existing"):
                    print("On file:", item["existing"], "(type /keep to confirm it)")
                answer = input("> ").strip()
                if answer == "/pause":
                    break
                if answer == "/keep" and item.get("existing"):
                    answer = item["existing"]
            payload = Command(resume=answer)


if __name__ == "__main__":
    main()
