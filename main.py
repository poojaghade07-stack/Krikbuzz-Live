import asyncio
from fastapi.middleware.cors import CORSMiddleware

from fastapi import (
    FastAPI,
    HTTPException,
    WebSocket,
    WebSocketDisconnect,
    Header
)

from pydantic import BaseModel, Field

from sqlalchemy import func
from sqlalchemy.exc import IntegrityError

from database import Base, engine, SessionLocal

from models import (
    User,
    Match,
    Ball,
    Prediction,
    ChatMessage
)

from auth import (
    hash_password,
    verify_password,
    create_access_token,
    decode_access_token
)

from simulator import generate_ball


Base.metadata.create_all(bind=engine)

app = FastAPI(title="Krikbuzz Live")

connections = {}
match_locks = {}
simulation_tasks = {}

broadcast_lock = asyncio.Lock()


def get_match_lock(match_id):
    if match_id not in match_locks:
        match_locks[match_id] = asyncio.Lock()

    return match_locks[match_id]


def get_current_user(authorization, db):

    if not authorization:
        raise HTTPException(
            status_code=401,
            detail="Login required"
        )

    if not authorization.startswith("Bearer "):
        raise HTTPException(
            status_code=401,
            detail="Invalid token format"
        )

    token = authorization.split(" ")[1]

    payload = decode_access_token(token)

    if not payload:
        raise HTTPException(
            status_code=401,
            detail="Invalid or expired token"
        )

    user_id = payload.get("sub")

    try:
        user_id = int(user_id)
    except (TypeError, ValueError):
        raise HTTPException(
            status_code=401,
            detail="Invalid user token"
        )

    user = db.query(User).filter(
        User.id == user_id
    ).first()

    if not user:
        raise HTTPException(
            status_code=401,
            detail="User not found"
        )

    return user


class SignupRequest(BaseModel):
    name: str
    email: str
    password: str


class LoginRequest(BaseModel):
    email: str
    password: str


class PredictionRequest(BaseModel):
    predicted_runs: int


class ChatRequest(BaseModel):
    message: str = Field(
        min_length=1,
        max_length=500
    )


@app.get("/api/health")
def health():
    return {"status": "ok"}


@app.post("/api/auth/signup")
def signup(data: SignupRequest):

    db = SessionLocal()

    try:
        existing_user = db.query(User).filter(
            User.email == data.email
        ).first()

        if existing_user:
            raise HTTPException(
                status_code=400,
                detail="Email already registered"
            )

        user = User(
            name=data.name,
            email=data.email,
            password_hash=hash_password(data.password),
            role="fan"
        )

        db.add(user)
        db.commit()
        db.refresh(user)

        return {
            "id": user.id,
            "name": user.name,
            "email": user.email,
            "role": user.role
        }

    finally:
        db.close()


@app.post("/api/auth/login")
def login(data: LoginRequest):

    db = SessionLocal()

    try:
        user = db.query(User).filter(
            User.email == data.email
        ).first()

        if not user or not verify_password(
            data.password,
            user.password_hash
        ):
            raise HTTPException(
                status_code=401,
                detail="Invalid email or password"
            )

        token = create_access_token(
            user.id,
            user.role
        )

        return {
            "access_token": token,
            "token_type": "bearer",
            "role": user.role
        }

    finally:
        db.close()


@app.get("/api/matches")
def get_matches():

    db = SessionLocal()

    try:
        matches = db.query(Match).all()

        return [
            {
                "id": m.id,
                "team1": m.team1,
                "team2": m.team2,
                "status": m.status,
                "score": m.score,
                "wickets": m.wickets,
                "overs": m.overs
            }
            for m in matches
        ]

    finally:
        db.close()


@app.get("/api/matches/{match_id}/balls")
def get_balls(match_id: str, since: int = 0):

    db = SessionLocal()

    try:
        balls = db.query(Ball).filter(
            Ball.match_id == match_id,
            Ball.seq > since
        ).order_by(Ball.seq).all()

        return [
            {
                "seq": b.seq,
                "runs": b.runs,
                "wicket": bool(b.wicket),
                "commentary": b.commentary
            }
            for b in balls
        ]

    finally:
        db.close()


@app.post("/api/matches/{match_id}/predictions")
async def submit_prediction(
    match_id: str,
    data: PredictionRequest,
    authorization: str = Header(default=None)
):

    db = SessionLocal()

    try:
        user = get_current_user(
            authorization,
            db
        )

        if data.predicted_runs not in [0, 1, 2, 3, 4, 6]:
            raise HTTPException(
                status_code=400,
                detail="Choose 0, 1, 2, 3, 4 or 6 runs"
            )

        async with get_match_lock(match_id):

            match = db.query(Match).filter(
                Match.id == match_id
            ).first()

            if not match:
                raise HTTPException(
                    status_code=404,
                    detail="Match not found"
                )

            if match.status == "completed":
                raise HTTPException(
                    status_code=400,
                    detail="Match is completed"
                )

            last_seq = db.query(
                func.max(Ball.seq)
            ).filter(
                Ball.match_id == match_id
            ).scalar()

            next_seq = (last_seq or 0) + 1

            existing = db.query(Prediction).filter(
                Prediction.user_id == user.id,
                Prediction.match_id == match_id,
                Prediction.ball_seq == next_seq
            ).first()

            if existing:
                raise HTTPException(
                    status_code=400,
                    detail="You already predicted the next ball"
                )

            prediction = Prediction(
                user_id=user.id,
                match_id=match_id,
                ball_seq=next_seq,
                predicted_runs=data.predicted_runs,
                points=0,
                settled=False
            )

            db.add(prediction)

            try:
                db.commit()

            except IntegrityError:
                db.rollback()

                raise HTTPException(
                    status_code=400,
                    detail="Prediction already exists"
                )

            db.refresh(prediction)

            return {
                "message": "Prediction submitted successfully",
                "prediction_id": prediction.id,
                "match_id": match_id,
                "ball_seq": next_seq,
                "predicted_runs": data.predicted_runs
            }

    finally:
        db.close()


@app.get("/api/matches/{match_id}/leaderboard")
def leaderboard(match_id: str):

    db = SessionLocal()

    try:
        match = db.query(Match).filter(
            Match.id == match_id
        ).first()

        if not match:
            raise HTTPException(
                status_code=404,
                detail="Match not found"
            )

        results = db.query(
            User.id,
            User.name,
            func.sum(
                Prediction.points
            ).label("total_points")
        ).join(
            Prediction,
            Prediction.user_id == User.id
        ).filter(
            Prediction.match_id == match_id
        ).group_by(
            User.id,
            User.name
        ).order_by(
            func.sum(Prediction.points).desc(),
            User.id
        ).all()

        return [
            {
                "rank": index + 1,
                "user_id": result.id,
                "name": result.name,
                "points": result.total_points or 0
            }
            for index, result in enumerate(results)
        ]

    finally:
        db.close()


async def broadcast(match_id, event):

    async with broadcast_lock:

        clients = list(
            connections.get(match_id, [])
        )

        async def send_to_client(client):

            try:
                await asyncio.wait_for(
                    client.send_json(event),
                    timeout=1
                )

            except Exception:
                connections.get(
                    match_id,
                    set()
                ).discard(client)

        await asyncio.gather(
            *(
                send_to_client(client)
                for client in clients
            )
        )


# =========================
# FAN CHAT API
# =========================

@app.post("/api/matches/{match_id}/chat")
async def send_chat(
    match_id: str,
    data: ChatRequest,
    authorization: str = Header(default=None)
):

    message = data.message.strip()

    if not message:
        raise HTTPException(
            status_code=400,
            detail="Message cannot be empty"
        )

    db = SessionLocal()

    try:
        user = get_current_user(
            authorization,
            db
        )

        match = db.query(Match).filter(
            Match.id == match_id
        ).first()

        if not match:
            raise HTTPException(
                status_code=404,
                detail="Match not found"
            )

        chat = ChatMessage(
            match_id=match_id,
            user_id=user.id,
            message=message
        )

        db.add(chat)
        db.commit()
        db.refresh(chat)

        event = {
            "type": "chat",
            "id": chat.id,
            "match_id": match_id,
            "user_id": user.id,
            "name": user.name,
            "message": chat.message,
            "created_at": chat.created_at.isoformat()
        }

    finally:
        db.close()

    await broadcast(match_id, event)

    return event


@app.get("/api/matches/{match_id}/chat")
def get_chat(match_id: str, limit: int = 50):

    if limit < 1 or limit > 100:
        raise HTTPException(
            status_code=400,
            detail="Limit must be between 1 and 100"
        )

    db = SessionLocal()

    try:
        match = db.query(Match).filter(
            Match.id == match_id
        ).first()

        if not match:
            raise HTTPException(
                status_code=404,
                detail="Match not found"
            )

        messages = db.query(
            ChatMessage,
            User.name
        ).join(
            User,
            ChatMessage.user_id == User.id
        ).filter(
            ChatMessage.match_id == match_id
        ).order_by(
            ChatMessage.id.desc()
        ).limit(limit).all()

        return [
            {
                "id": chat.id,
                "match_id": chat.match_id,
                "user_id": chat.user_id,
                "name": name,
                "message": chat.message,
                "created_at": chat.created_at.isoformat()
            }
            for chat, name in reversed(messages)
        ]

    finally:
        db.close()


# =========================
# MATCH SIMULATION
# =========================

async def run_simulation(match_id):

    while True:

        async with get_match_lock(match_id):

            result = await asyncio.to_thread(
                generate_ball,
                match_id
            )

            if result is None:
                return

            await broadcast(
                match_id,
                {
                    "type": "ball",
                    **result
                }
            )

        await asyncio.sleep(3)


@app.post("/api/matches/{match_id}/simulate")
async def simulate_match(match_id: str):

    db = SessionLocal()

    try:
        match = db.query(Match).filter(
            Match.id == match_id
        ).first()

        if not match:
            raise HTTPException(
                status_code=404,
                detail="Match not found"
            )

        if match.status == "completed":
            raise HTTPException(
                status_code=400,
                detail="Match is completed"
            )

    finally:
        db.close()

    existing_task = simulation_tasks.get(match_id)

    if existing_task and not existing_task.done():
        return {
            "message": "Simulation is already running",
            "match_id": match_id
        }

    task = asyncio.create_task(
        run_simulation(match_id)
    )

    simulation_tasks[match_id] = task

    return {
        "message": "Simulation started",
        "match_id": match_id,
        "interval_seconds": 3
    }


# =========================
# WEBSOCKET
# =========================

@app.websocket("/ws")
async def websocket_endpoint(
    websocket: WebSocket,
    matchId: str,
    since: int = 0
):

    await websocket.accept()

    async with get_match_lock(matchId):

        db = SessionLocal()

        try:
            match = db.query(Match).filter(
                Match.id == matchId
            ).first()

            if not match:
                await websocket.close(code=1008)
                return

            missed_balls = db.query(Ball).filter(
                Ball.match_id == matchId,
                Ball.seq > since
            ).order_by(Ball.seq).all()

            for ball in missed_balls:

                await websocket.send_json({
                    "type": "ball",
                    "seq": ball.seq,
                    "runs": ball.runs,
                    "wicket": bool(ball.wicket),
                    "commentary": ball.commentary
                })

            connections.setdefault(
                matchId,
                set()
            ).add(websocket)

        finally:
            db.close()

    try:
        while True:
            await websocket.receive_text()

    except WebSocketDisconnect:
        pass

    finally:
        connections.get(
            matchId,
            set()
        ).discard(websocket)
from ai_assistant import router as ai_router
app.include_router(ai_router)
from init_db import initialize_database

@app.on_event("startup")
async def startup_database():
    initialize_database()

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)
