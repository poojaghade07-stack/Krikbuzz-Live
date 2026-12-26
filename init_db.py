from database import Base, engine, SessionLocal
from models import Match

def initialize_database():
    Base.metadata.create_all(bind=engine)

    db = SessionLocal()
    try:
        match = db.query(Match).filter(Match.id == "demo").first()

        if not match:
            db.add(Match(
                id="demo",
                team1="India",
                team2="Australia",
                score=0,
                wickets=0,
                overs="0.0",
                status="live"
            ))
            db.commit()

        print("Database initialized successfully!")
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()

if __name__ == "__main__":
    initialize_database()
