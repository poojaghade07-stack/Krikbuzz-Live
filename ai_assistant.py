import os
import logging

from dotenv import load_dotenv
from fastapi import APIRouter, HTTPException
from groq import Groq
from pydantic import BaseModel, Field

from database import SessionLocal
from models import Match, Ball

load_dotenv()

router = APIRouter()
logger = logging.getLogger(__name__)


class QuestionRequest(BaseModel):
    question: str = Field(min_length=1, max_length=500)


@router.post("/api/matches/{match_id}/ask")
def ask_match_assistant(
    match_id: str,
    request: QuestionRequest
):
    question = request.question.strip()

    if not question:
        raise HTTPException(
            status_code=400,
            detail="Question cannot be empty"
        )

    api_key = os.getenv("GROQ_API_KEY")

    if not api_key:
        raise HTTPException(
            status_code=503,
            detail="Groq API key is not configured"
        )

    db = SessionLocal()

    try:
        match = (
            db.query(Match)
            .filter(Match.id == match_id)
            .first()
        )

        if not match:
            raise HTTPException(
                status_code=404,
                detail="Match not found"
            )

        balls = (
            db.query(Ball)
            .filter(Ball.match_id == match_id)
            .order_by(Ball.seq.desc())
            .limit(10)
            .all()
        )

        recent_balls = "\n".join(
            f"Ball {ball.seq}: "
            f"{ball.runs} runs, "
            f"{'Wicket' if ball.wicket else 'No wicket'}, "
            f"{ball.commentary}"
            for ball in reversed(balls)
        )

        if not recent_balls:
            recent_balls = "No balls have been played yet."

        context = f"""
Team 1: {match.team1}
Team 2: {match.team2}
Status: {match.status}
Score: {match.score}/{match.wickets}
Overs: {match.overs}

Recent balls:
{recent_balls}
"""

    finally:
        db.close()

    try:
        client = Groq(api_key=api_key)

        response = client.chat.completions.create(
            model="openai/gpt-oss-20b",
            messages=[
                {
                    "role": "system",
                    "content": (
                        "You are an AI cricket match assistant. "
                        "Answer using only the provided match data. "
                        "Never invent players, scores or statistics. "
                        "If information is unavailable, say so. "
                        "Use simple English and short answers."
                    )
                },
                {
                    "role": "user",
                    "content": (
                        f"Match data:\n{context}\n\n"
                        f"Question: {question}"
                    )
                }
            ],
            temperature=0.3,
            max_completion_tokens=200
        )

        answer = response.choices[0].message.content

        if not answer:
            raise ValueError("Groq returned an empty answer")

        return {
            "match_id": match_id,
            "question": question,
            "answer": answer
        }

    except Exception as e:
        print(f"Groq error type: {type(e).__name__}")
        print(f"Groq status code: {getattr(e, 'status_code', 'N/A')}")

        raise HTTPException(
            status_code=503,
            detail="AI assistant is temporarily unavailable"
        )