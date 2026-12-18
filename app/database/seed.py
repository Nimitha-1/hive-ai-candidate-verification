from app.database.connection import init_db, SessionLocal
from app.database.repository import CandidateRepository
from app.schemas.candidate import CandidateRecord


def seed_database():

    init_db()

    candidates = [
        CandidateRecord(
            candidate_id="C001",
            name="Rahul Kumar",
            email="hiii",
            phone="98765432101",
            address="Kochi"
        ),
        CandidateRecord(
            candidate_id="C002",
            name="Anjali Menon",
            email="anjali@example.com",
            phone=None,
            address="Kakkanad, Kochi, India"
        ),
        CandidateRecord(
            candidate_id="C003",
            name="Arjun Patel",
            email=None,
            phone=None,
            address=None
        )
    ]

    with SessionLocal.begin() as db:

        repository = CandidateRepository(db)

        for candidate in candidates:

            existing = repository.get_candidate(
                candidate.candidate_id
            )

            if existing is None:
                repository.create_candidate(candidate)
                print(f"Created {candidate.candidate_id}")
            else:
                print(f"Already exists {candidate.candidate_id}")

    print("Database initialized successfully")


if __name__ == "__main__":
    seed_database()