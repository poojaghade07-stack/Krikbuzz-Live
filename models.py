from sqlalchemy import (
    Column,
    Integer,
    String,
    ForeignKey,
    UniqueConstraint,
    DateTime
)

from sqlalchemy.sql import func

from database import Base


class User(Base):
    __tablename__ = "users"

    id = Column(Integer, primary_key=True, index=True)

    name = Column(String, nullable=False)

    email = Column(
        String,
        unique=True,
        index=True,
        nullable=False
    )

    password_hash = Column(String, nullable=False)

    role = Column(String, default="fan")


class Match(Base):
    __tablename__ = "matches"

    id = Column(String, primary_key=True)

    team1 = Column(String, nullable=False)

    team2 = Column(String, nullable=False)

    status = Column(String, default="live")

    score = Column(Integer, default=0)

    wickets = Column(Integer, default=0)

    overs = Column(String, default="0.0")


class Ball(Base):
    __tablename__ = "balls"

    __table_args__ = (
        UniqueConstraint(
            "match_id",
            "seq",
            name="uq_match_ball_seq"
        ),
    )

    id = Column(Integer, primary_key=True, index=True)

    match_id = Column(
        String,
        ForeignKey("matches.id"),
        nullable=False
    )

    seq = Column(Integer, nullable=False)

    runs = Column(Integer, default=0)

    wicket = Column(Integer, default=0)

    commentary = Column(String, default="")


class Prediction(Base):
    __tablename__ = "predictions"

    __table_args__ = (
        UniqueConstraint(
            "user_id",
            "match_id",
            "ball_seq"
        ),
    )

    id = Column(Integer, primary_key=True, index=True)

    user_id = Column(
        Integer,
        ForeignKey("users.id"),
        nullable=False
    )

    match_id = Column(
        String,
        ForeignKey("matches.id"),
        nullable=False
    )

    ball_seq = Column(Integer, nullable=False)

    predicted_runs = Column(Integer, nullable=False)

    points = Column(Integer, default=0)

    settled = Column(Integer, default=0)


class ChatMessage(Base):
    __tablename__ = "chat_messages"

    id = Column(
        Integer,
        primary_key=True,
        index=True
    )

    match_id = Column(
        String,
        ForeignKey("matches.id"),
        nullable=False,
        index=True
    )

    user_id = Column(
        Integer,
        ForeignKey("users.id"),
        nullable=False
    )

    message = Column(
        String(500),
        nullable=False
    )

    created_at = Column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False
    )