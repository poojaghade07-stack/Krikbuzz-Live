import random

from sqlalchemy import func

from database import SessionLocal
from models import Match, Ball, Prediction


def generate_ball(match_id):

    db = SessionLocal()

    try:
        match = db.query(Match).filter(
            Match.id == match_id
        ).first()

        if not match:
            return None

        last_seq = db.query(
            func.max(Ball.seq)
        ).filter(
            Ball.match_id == match_id
        ).scalar()

        seq = (last_seq or 0) + 1

        # End match after 120 balls or 10 wickets
        if seq > 120 or match.wickets >= 10:

            match.status = "completed"
            db.commit()

            return None

        # Generate wicket
        wicket = random.random() < 0.08

        # Generate runs
        runs = (
            0 if wicket
            else random.choice([0, 1, 2, 3, 4, 6])
        )

        commentary = (
            "OUT! Wicket!"
            if wicket
            else f"{runs} run(s) scored."
        )

        ball = Ball(
            match_id=match_id,
            seq=seq,
            runs=runs,
            wicket=int(wicket),
            commentary=commentary
        )

        db.add(ball)

        # Update match score
        match.score += runs
        match.wickets += int(wicket)

        match.overs = f"{seq // 6}.{seq % 6}"

        # Find predictions for this ball
        predictions = db.query(Prediction).filter(
            Prediction.match_id == match_id,
            Prediction.ball_seq == seq,
            Prediction.settled == False
        ).all()

        # Award points
        for prediction in predictions:

            if prediction.predicted_runs == runs:
                prediction.points = 10
            else:
                prediction.points = 0

            prediction.settled = True

        # Check match completion
        if seq == 120 or match.wickets >= 10:
            match.status = "completed"

        db.commit()

        return {
            "seq": seq,
            "runs": runs,
            "wicket": wicket,
            "commentary": commentary,
            "score": match.score,
            "wickets": match.wickets,
            "overs": match.overs,
            "status": match.status
        }

    except Exception:

        db.rollback()
        raise

    finally:

        db.close()