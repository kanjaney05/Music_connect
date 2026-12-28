import os
import json
from datetime import date, datetime, time, timedelta, timezone
from pathlib import Path
from typing import Optional
from urllib.error import HTTPError, URLError
from urllib.parse import quote
from urllib.request import urlopen

import jwt
from passlib.context import CryptContext
from fastapi import Depends, FastAPI, Header, HTTPException, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, Response
from fastapi.staticfiles import StaticFiles
from sqlalchemy import delete, func, inspect, or_, select, text, update
from sqlalchemy.orm import Session

from .database import Base, engine, get_db
from .models import AudienceInvitation, AvailabilitySlot, CommunityEvent, PerformanceRequest, ServiceProfile, ServiceProviderRating, SupportIssue, User
from .models import AudienceInvitation, AvailabilitySlot, BandMember, CommunityEvent, PerformanceRequest, ServiceProfile, ServiceProviderRating, SupportIssue, User
from .schemas import (
    AvailabilityCalendarRead,
    AvailabilityDayRead,
    AvailabilitySlotCreate,
    AvailabilitySlotUpdate,
    AvailabilitySlotRead,
    AudienceInvitationCreate,
    AudienceInvitationRead,
    ApiMessage,
    AuthLoginRequest,
    AuthRegisterRequest,
    AuthTokenResponse,
    AuthUserRead,
    AuthResetPasswordRequest,
    CommunityEventCreate,
    CommunityEventRead,
    DashboardResponse,
    PerformanceRequestCreate,
    PerformanceRequestAccept,
    PerformanceRequestRead,
    ServiceProfileCreate,
    ServiceProfileRead,
    ServiceProviderRatingCreate,
    ServiceProviderRatingRead,
    ServiceProfileUpsert,
    SupportIssueCreate,
    SupportIssueRead,
    SupportIssueReplyUpdate,
    ZipLookupRead,
)

app = FastAPI(title="Music Connect API", version="1.0.0")

ADMIN_EMAIL = "kanjaney05@gmail.com"
ADMIN_INITIAL_PASSWORD = os.environ.get("MUSIC_CONNECT_ADMIN_PASSWORD", "MusicConnectAdmin@2026")
ALLOWED_ROLES = {"ADMIN", "SERV-PROVIDER", "CONSUMER"}
JWT_ALGORITHM = "HS256"
JWT_EXPIRATION_MINUTES = 24 * 60
AVAILABILITY_WINDOW_DAYS = 30
PASSWORD_CONTEXT = CryptContext(schemes=["pbkdf2_sha256"], deprecated="auto")
FRONTEND_DIST_DIR = Path(__file__).resolve().parents[2] / "frontend" / "dist"


def load_environment_file() -> None:
    env_path = Path(__file__).resolve().parents[1] / ".env"
    if not env_path.exists():
        return

    for raw_line in env_path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue

        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


load_environment_file()
JWT_SECRET = os.environ.get("MUSIC_CONNECT_JWT_SECRET", "music-connect-dev-secret")


def get_allowed_origins() -> list[str]:
    origins = os.environ.get("MUSIC_CONNECT_CORS_ORIGINS")
    if origins:
        return [origin.strip() for origin in origins.split(",") if origin.strip()]

    return ["http://localhost:5173"]

app.add_middleware(
    CORSMiddleware,
    allow_origins=get_allowed_origins(),
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.on_event("startup")
def startup_event() -> None:
    Base.metadata.create_all(bind=engine)
    ensure_user_columns()
    ensure_service_profile_columns()
    ensure_availability_slot_columns()
    ensure_performance_request_columns()
    ensure_optional_performance_request_provider()
    ensure_audience_invitation_columns()
    with Session(engine) as session:
        ensure_admin_user(session)
        backfill_service_profiles(session)
        service_count = session.scalar(select(func.count()).select_from(ServiceProfile)) or 0
        event_count = session.scalar(select(func.count()).select_from(CommunityEvent)) or 0
        request_count = session.scalar(select(func.count()).select_from(PerformanceRequest)) or 0
        if service_count == 0:
            session.add_all(
                [
                    ServiceProfile(
                        full_name="Ava Morgan",
                        instrument="Piano",
                        city="Brooklyn, NY",
                        state="NY",
                        bio="Classically trained pianist available for community dinners, library evenings, and youth showcases.",
                        rate="$180 per event",
                        phone="(555) 013-2048",
                        email="ava@example.com",
                        contact="(555) 013-2048 | ava@example.com",
                        preferred_event_type="Community celebration",
                        preferred_contact_method="email",
                        available_weekends=True,
                    ),
                    ServiceProfile(
                        full_name="Noah Patel",
                        instrument="Violin",
                        city="Jersey City, NJ",
                        state="NJ",
                        bio="Warm solo violin sets for neighborhood markets, nonprofit galas, and outdoor gatherings.",
                        rate="$150 per event",
                        phone="(555) 015-7781",
                        email="noah@example.com",
                        contact="(555) 015-7781 | noah@example.com",
                        preferred_event_type="Wedding",
                        preferred_contact_method="phone",
                        available_weekends=True,
                    ),
                ]
            )
        if event_count == 0:
            session.add_all(
                [
                    CommunityEvent(
                        title="Sunset Community Picnic",
                        organizer="Greenfield Block Association",
                        location="Riverside Park",
                        event_date="2026-08-14",
                        requested_instruments="Piano, acoustic guitar",
                        description="We are looking for relaxed live music to open the picnic and close the evening on a calm note.",
                        contact="events@greenfield.org",
                        status="Open",
                    ),
                    CommunityEvent(
                        title="Library Family Night",
                        organizer="Westside Library",
                        location="Westside Library Hall",
                        event_date="2026-08-22",
                        requested_instruments="Piano, strings",
                        description="A welcoming performance slot for families, storytelling, and a short community singalong.",
                        contact="library@westside.org",
                        status="Open",
                    ),
                ]
            )
        if request_count == 0:
            session.add(
                PerformanceRequest(
                    requester_email="",
                    event_type="Community celebration",
                    other_event="",
                    musician_id=1,
                    preferred_instrument="Piano",
                    event_datetime="2026-08-30T18:00",
                    notes="Please bring a light acoustic set for the opening hour.",
                )
            )
        session.commit()


def ensure_admin_user(session: Session) -> None:
    admin = session.scalar(select(User).where(User.email == ADMIN_EMAIL))
    if admin is None:
        session.add(
            User(
                email=ADMIN_EMAIL,
                role="ADMIN",
                password_hash=hash_password(ADMIN_INITIAL_PASSWORD),
            )
        )
        session.commit()
        return

    if admin.role != "ADMIN":
        admin.role = "ADMIN"

    if not admin.password_hash.strip():
        admin.password_hash = hash_password(ADMIN_INITIAL_PASSWORD)

    session.commit()


def ensure_user_columns() -> None:
    inspector = inspect(engine)
    if not inspector.has_table("users"):
        return

    existing_columns = {column["name"] for column in inspector.get_columns("users")}
    with engine.begin() as connection:
        if "password_hash" not in existing_columns:
            connection.execute(text("ALTER TABLE users ADD COLUMN password_hash VARCHAR(255) NOT NULL DEFAULT ''"))


def hash_password(password: str) -> str:
    return PASSWORD_CONTEXT.hash(password)


def verify_password(plain_password: str, password_hash: str) -> bool:
    if not password_hash.strip():
        return False

    return PASSWORD_CONTEXT.verify(plain_password, password_hash)


def ensure_service_profile_columns() -> None:
    inspector = inspect(engine)
    if not inspector.has_table("service_profiles"):
        return

    existing_columns = {column["name"] for column in inspector.get_columns("service_profiles")}
    with engine.begin() as connection:
        if "owner_email" not in existing_columns:
            connection.execute(text("ALTER TABLE service_profiles ADD COLUMN owner_email VARCHAR(180) NOT NULL DEFAULT ''"))
        if "zip_code" not in existing_columns:
            connection.execute(text("ALTER TABLE service_profiles ADD COLUMN zip_code VARCHAR(20) NOT NULL DEFAULT ''"))
        if "state" not in existing_columns:
            connection.execute(text("ALTER TABLE service_profiles ADD COLUMN state VARCHAR(80) NOT NULL DEFAULT ''"))
        if "phone" not in existing_columns:
            connection.execute(text("ALTER TABLE service_profiles ADD COLUMN phone VARCHAR(40) NOT NULL DEFAULT ''"))
        if "email" not in existing_columns:
            connection.execute(text("ALTER TABLE service_profiles ADD COLUMN email VARCHAR(180) NOT NULL DEFAULT ''"))
        if "preferred_event_type" not in existing_columns:
            connection.execute(text("ALTER TABLE service_profiles ADD COLUMN preferred_event_type VARCHAR(120) NOT NULL DEFAULT 'Any event'"))
        if "preferred_contact_method" not in existing_columns:
            connection.execute(text("ALTER TABLE service_profiles ADD COLUMN preferred_contact_method VARCHAR(20) NOT NULL DEFAULT 'email'"))
        if "travel_buffer_minutes" not in existing_columns:
            connection.execute(text("ALTER TABLE service_profiles ADD COLUMN travel_buffer_minutes INTEGER NOT NULL DEFAULT 120"))
        if "is_band" not in existing_columns:
            connection.execute(text("ALTER TABLE service_profiles ADD COLUMN is_band BOOLEAN NOT NULL DEFAULT 0"))
        if "band_name" not in existing_columns:
            connection.execute(text("ALTER TABLE service_profiles ADD COLUMN band_name VARCHAR(160) NOT NULL DEFAULT ''"))


def ensure_band_members_table() -> None:
    Base.metadata.create_all(bind=engine, tables=[BandMember.__table__])
    ensure_band_members_table()


def ensure_availability_slot_columns() -> None:
    inspector = inspect(engine)
    if not inspector.has_table("availability_slots"):
        return

    existing_columns = {column["name"] for column in inspector.get_columns("availability_slots")}
    with engine.begin() as connection:
        if "is_reserved" not in existing_columns:
            connection.execute(text("ALTER TABLE availability_slots ADD COLUMN is_reserved BOOLEAN NOT NULL DEFAULT 0"))
        if "reserved_by_request_id" not in existing_columns:
            connection.execute(text("ALTER TABLE availability_slots ADD COLUMN reserved_by_request_id INTEGER"))
        if "reserved_at" not in existing_columns:
            connection.execute(text("ALTER TABLE availability_slots ADD COLUMN reserved_at DATETIME"))


def ensure_performance_request_columns() -> None:
    inspector = inspect(engine)
    if not inspector.has_table("performance_requests"):
        return

    existing_columns = {column["name"] for column in inspector.get_columns("performance_requests")}
    with engine.begin() as connection:
        if "requester_email" not in existing_columns:
            connection.execute(text("ALTER TABLE performance_requests ADD COLUMN requester_email VARCHAR(180) NOT NULL DEFAULT ''"))
        if "preferred_instrument" not in existing_columns:
            connection.execute(text("ALTER TABLE performance_requests ADD COLUMN preferred_instrument VARCHAR(80) NOT NULL DEFAULT ''"))
        if "accepted_at" not in existing_columns:
            connection.execute(text("ALTER TABLE performance_requests ADD COLUMN accepted_at DATETIME"))


def ensure_audience_invitation_columns() -> None:
    inspector = inspect(engine)
    if not inspector.has_table("audience_invitations"):
        return

    existing_columns = {column["name"] for column in inspector.get_columns("audience_invitations")}
    with engine.begin() as connection:
        if "audience_phone" not in existing_columns:
            connection.execute(text("ALTER TABLE audience_invitations ADD COLUMN audience_phone VARCHAR(40) NOT NULL DEFAULT ''"))
        if "approval_status" not in existing_columns:
            connection.execute(text("ALTER TABLE audience_invitations ADD COLUMN approval_status VARCHAR(20) NOT NULL DEFAULT 'Pending'"))
        if "ticket_token" not in existing_columns:
            connection.execute(text("ALTER TABLE audience_invitations ADD COLUMN ticket_token VARCHAR(80) NOT NULL DEFAULT ''"))


def ensure_optional_performance_request_provider() -> None:
    inspector = inspect(engine)
    if not inspector.has_table("performance_requests"):
        return

    musician_column = next(column for column in inspector.get_columns("performance_requests") if column["name"] == "musician_id")
    if musician_column["nullable"]:
        return

    with engine.begin() as connection:
        connection.execute(text("PRAGMA foreign_keys=OFF"))
        connection.execute(text("ALTER TABLE performance_requests RENAME TO performance_requests_old"))
        connection.execute(
            text(
                "CREATE TABLE performance_requests ("
                "id INTEGER NOT NULL PRIMARY KEY, "
                "event_type VARCHAR(120) NOT NULL, "
                "other_event VARCHAR(120) NOT NULL DEFAULT '', "
                "requester_email VARCHAR(180) NOT NULL DEFAULT '', "
                "musician_id INTEGER, "
                "preferred_instrument VARCHAR(80) NOT NULL DEFAULT '', "
                "event_datetime VARCHAR(40) NOT NULL, "
                "notes TEXT NOT NULL DEFAULT '', "
                "accepted_at DATETIME, "
                "created_at DATETIME NOT NULL, "
                "FOREIGN KEY(musician_id) REFERENCES service_profiles (id)"
                ")"
            )
        )
        connection.execute(
            text(
                "INSERT INTO performance_requests "
                "(id, event_type, other_event, requester_email, musician_id, preferred_instrument, event_datetime, notes, accepted_at, created_at) "
                "SELECT id, event_type, other_event, requester_email, musician_id, preferred_instrument, event_datetime, notes, accepted_at, created_at "
                "FROM performance_requests_old"
            )
        )
        connection.execute(text("DROP TABLE performance_requests_old"))
        connection.execute(text("CREATE INDEX IF NOT EXISTS ix_performance_requests_id ON performance_requests (id)"))
        connection.execute(text("CREATE INDEX IF NOT EXISTS ix_performance_requests_requester_email ON performance_requests (requester_email)"))
        connection.execute(text("PRAGMA foreign_keys=ON"))


def backfill_service_profiles(session: Session) -> None:
    profiles = session.scalars(select(ServiceProfile)).all()
    for profile in profiles:
        if not profile.zip_code.strip():
            if "Brooklyn" in profile.city:
                profile.zip_code = "11201"
            elif "Jersey City" in profile.city:
                profile.zip_code = "07302"

        location = lookup_zip_location(profile.zip_code)
        if location:
            profile.city = location["city"]
            profile.state = location["state"]

        if not profile.state.strip():
            if "Brooklyn" in profile.city:
                profile.state = "NY"
            elif "Jersey City" in profile.city:
                profile.state = "NJ"
            else:
                profile.state = "NY"

        if not profile.phone.strip() or not profile.email.strip():
            contact_parts = [part.strip() for part in profile.contact.split('|')]
            if len(contact_parts) >= 2:
                if not profile.phone.strip():
                    profile.phone = contact_parts[0]
                if not profile.email.strip():
                    profile.email = contact_parts[-1]
            else:
                if not profile.phone.strip():
                    profile.phone = '(555) 000-0000'
                if not profile.email.strip():
                    profile.email = contact_parts[0] if '@' in contact_parts[0] else 'musician@example.com'

        if not profile.preferred_event_type.strip():
            profile.preferred_event_type = 'Any event'

        if profile.preferred_contact_method.strip().lower() not in {'email', 'phone'}:
            profile.preferred_contact_method = 'email'


def normalize_email(email: str) -> str:
    return email.strip().lower()


def normalize_zip_code(zip_code: str) -> str:
    return zip_code.strip()


def lookup_zip_location(zip_code: str) -> Optional[dict[str, str]]:
    normalized_zip = normalize_zip_code(zip_code)
    zip_digits = "".join(character for character in normalized_zip if character.isdigit())
    if len(zip_digits) < 5:
        return None

    lookup_zip = zip_digits[:5]
    url = f"https://api.zippopotam.us/us/{quote(lookup_zip)}"
    try:
        with urlopen(url, timeout=5) as response:
            if getattr(response, "status", 200) != 200:
                return None
            payload = json.loads(response.read().decode("utf-8"))
    except (HTTPError, URLError, TimeoutError, ValueError, json.JSONDecodeError):
        return None

    places = payload.get("places")
    if not places:
        return None

    first_place = places[0]
    city = str(first_place.get("place name", "")).strip()
    state = str(first_place.get("state abbreviation", "")).strip()
    if not city or not state:
        return None

    return {"zip_code": lookup_zip, "city": city, "state": state}


@app.get("/api/zip-lookup/{zip_code}", response_model=ZipLookupRead)
def zip_lookup(zip_code: str) -> ZipLookupRead:
    location = lookup_zip_location(zip_code)
    if location is None:
        raise HTTPException(status_code=404, detail="Zip code not found")

    return ZipLookupRead(**location)


def get_timezone_label() -> str:
    tz_name = datetime.now().astimezone().tzname()
    return tz_name or "Local time"


def get_calendar_window(days: int = AVAILABILITY_WINDOW_DAYS) -> tuple[date, date]:
    safe_days = max(1, min(days, AVAILABILITY_WINDOW_DAYS))
    start_date = datetime.now().date()
    end_date = start_date + timedelta(days=safe_days - 1)
    return start_date, end_date


def normalize_slot_datetime(value: datetime) -> datetime:
    if value.tzinfo is not None:
        return value.astimezone(timezone.utc).replace(tzinfo=None, second=0, microsecond=0)

    return value.replace(second=0, microsecond=0)


def find_conflicting_slot(
    db: Session,
    provider_id: int,
    starts_at: datetime,
    ends_at: datetime,
    travel_buffer_minutes: int,
    ignore_slot_id: Optional[int] = None,
) -> Optional[AvailabilitySlot]:
    existing_slots = db.scalars(
        select(AvailabilitySlot)
        .where(AvailabilitySlot.service_profile_id == provider_id)
        .order_by(AvailabilitySlot.starts_at.asc())
    ).all()
    buffer_delta = timedelta(minutes=max(travel_buffer_minutes, 0))

    for slot in existing_slots:
        if ignore_slot_id is not None and slot.id == ignore_slot_id:
            continue

        if starts_at < slot.ends_at + buffer_delta and ends_at > slot.starts_at - buffer_delta:
            return slot

    return None


def build_availability_calendar(
    db: Session,
    provider_id: int,
    travel_buffer_minutes: int,
    days: int = AVAILABILITY_WINDOW_DAYS,
    include_reserved: bool = True,
) -> AvailabilityCalendarRead:
    start_date, end_date = get_calendar_window(days)
    window_start = datetime.combine(start_date, time.min)
    window_end = datetime.combine(end_date + timedelta(days=1), time.min)

    statement = (
        select(AvailabilitySlot)
        .where(AvailabilitySlot.service_profile_id == provider_id)
        .where(AvailabilitySlot.starts_at >= window_start)
        .where(AvailabilitySlot.starts_at < window_end)
        .order_by(AvailabilitySlot.starts_at.asc())
    )
    if not include_reserved:
        statement = statement.where(AvailabilitySlot.is_reserved.is_(False))

    slots = list(db.scalars(statement))

    slots_by_day: dict[str, list[AvailabilitySlotRead]] = {}
    for slot in slots:
        day_key = slot.starts_at.date().isoformat()
        slots_by_day.setdefault(day_key, []).append(AvailabilitySlotRead.model_validate(slot))

    days_payload: list[AvailabilityDayRead] = []
    for offset in range((end_date - start_date).days + 1):
        day = start_date + timedelta(days=offset)
        day_key = day.isoformat()
        days_payload.append(AvailabilityDayRead(date=day_key, slots=slots_by_day.get(day_key, [])))

    return AvailabilityCalendarRead(
        provider_id=provider_id,
        travel_buffer_minutes=travel_buffer_minutes,
        timezone_label=get_timezone_label(),
        from_date=start_date.isoformat(),
        to_date=end_date.isoformat(),
        days=days_payload,
    )


def escape_ical_text(value: str) -> str:
    return (
        str(value or '')
        .replace('\\', '\\\\')
        .replace(';', '\\;')
        .replace(',', '\\,')
        .replace('\r\n', '\\n')
        .replace('\n', '\\n')
        .replace('\r', '\\n')
    )


def format_ical_datetime(value: datetime) -> str:
    return value.strftime('%Y%m%dT%H%M%S')


def build_performance_ical(slot: AvailabilitySlot, performance_request: PerformanceRequest, provider: ServiceProfile) -> str:
    event_label = performance_request.event_type
    if performance_request.event_type == 'Other event' and performance_request.other_event:
        event_label = performance_request.other_event

    description_parts = [
        f'Event type: {event_label}',
        f'Preferred instrument: {performance_request.preferred_instrument or provider.instrument}',
        f'Consumer email: {performance_request.requester_email}',
        f'Provider: {provider.full_name}',
    ]
    if performance_request.notes:
        description_parts.append(f'Request notes: {performance_request.notes}')

    uid = f'music-connect-performance-{slot.id}@music-connect.local'
    description = escape_ical_text('\n'.join(description_parts))
    lines = [
        'BEGIN:VCALENDAR',
        'VERSION:2.0',
        'PRODID:-//Music Connect//Performance Schedule//EN',
        'CALSCALE:GREGORIAN',
        'METHOD:PUBLISH',
        'BEGIN:VEVENT',
        f'UID:{uid}',
        f'DTSTAMP:{format_ical_datetime(datetime.utcnow())}Z',
        f'DTSTART:{format_ical_datetime(slot.starts_at)}',
        f'DTEND:{format_ical_datetime(slot.ends_at)}',
        f'SUMMARY:{escape_ical_text(f"Music Connect performance - {event_label}")}',
        f'DESCRIPTION:{description}',
        f'ORGANIZER;CN={escape_ical_text(provider.full_name)}:mailto:{provider.email}',
        'END:VEVENT',
        'END:VCALENDAR',
    ]
    return '\r\n'.join(lines) + '\r\n'


def create_access_token(user: User) -> str:
    expires_at = datetime.now(timezone.utc) + timedelta(minutes=JWT_EXPIRATION_MINUTES)
    payload = {
        "sub": user.email,
        "role": user.role,
        "uid": user.id,
        "exp": expires_at,
        "iat": datetime.now(timezone.utc),
    }
    return jwt.encode(payload, JWT_SECRET, algorithm=JWT_ALGORITHM)


def serialize_user(user: User) -> AuthUserRead:
    return AuthUserRead.model_validate(user)


def get_user_by_email(session: Session, email: str) -> Optional[User]:
    return session.scalar(select(User).where(User.email == normalize_email(email)))


def get_owned_service_profiles(session: Session, email: str) -> list[ServiceProfile]:
    normalized_email = normalize_email(email)
    statement = (
        select(ServiceProfile)
        .where((ServiceProfile.owner_email == normalized_email) | (ServiceProfile.email == normalized_email))
        .order_by(ServiceProfile.created_at.desc(), ServiceProfile.id.desc())
    )
    return list(session.scalars(statement))


def get_service_profile_by_email(session: Session, email: str) -> Optional[ServiceProfile]:
    profiles = get_owned_service_profiles(session, email)
    return profiles[0] if profiles else None


def get_owned_service_profile(session: Session, email: str, profile_id: Optional[int] = None) -> Optional[ServiceProfile]:
    normalized_email = normalize_email(email)
    statement = select(ServiceProfile).where(
        (ServiceProfile.owner_email == normalized_email) | (ServiceProfile.email == normalized_email)
    )
    if profile_id is not None:
        statement = statement.where(ServiceProfile.id == profile_id)
    else:
        statement = statement.order_by(ServiceProfile.created_at.desc(), ServiceProfile.id.desc())

    return session.scalar(statement)


def require_owned_service_profile(session: Session, email: str, profile_id: int) -> ServiceProfile:
    profile = get_owned_service_profile(session, email, profile_id)
    if profile is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Service profile not found")

    return profile


def apply_service_profile_payload(profile: ServiceProfile, data: dict[str, object], owner_email: str) -> ServiceProfile:
    normalized_email = normalize_email(owner_email)
    raw_zip_code = str(data.get("zip_code") or "")
    normalized_zip_code = normalize_zip_code(raw_zip_code)
    location = lookup_zip_location(normalized_zip_code)
    if location is None:
        raise HTTPException(status_code=400, detail="Enter a valid zip code to load the city and state.")

    profile.owner_email = normalized_email
    profile.full_name = data["full_name"]  # type: ignore[index]
    profile.instrument = data["instrument"]  # type: ignore[index]
    profile.zip_code = normalized_zip_code
    profile.city = location["city"]
    profile.state = location["state"]
    profile.phone = data["phone"]  # type: ignore[index]
    profile.email = normalized_email
    profile.contact = f"{data['phone']} | {normalized_email}"
    profile.bio = data.get("bio") or "Community musician available for local events."
    profile.rate = data.get("rate") or "Available upon request"
    profile.preferred_event_type = data.get("preferred_event_type", "Any event")
    profile.preferred_contact_method = data.get("preferred_contact_method", "email")
    profile.available_weekends = data.get("available_weekends", True)
    profile.travel_buffer_minutes = data.get("travel_buffer_minutes", 120)
    profile.is_band = data.get("is_band", False)
    profile.band_name = data.get("band_name", "") if profile.is_band else ""
    profile.band_members.clear()
    for member_data in data.get("band_members", []) if profile.is_band else []:
        profile.band_members.append(BandMember(**member_data))
    return profile


def remove_service_profile_dependencies(session: Session, profile_id: int) -> None:
    session.execute(delete(AvailabilitySlot).where(AvailabilitySlot.service_profile_id == profile_id))
    session.execute(delete(PerformanceRequest).where(PerformanceRequest.musician_id == profile_id))


def get_current_user(
    db: Session = Depends(get_db),
    authorization: Optional[str] = Header(default=None, alias="Authorization"),
) -> User:
    if not authorization:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Missing bearer token")

    token_prefix = "Bearer "
    if not authorization.startswith(token_prefix):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid authorization scheme")

    token = authorization[len(token_prefix) :].strip()
    try:
        payload = jwt.decode(token, JWT_SECRET, algorithms=[JWT_ALGORITHM])
    except jwt.ExpiredSignatureError as exc:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Token expired") from exc
    except jwt.InvalidTokenError as exc:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid token") from exc

    email = payload.get("sub")
    if not email:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid token payload")

    user = get_user_by_email(db, email)
    if user is None:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Unknown user")

    return user


def require_roles(*allowed_roles: str):
    def dependency(user: User = Depends(get_current_user)) -> User:
        if user.role == "ADMIN":
            return user

        if user.role not in allowed_roles:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="You do not have access to this resource")

        return user

    return dependency


def require_service_provider(user: User = Depends(get_current_user)) -> User:
    if user.role != "SERV-PROVIDER":
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Only service providers can manage service profiles")

    return user


@app.get("/api/health", response_model=ApiMessage)
def health() -> ApiMessage:
    return ApiMessage(message="Music Connect API is running")


@app.post("/api/auth/register", response_model=AuthTokenResponse, status_code=201)
def register_user(payload: AuthRegisterRequest, db: Session = Depends(get_db)) -> AuthTokenResponse:
    normalized_email = normalize_email(payload.email)
    requested_role = payload.role.upper()
    password_hash = hash_password(payload.password)

    if requested_role not in ALLOWED_ROLES:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Unsupported role")

    if normalized_email == ADMIN_EMAIL:
        role = "ADMIN"
    elif requested_role == "ADMIN":
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Only the admin email can register as ADMIN")
    else:
        role = requested_role

    user = get_user_by_email(db, normalized_email)
    if user is None:
        user = User(email=normalized_email, role=role, password_hash=password_hash)
        db.add(user)
    else:
        user.role = role
        user.password_hash = password_hash

    db.commit()
    db.refresh(user)
    token = create_access_token(user)
    user_data = serialize_user(user)
    return AuthTokenResponse(**user_data.model_dump(), access_token=token)


@app.post("/api/auth/login", response_model=AuthTokenResponse)
def login_user(payload: AuthLoginRequest, db: Session = Depends(get_db)) -> AuthTokenResponse:
    normalized_email = normalize_email(payload.email)
    user = get_user_by_email(db, normalized_email)
    if user is None:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Unknown user")

    if normalized_email == ADMIN_EMAIL:
        user.role = "ADMIN"
        db.commit()
        db.refresh(user)

    if not verify_password(payload.password, user.password_hash):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid email or password")

    token = create_access_token(user)
    user_data = serialize_user(user)
    return AuthTokenResponse(**user_data.model_dump(), access_token=token)


@app.post("/api/auth/reset-password", response_model=ApiMessage)
def reset_password(payload: AuthResetPasswordRequest, db: Session = Depends(get_db)) -> ApiMessage:
    normalized_email = normalize_email(payload.email)
    requested_role = payload.role.upper()

    if requested_role not in ALLOWED_ROLES:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Unsupported role")

    if normalized_email == ADMIN_EMAIL and requested_role != "ADMIN":
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Admin email must use ADMIN profile type")

    if normalized_email != ADMIN_EMAIL and requested_role == "ADMIN":
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Only the admin email can reset an ADMIN account")

    user = get_user_by_email(db, normalized_email)

    if user is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Unknown user")

    if user.role != requested_role:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Account role mismatch. This email is registered as {user.role}.",
        )

    user.password_hash = hash_password(payload.password)
    db.commit()

    return ApiMessage(message="Password updated. You can sign in with your new password.")


@app.get("/api/auth/me", response_model=AuthUserRead)
def read_current_user(user: User = Depends(get_current_user)) -> User:
    return user


@app.get("/api/dashboard", response_model=DashboardResponse)
def dashboard(
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> DashboardResponse:
    musician_count = db.scalar(select(func.count()).select_from(ServiceProfile)) or 0
    event_count = db.scalar(select(func.count()).select_from(CommunityEvent)) or 0
    request_count = db.scalar(select(func.count()).select_from(PerformanceRequest)) or 0
    return DashboardResponse(
        musician_count=musician_count,
        event_count=event_count,
        request_count=request_count,
        community_impact_score=musician_count * 12 + event_count * 8 + request_count * 10,
    )


@app.get("/api/support-issues", response_model=list[SupportIssueRead])
def list_support_issues_for_admin(
    db: Session = Depends(get_db),
    user: User = Depends(require_roles("ADMIN")),
) -> list[SupportIssue]:
    statement = select(SupportIssue).order_by(SupportIssue.created_at.desc(), SupportIssue.id.desc())
    return list(db.scalars(statement))


@app.get("/api/support-issues/me", response_model=list[SupportIssueRead])
def list_my_support_issues(
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> list[SupportIssue]:
    if user.role == "ADMIN":
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Admin should use the issues inbox")

    statement = (
        select(SupportIssue)
        .where(SupportIssue.user_email == normalize_email(user.email))
        .order_by(SupportIssue.created_at.desc(), SupportIssue.id.desc())
    )
    return list(db.scalars(statement))


@app.post("/api/support-issues", response_model=SupportIssueRead, status_code=201)
def create_support_issue(
    payload: SupportIssueCreate,
    db: Session = Depends(get_db),
    user: User = Depends(require_roles("CONSUMER", "SERV-PROVIDER")),
) -> SupportIssue:
    if user.role == "ADMIN":
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Admin should use the issues inbox")

    issue = SupportIssue(
        user_email=normalize_email(user.email),
        user_role=user.role,
        subject=payload.subject.strip(),
        message=payload.message.strip(),
        status="Open",
        admin_reply="",
    )
    db.add(issue)
    db.commit()
    db.refresh(issue)
    return issue


@app.put("/api/support-issues/{issue_id}/reply", response_model=SupportIssueRead)
def reply_to_support_issue(
    issue_id: int,
    payload: SupportIssueReplyUpdate,
    db: Session = Depends(get_db),
    user: User = Depends(require_roles("ADMIN")),
) -> SupportIssue:
    issue = db.get(SupportIssue, issue_id)
    if issue is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Support issue not found")

    issue.status = payload.status.strip() or issue.status
    issue.admin_reply = payload.admin_reply.strip()
    db.commit()
    db.refresh(issue)
    return issue


@app.get("/api/musicians", response_model=list[ServiceProfileRead])
def list_musicians(
    db: Session = Depends(get_db),
    user: User = Depends(require_roles("CONSUMER")),
) -> list[ServiceProfile]:
    statement = select(ServiceProfile).order_by(ServiceProfile.created_at.desc())
    return list(db.scalars(statement))


@app.get("/api/services", response_model=list[ServiceProfileRead])
def list_services(
    db: Session = Depends(get_db),
    user: User = Depends(require_roles("CONSUMER")),
) -> list[ServiceProfile]:
    statement = select(ServiceProfile).order_by(ServiceProfile.created_at.desc())
    return list(db.scalars(statement))


@app.post("/api/musicians", response_model=ServiceProfileRead, status_code=201)
def create_musician(
    payload: ServiceProfileCreate,
    db: Session = Depends(get_db),
    user: User = Depends(require_roles("SERV-PROVIDER", "ADMIN")),
) -> ServiceProfile:
    musician = build_musician(payload)
    musician.owner_email = normalize_email(user.email)
    db.add(musician)
    db.commit()
    db.refresh(musician)
    return musician


@app.post("/api/services", response_model=ServiceProfileRead, status_code=201)
def create_service(
    payload: ServiceProfileCreate,
    db: Session = Depends(get_db),
    user: User = Depends(require_roles("SERV-PROVIDER")),
) -> ServiceProfile:
    musician = build_musician(payload)
    db.add(musician)
    db.commit()
    db.refresh(musician)
    return musician


@app.get("/api/service-profile/me", response_model=ServiceProfileRead)
def read_own_service_profile(
    db: Session = Depends(get_db),
    user: User = Depends(require_service_provider),
) -> ServiceProfile:
    profile = get_service_profile_by_email(db, user.email)
    if profile is None:
        raise HTTPException(status_code=404, detail="Service profile not found")

    return profile


@app.put("/api/service-profile/me", response_model=ServiceProfileRead)
def upsert_own_service_profile(
    payload: ServiceProfileUpsert,
    db: Session = Depends(get_db),
    user: User = Depends(require_service_provider),
) -> ServiceProfile:
    profile = get_service_profile_by_email(db, user.email)

    if profile is None:
        profile = ServiceProfile()
        db.add(profile)

    apply_service_profile_payload(profile, payload.model_dump(), user.email)

    db.commit()
    db.refresh(profile)
    return profile


@app.get("/api/service-profiles/me", response_model=list[ServiceProfileRead])
def list_own_service_profiles(
    db: Session = Depends(get_db),
    user: User = Depends(require_service_provider),
) -> list[ServiceProfile]:
    return get_owned_service_profiles(db, user.email)


@app.post("/api/service-profiles/me", response_model=ServiceProfileRead, status_code=201)
def create_own_service_profile(
    payload: ServiceProfileUpsert,
    db: Session = Depends(get_db),
    user: User = Depends(require_service_provider),
) -> ServiceProfile:
    profile = ServiceProfile()
    db.add(profile)
    apply_service_profile_payload(profile, payload.model_dump(), user.email)
    db.commit()
    db.refresh(profile)
    return profile


@app.put("/api/service-profiles/me/{profile_id}", response_model=ServiceProfileRead)
def update_own_service_profile_by_id(
    profile_id: int,
    payload: ServiceProfileUpsert,
    db: Session = Depends(get_db),
    user: User = Depends(require_service_provider),
) -> ServiceProfile:
    profile = require_owned_service_profile(db, user.email, profile_id)
    apply_service_profile_payload(profile, payload.model_dump(), user.email)
    db.commit()
    db.refresh(profile)
    return profile


@app.delete("/api/service-profiles/me/{profile_id}", response_model=ApiMessage)
def delete_own_service_profile(
    profile_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(require_service_provider),
) -> ApiMessage:
    profile = require_owned_service_profile(db, user.email, profile_id)
    remove_service_profile_dependencies(db, profile.id)
    db.delete(profile)
    db.commit()
    return ApiMessage(message="Service profile deleted")


@app.get("/api/service-profile/me/availability-calendar", response_model=AvailabilityCalendarRead)
def read_own_availability_calendar(
    days: int = AVAILABILITY_WINDOW_DAYS,
    db: Session = Depends(get_db),
    user: User = Depends(require_service_provider),
) -> AvailabilityCalendarRead:
    profile = get_service_profile_by_email(db, user.email)
    if profile is None:
        raise HTTPException(status_code=404, detail="Service profile not found")

    return build_availability_calendar(db, profile.id, profile.travel_buffer_minutes, days=days)


@app.get("/api/service-profiles/me/{profile_id}/availability-calendar", response_model=AvailabilityCalendarRead)
def read_own_availability_calendar_by_profile_id(
    profile_id: int,
    days: int = AVAILABILITY_WINDOW_DAYS,
    db: Session = Depends(get_db),
    user: User = Depends(require_service_provider),
) -> AvailabilityCalendarRead:
    profile = require_owned_service_profile(db, user.email, profile_id)

    return build_availability_calendar(db, profile.id, profile.travel_buffer_minutes, days=days)


@app.get("/api/service-profiles/me/{profile_id}/availability/{slot_id}.ics")
def download_reserved_performance_ical(
    profile_id: int,
    slot_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(require_service_provider),
) -> Response:
    profile = require_owned_service_profile(db, user.email, profile_id)
    slot = db.get(AvailabilitySlot, slot_id)
    if slot is None or slot.service_profile_id != profile.id:
        raise HTTPException(status_code=404, detail="Availability slot not found")
    if not slot.is_reserved or not slot.reserved_by_request_id:
        raise HTTPException(status_code=400, detail="Only reserved performance slots have calendar events")

    performance_request = db.get(PerformanceRequest, slot.reserved_by_request_id)
    if performance_request is None:
        raise HTTPException(status_code=404, detail="Scheduled performance request not found")

    event_label = performance_request.event_type
    if performance_request.event_type == "Other event" and performance_request.other_event:
        event_label = performance_request.other_event
    filename = f"music-connect-{event_label.lower().replace(' ', '-')}-{slot.id}.ics"
    return Response(
        content=build_performance_ical(slot, performance_request, profile),
        media_type="text/calendar",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@app.post("/api/service-profile/me/availability", response_model=AvailabilitySlotRead, status_code=201)
def create_own_availability_slot(
    payload: AvailabilitySlotCreate,
    db: Session = Depends(get_db),
    user: User = Depends(require_service_provider),
) -> AvailabilitySlot:
    profile = get_service_profile_by_email(db, user.email)
    if profile is None:
        raise HTTPException(status_code=404, detail="Create your service profile before adding availability")

    starts_at = normalize_slot_datetime(payload.starts_at)
    ends_at = normalize_slot_datetime(payload.ends_at)
    if ends_at <= starts_at:
        raise HTTPException(status_code=400, detail="End time must be after start time")

    if starts_at.date() < datetime.now().date():
        raise HTTPException(status_code=400, detail="Availability slots cannot be created in the past")

    conflicting_slot = find_conflicting_slot(db, profile.id, starts_at, ends_at, profile.travel_buffer_minutes)
    if conflicting_slot is not None:
        raise HTTPException(
            status_code=400,
            detail=(
                "This slot conflicts with existing availability. "
                f"Keep at least {profile.travel_buffer_minutes} minutes between performances."
            ),
        )

    slot = AvailabilitySlot(
        service_profile_id=profile.id,
        starts_at=starts_at,
        ends_at=ends_at,
    )
    db.add(slot)
    db.commit()
    db.refresh(slot)
    return slot


@app.post("/api/service-profiles/me/{profile_id}/availability", response_model=AvailabilitySlotRead, status_code=201)
def create_own_availability_slot_by_profile_id(
    profile_id: int,
    payload: AvailabilitySlotCreate,
    db: Session = Depends(get_db),
    user: User = Depends(require_service_provider),
) -> AvailabilitySlot:
    profile = require_owned_service_profile(db, user.email, profile_id)

    starts_at = normalize_slot_datetime(payload.starts_at)
    ends_at = normalize_slot_datetime(payload.ends_at)
    if ends_at <= starts_at:
        raise HTTPException(status_code=400, detail="End time must be after start time")

    if starts_at.date() < datetime.now().date():
        raise HTTPException(status_code=400, detail="Availability slots cannot be created in the past")

    conflicting_slot = find_conflicting_slot(db, profile.id, starts_at, ends_at, profile.travel_buffer_minutes)
    if conflicting_slot is not None:
        raise HTTPException(
            status_code=400,
            detail=(
                "This slot conflicts with existing availability. "
                f"Keep at least {profile.travel_buffer_minutes} minutes between performances."
            ),
        )

    slot = AvailabilitySlot(
        service_profile_id=profile.id,
        starts_at=starts_at,
        ends_at=ends_at,
    )
    db.add(slot)
    db.commit()
    db.refresh(slot)
    return slot


@app.put("/api/service-profile/me/availability/{slot_id}", response_model=AvailabilitySlotRead)
def update_own_availability_slot(
    slot_id: int,
    payload: AvailabilitySlotUpdate,
    db: Session = Depends(get_db),
    user: User = Depends(require_service_provider),
) -> AvailabilitySlot:
    profile = get_service_profile_by_email(db, user.email)
    if profile is None:
        raise HTTPException(status_code=404, detail="Service profile not found")

    slot = db.get(AvailabilitySlot, slot_id)
    if slot is None or slot.service_profile_id != profile.id:
        raise HTTPException(status_code=404, detail="Availability slot not found")

    if slot.is_reserved:
        raise HTTPException(status_code=400, detail="Reserved slots cannot be edited")

    starts_at = normalize_slot_datetime(payload.starts_at)
    ends_at = normalize_slot_datetime(payload.ends_at)
    if ends_at <= starts_at:
        raise HTTPException(status_code=400, detail="End time must be after start time")

    if starts_at.date() < datetime.now().date():
        raise HTTPException(status_code=400, detail="Availability slots cannot be moved to the past")

    conflicting_slot = find_conflicting_slot(
        db,
        profile.id,
        starts_at,
        ends_at,
        profile.travel_buffer_minutes,
        ignore_slot_id=slot.id,
    )
    if conflicting_slot is not None:
        raise HTTPException(
            status_code=400,
            detail=(
                "This slot conflicts with existing availability. "
                f"Keep at least {profile.travel_buffer_minutes} minutes between performances."
            ),
        )

    slot.starts_at = starts_at
    slot.ends_at = ends_at
    db.commit()
    db.refresh(slot)
    return slot


@app.put("/api/service-profiles/me/{profile_id}/availability/{slot_id}", response_model=AvailabilitySlotRead)
def update_own_availability_slot_by_profile_id(
    profile_id: int,
    slot_id: int,
    payload: AvailabilitySlotUpdate,
    db: Session = Depends(get_db),
    user: User = Depends(require_service_provider),
) -> AvailabilitySlot:
    profile = require_owned_service_profile(db, user.email, profile_id)

    slot = db.get(AvailabilitySlot, slot_id)
    if slot is None or slot.service_profile_id != profile.id:
        raise HTTPException(status_code=404, detail="Availability slot not found")

    if slot.is_reserved:
        raise HTTPException(status_code=400, detail="Reserved slots cannot be edited")

    starts_at = normalize_slot_datetime(payload.starts_at)
    ends_at = normalize_slot_datetime(payload.ends_at)
    if ends_at <= starts_at:
        raise HTTPException(status_code=400, detail="End time must be after start time")

    if starts_at.date() < datetime.now().date():
        raise HTTPException(status_code=400, detail="Availability slots cannot be moved to the past")

    conflicting_slot = find_conflicting_slot(
        db,
        profile.id,
        starts_at,
        ends_at,
        profile.travel_buffer_minutes,
        ignore_slot_id=slot.id,
    )
    if conflicting_slot is not None:
        raise HTTPException(
            status_code=400,
            detail=(
                "This slot conflicts with existing availability. "
                f"Keep at least {profile.travel_buffer_minutes} minutes between performances."
            ),
        )

    slot.starts_at = starts_at
    slot.ends_at = ends_at
    db.commit()
    db.refresh(slot)
    return slot


@app.delete("/api/service-profile/me/availability/{slot_id}", response_model=ApiMessage)
def delete_own_availability_slot(
    slot_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(require_service_provider),
) -> ApiMessage:
    profile = get_service_profile_by_email(db, user.email)
    if profile is None:
        raise HTTPException(status_code=404, detail="Service profile not found")

    slot = db.get(AvailabilitySlot, slot_id)
    if slot is None or slot.service_profile_id != profile.id:
        raise HTTPException(status_code=404, detail="Availability slot not found")

    if slot.is_reserved:
        raise HTTPException(status_code=400, detail="Reserved slots cannot be removed")

    db.delete(slot)
    db.commit()
    return ApiMessage(message="Availability slot removed")


@app.delete("/api/service-profiles/me/{profile_id}/availability/{slot_id}", response_model=ApiMessage)
def delete_own_availability_slot_by_profile_id(
    profile_id: int,
    slot_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(require_service_provider),
) -> ApiMessage:
    profile = require_owned_service_profile(db, user.email, profile_id)

    slot = db.get(AvailabilitySlot, slot_id)
    if slot is None or slot.service_profile_id != profile.id:
        raise HTTPException(status_code=404, detail="Availability slot not found")

    if slot.is_reserved:
        raise HTTPException(status_code=400, detail="Reserved slots cannot be removed")

    db.delete(slot)
    db.commit()
    return ApiMessage(message="Availability slot removed")


def build_musician(payload: ServiceProfileCreate) -> ServiceProfile:
    data = payload.model_dump()
    location = lookup_zip_location(str(data.get("zip_code") or ""))
    if location is None:
        raise HTTPException(status_code=400, detail="Enter a valid zip code to load the city and state.")
    return ServiceProfile(
        full_name=data["full_name"],
        instrument=data["instrument"],
        zip_code=normalize_zip_code(str(data.get("zip_code") or "")),
        city=location["city"],
        state=location["state"],
        bio=data.get("bio") or "Community musician available for local events.",
        rate=data.get("rate") or "Available upon request",
        phone=data["phone"],
        email=data["email"],
        contact=f"{data['phone']} | {data['email']}",
        preferred_event_type=data.get("preferred_event_type") or "Any event",
        preferred_contact_method=data.get("preferred_contact_method") or "email",
        available_weekends=data.get("available_weekends", True),
        travel_buffer_minutes=data.get("travel_buffer_minutes", 120),
    )


@app.get("/api/events", response_model=list[CommunityEventRead])
def list_events(
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> list[CommunityEvent]:
    statement = select(CommunityEvent).order_by(CommunityEvent.created_at.desc())
    return list(db.scalars(statement))


@app.get("/api/public/service-providers", response_model=list[ServiceProfileRead])
def public_service_providers(db: Session = Depends(get_db)) -> list[dict]:
    statement = select(ServiceProfile).order_by(ServiceProfile.created_at.desc())
    return [serialize_service_profile_with_rating(db, profile) for profile in db.scalars(statement)]


def serialize_service_profile_with_rating(db: Session, profile: ServiceProfile) -> dict:
    rating_summary = db.execute(
        select(func.avg(ServiceProviderRating.rating), func.count(ServiceProviderRating.id))
        .where(ServiceProviderRating.provider_id == profile.id)
    ).one()
    return {
        **{column.name: getattr(profile, column.name) for column in ServiceProfile.__table__.columns},
        "average_rating": round(float(rating_summary[0] or 0), 1),
        "rating_count": int(rating_summary[1] or 0),
    }


@app.get("/api/service-providers/{provider_id}/ratings", response_model=list[ServiceProviderRatingRead])
def list_provider_ratings(
    provider_id: int,
    db: Session = Depends(get_db),
) -> list[ServiceProviderRating]:
    if db.get(ServiceProfile, provider_id) is None:
        raise HTTPException(status_code=404, detail="Service provider not found")

    statement = (
        select(ServiceProviderRating)
        .where(ServiceProviderRating.provider_id == provider_id)
        .order_by(ServiceProviderRating.created_at.desc(), ServiceProviderRating.id.desc())
    )
    return list(db.scalars(statement))


@app.post("/api/service-providers/{provider_id}/ratings", response_model=ServiceProviderRatingRead, status_code=201)
def create_provider_rating(
    provider_id: int,
    payload: ServiceProviderRatingCreate,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> ServiceProviderRating:
    if db.get(ServiceProfile, provider_id) is None:
        raise HTTPException(status_code=404, detail="Service provider not found")

    rater_email = normalize_email(user.email)
    completed_service = db.scalar(
        select(func.count())
        .select_from(PerformanceRequest)
        .where(PerformanceRequest.musician_id == provider_id)
        .where(PerformanceRequest.requester_email == rater_email)
    ) or 0
    if completed_service == 0:
        raise HTTPException(status_code=403, detail="You can rate this provider after requesting and receiving their service.")

    existing_rating = db.scalar(
        select(ServiceProviderRating)
        .where(ServiceProviderRating.provider_id == provider_id)
        .where(ServiceProviderRating.rater_email == rater_email)
    )
    if existing_rating is not None:
        raise HTTPException(status_code=409, detail="You have already rated this service provider.")

    provider_rating = ServiceProviderRating(
        provider_id=provider_id,
        rater_email=rater_email,
        rating=payload.rating,
        message=payload.message.strip(),
    )
    db.add(provider_rating)
    db.commit()
    db.refresh(provider_rating)
    return provider_rating


@app.get("/api/public/event-requests", response_model=list[CommunityEventRead])
def public_event_requests(db: Session = Depends(get_db)) -> list[CommunityEvent]:
    statement = select(CommunityEvent).order_by(CommunityEvent.created_at.desc())
    return list(db.scalars(statement))


@app.post("/api/public/audience-invitations", response_model=AudienceInvitationRead, status_code=201)
def create_audience_invitation(
    payload: AudienceInvitationCreate,
    db: Session = Depends(get_db),
) -> AudienceInvitation:
    event = db.get(CommunityEvent, payload.event_id)
    provider = db.get(ServiceProfile, payload.provider_id)
    if event is None:
        raise HTTPException(status_code=404, detail="Event not found")
    if provider is None:
        raise HTTPException(status_code=404, detail="Service provider not found")

    invitation = AudienceInvitation(
        **payload.model_dump(),
        host_contact=event.contact,
        provider_contact=provider.email,
    )
    db.add(invitation)
    db.commit()
    db.refresh(invitation)
    return invitation


@app.get("/api/admin/audience-invitations", response_model=list[AudienceInvitationRead])
def list_audience_invitations_for_host(
    db: Session = Depends(get_db),
    user: User = Depends(require_roles("ADMIN")),
) -> list[AudienceInvitation]:
    return list(db.scalars(select(AudienceInvitation).order_by(AudienceInvitation.created_at.desc())))


@app.post("/api/admin/audience-invitations/{invitation_id}/approve", response_model=AudienceInvitationRead)
def approve_audience_invitation(
    invitation_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(require_roles("ADMIN")),
) -> AudienceInvitation:
    invitation = db.get(AudienceInvitation, invitation_id)
    if invitation is None:
        raise HTTPException(status_code=404, detail="Invitation not found")
    invitation.approval_status = "Approved"
    db.commit()
    db.refresh(invitation)
    return invitation


@app.get("/api/public/audience-invitations/{invitation_id}", response_model=AudienceInvitationRead)
def read_audience_invitation(invitation_id: int, db: Session = Depends(get_db)) -> AudienceInvitation:
    invitation = db.get(AudienceInvitation, invitation_id)
    if invitation is None:
        raise HTTPException(status_code=404, detail="Invitation not found")
    return invitation


@app.get("/api/public/audience-tickets/{ticket_token}")
def download_audience_ticket(ticket_token: str, db: Session = Depends(get_db)) -> Response:
    invitation = db.scalar(select(AudienceInvitation).where(AudienceInvitation.ticket_token == ticket_token))
    if invitation is None or invitation.approval_status != "Approved":
        raise HTTPException(status_code=404, detail="Approved ticket not found")
    event = db.get(CommunityEvent, invitation.event_id)
    provider = db.get(ServiceProfile, invitation.provider_id)
    lines = [
        "Music Connect Audience Ticket",
        f"Guest: {invitation.audience_name}",
        f"Event: {event.title if event else 'Community event'}",
        f"Date: {event.event_date if event else 'See event details'}",
        f"Provider: {provider.full_name if provider else 'Service provider'}",
        f"Ticket ID: {invitation.ticket_token[:12].upper()}",
    ]
    escape = lambda value: str(value).replace('\\', '\\\\').replace('(', '\\(').replace(')', '\\)')
    content = 'BT\n/F1 18 Tf\n72 740 Td\n' + ' Tj\n0 -32 Td\n'.join(f'({escape(line)})' for line in lines) + ' Tj\nET'
    pdf = ('%PDF-1.4\n1 0 obj<</Type/Catalog/Pages 2 0 R>>endobj\n2 0 obj<</Type/Pages/Count 1/Kids[3 0 R]>>endobj\n'
           '3 0 obj<</Type/Page/Parent 2 0 R/MediaBox[0 0 612 792]/Resources<</Font<</F1 4 0 R>>>>/Contents 5 0 R>>endobj\n'
           '4 0 obj<</Type/Font/Subtype/Type1/BaseFont/Helvetica>>endobj\n'
           f'5 0 obj<</Length {len(content.encode())}>>stream\n{content}\nendstream endobj\ntrailer<</Root 1 0 R>>\n%%EOF').encode()
    return Response(content=pdf, media_type="application/pdf", headers={"Content-Disposition": "attachment; filename=music-connect-ticket.pdf"})


@app.post("/api/events", response_model=CommunityEventRead, status_code=201)
def create_event(
    payload: CommunityEventCreate,
    db: Session = Depends(get_db),
    user: User = Depends(require_roles("ADMIN")),
) -> CommunityEvent:
    event = CommunityEvent(**payload.model_dump())
    db.add(event)
    db.commit()
    db.refresh(event)
    return event


@app.get("/api/performance-requests", response_model=list[PerformanceRequestRead])
def list_performance_requests(
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> list[PerformanceRequest]:
    if user.role == "CONSUMER":
        statement = select(PerformanceRequest).where(
            PerformanceRequest.requester_email == normalize_email(user.email)
        )
    elif user.role == "SERV-PROVIDER":
        owned_profile_ids = select(ServiceProfile.id).where(
            ServiceProfile.owner_email == normalize_email(user.email)
        )
        statement = (
            select(PerformanceRequest)
            .where(PerformanceRequest.requester_email != "")
            .where(
                or_(
                    PerformanceRequest.musician_id.in_(owned_profile_ids),
                    PerformanceRequest.musician_id.is_(None),
                )
            )
        )
    else:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="You do not have access to performance requests")

    statement = statement.order_by(PerformanceRequest.created_at.desc())

    requests = list(db.scalars(statement))
    return [serialize_performance_request(db, performance_request) for performance_request in requests]


def serialize_performance_request(db: Session, performance_request: PerformanceRequest) -> dict:
    selected_provider = db.get(ServiceProfile, performance_request.musician_id) if performance_request.musician_id else None
    providers = [selected_provider] if selected_provider else list(db.scalars(select(ServiceProfile).order_by(ServiceProfile.created_at.desc())))
    provider_available = False
    provider_willing = False
    matched_provider = None

    if performance_request.accepted_at and selected_provider:
        provider_available = True
        provider_willing = True
        matched_provider = selected_provider
    else:
        for provider in providers:
            if provider is None:
                continue
            event_matches = provider.preferred_event_type in {"", "Any event", performance_request.event_type}
            instrument_matches = not performance_request.preferred_instrument or performance_request.preferred_instrument.lower() in provider.instrument.lower()
            if not event_matches or not instrument_matches:
                continue

            provider_willing = True
            slot_count = db.scalar(
                select(func.count()).select_from(AvailabilitySlot).where(AvailabilitySlot.service_profile_id == provider.id)
            ) or 0
            if slot_count == 0:
                provider_available = True
            else:
                try:
                    requested_start = normalize_slot_datetime(datetime.fromisoformat(performance_request.event_datetime))
                    provider_available = (db.scalar(
                        select(func.count())
                        .select_from(AvailabilitySlot)
                        .where(AvailabilitySlot.service_profile_id == provider.id)
                        .where(AvailabilitySlot.starts_at == requested_start)
                        .where(AvailabilitySlot.is_reserved.is_(False))
                    ) or 0) > 0
                except ValueError:
                    provider_available = False

            if provider_available:
                matched_provider = provider
                break

    return {
        "id": performance_request.id,
        "event_type": performance_request.event_type,
        "other_event": performance_request.other_event,
        "musician_id": performance_request.musician_id,
        "preferred_instrument": performance_request.preferred_instrument,
        "event_datetime": performance_request.event_datetime,
        "notes": performance_request.notes,
        "provider_name": matched_provider.full_name if matched_provider else "",
        "provider_instrument": matched_provider.instrument if matched_provider else "",
        "provider_available": provider_available,
        "provider_willing": provider_willing,
        "accepted_at": performance_request.accepted_at,
    }


@app.post("/api/performance-requests", response_model=PerformanceRequestRead, status_code=201)
def create_performance_request(
    payload: PerformanceRequestCreate,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> PerformanceRequest:
    if user.role != "CONSUMER":
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Only consumers can request performances")

    musician = db.get(ServiceProfile, payload.musician_id) if payload.musician_id else None
    if payload.musician_id and musician is None:
        raise HTTPException(status_code=404, detail="Musician not found")

    try:
        requested_start = normalize_slot_datetime(datetime.fromisoformat(payload.event_datetime))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail="Event date and time must be in ISO format") from exc

    selected_slot: Optional[AvailabilitySlot] = None
    if musician:
        selected_slot = db.scalar(
            select(AvailabilitySlot)
            .where(AvailabilitySlot.service_profile_id == musician.id)
            .where(AvailabilitySlot.starts_at == requested_start)
        )
        if selected_slot is None:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="This service provider has no available slot at the selected date and time. Choose another provider or submit an open request.",
            )
        if selected_slot.is_reserved:
            raise HTTPException(status_code=409, detail="This slot was just booked. Please choose another time slot.")

    performance_request = PerformanceRequest(
        **payload.model_dump(),
        requester_email=normalize_email(user.email),
    )
    db.add(performance_request)
    db.flush()

    if selected_slot is not None:
        selected_slot.is_reserved = True
        selected_slot.reserved_by_request_id = performance_request.id
        selected_slot.reserved_at = datetime.utcnow()

    db.commit()
    db.refresh(performance_request)
    return serialize_performance_request(db, performance_request)


@app.post("/api/performance-requests/{request_id}/accept", response_model=PerformanceRequestRead)
def accept_performance_request(
    request_id: int,
    payload: PerformanceRequestAccept,
    db: Session = Depends(get_db),
    user: User = Depends(require_service_provider),
) -> dict:
    performance_request = db.get(PerformanceRequest, request_id)
    if performance_request is None or not performance_request.requester_email:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Performance request not found")
    if performance_request.musician_id is not None or performance_request.accepted_at is not None:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="This performance request is no longer open")

    profile = require_owned_service_profile(db, user.email, payload.profile_id)

    try:
        requested_start = normalize_slot_datetime(datetime.fromisoformat(performance_request.event_datetime))
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="The request date and time are invalid") from exc

    slot = db.scalar(
        select(AvailabilitySlot)
        .where(AvailabilitySlot.service_profile_id == profile.id)
        .where(AvailabilitySlot.starts_at == requested_start)
        .where(AvailabilitySlot.is_reserved.is_(False))
    )
    outside_schedule = slot is None
    if outside_schedule and not payload.accept_outside_schedule:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail={
                "code": "outside_schedule",
                "message": (
                    "This request is outside this profile's published availability. "
                    "Accepting it will schedule you outside your available slots. Continue?"
                ),
            },
        )

    accepted_at = datetime.utcnow()
    if slot is not None:
        slot_update = db.execute(
            update(AvailabilitySlot)
            .where(AvailabilitySlot.id == slot.id)
            .where(AvailabilitySlot.is_reserved.is_(False))
            .values(
                is_reserved=True,
                reserved_by_request_id=performance_request.id,
                reserved_at=accepted_at,
            )
        )
        if slot_update.rowcount != 1:
            db.rollback()
            if not payload.accept_outside_schedule:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail={
                        "code": "outside_schedule",
                        "message": (
                            "This request is outside this profile's published availability. "
                            "Accepting it will schedule you outside your available slots. Continue?"
                        ),
                    },
                )
            performance_request = db.get(PerformanceRequest, request_id)
            if performance_request is None:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail="This performance request is no longer open",
                )

    request_update = db.execute(
        update(PerformanceRequest)
        .where(PerformanceRequest.id == performance_request.id)
        .where(PerformanceRequest.musician_id.is_(None))
        .where(PerformanceRequest.accepted_at.is_(None))
        .values(musician_id=profile.id, accepted_at=accepted_at)
    )
    if request_update.rowcount != 1:
        db.rollback()
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="This performance request was just accepted")

    db.commit()
    db.refresh(performance_request)
    return serialize_performance_request(db, performance_request)


@app.delete("/api/performance-requests/{request_id}", response_model=ApiMessage)
def delete_performance_request(
    request_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> ApiMessage:
    if user.role != "CONSUMER":
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Only consumers can cancel performance requests")

    performance_request = db.scalar(
        select(PerformanceRequest)
        .where(PerformanceRequest.id == request_id)
        .where(PerformanceRequest.requester_email == normalize_email(user.email))
    )
    if performance_request is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Performance request not found")

    reserved_slots = db.scalars(
        select(AvailabilitySlot).where(AvailabilitySlot.reserved_by_request_id == performance_request.id)
    ).all()
    for slot in reserved_slots:
        slot.is_reserved = False
        slot.reserved_by_request_id = None
        slot.reserved_at = None

    db.delete(performance_request)
    db.commit()
    return ApiMessage(message="Performance request cancelled")


@app.get("/api/service-providers/{provider_id}/availability-calendar", response_model=AvailabilityCalendarRead)
def read_provider_availability_calendar(
    provider_id: int,
    days: int = AVAILABILITY_WINDOW_DAYS,
    db: Session = Depends(get_db),
    user: User = Depends(require_roles("CONSUMER")),
) -> AvailabilityCalendarRead:
    provider = db.get(ServiceProfile, provider_id)
    if provider is None:
        raise HTTPException(status_code=404, detail="Service profile not found")

    return build_availability_calendar(
        db,
        provider.id,
        provider.travel_buffer_minutes,
        days=days,
        include_reserved=False,
    )


@app.get("/api/services/{service_id}", response_model=ServiceProfileRead)
def get_service(
    service_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> ServiceProfile:
    service = db.get(ServiceProfile, service_id)
    if service is None:
        raise HTTPException(status_code=404, detail="Service profile not found")

    if user.role == "SERV-PROVIDER" and service.email != normalize_email(user.email):
        raise HTTPException(status_code=403, detail="You can only view your own service profile")

    return service


@app.get("/api/events/{event_id}", response_model=CommunityEventRead)
def get_event(
    event_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> CommunityEvent:
    event = db.get(CommunityEvent, event_id)
    if event is None:
        raise HTTPException(status_code=404, detail="Community event not found")
    return event


if FRONTEND_DIST_DIR.exists():
    assets_dir = FRONTEND_DIST_DIR / "assets"
    if assets_dir.exists():
        app.mount("/assets", StaticFiles(directory=assets_dir), name="assets")


@app.get("/{full_path:path}", include_in_schema=False)
def serve_frontend(full_path: str):
    if full_path.startswith("api/"):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Not found")

    requested_file = FRONTEND_DIST_DIR / full_path
    if requested_file.is_file():
        return FileResponse(requested_file)

    index_file = FRONTEND_DIST_DIR / "index.html"
    if index_file.exists():
        return FileResponse(index_file)

    raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Frontend build not found")
