#!/usr/bin/env python3
import argparse
import json
import os
import random
import sys
import time
from datetime import datetime, timedelta
from pathlib import Path

import bcrypt
from dotenv import load_dotenv
from faker import Faker
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.orm import Session


ROOT = Path(__file__).resolve().parents[1]
BACKEND = ROOT / "recruitai-backend"
sys.path.insert(0, str(BACKEND))
load_dotenv(BACKEND / ".env")

from config import Config  # noqa: E402
from models import Application  # noqa: E402


SEED_DOMAIN = "@recruitai-seed.test"
PASSWORD = "Password@123"
BATCH_SIZE = 50
SEED_RESUME_DIR = BACKEND / "uploads" / "seed-resumes"

COMPANIES = [
    ("Nexa Technologies", "Arjun Malhotra"),
    ("BluePeak Systems", "Priya Nair"),
    ("Vertex Labs", "Rohan Kapoor"),
    ("CloudNine India", "Ananya Iyer"),
    ("DataForge Analytics", "Vikram Sethi"),
    ("FinEdge Solutions", "Meera Shah"),
    ("QuantumWorks", "Kunal Bansal"),
    ("NovaStack", "Ishita Rao"),
    ("InnoCircuit", "Aditya Menon"),
    ("BrightLedger", "Neha Deshmukh"),
    ("AetherSoft", "Sanjay Reddy"),
    ("PulseGrid", "Tanvi Joshi"),
    ("OrbitPay", "Rahul Mehta"),
    ("ScaleUp Digital", "Nidhi Gupta"),
    ("CodeVista", "Varun Kumar"),
    ("Helio Systems", "Sneha Pillai"),
    ("FutureAxis", "Karthik Anand"),
    ("PrismIQ", "Divya Saxena"),
]

ROLE_TEMPLATES = [
    ("Backend Engineer", ["Python", "Flask", "PostgreSQL", "REST APIs", "Docker"]),
    ("Frontend Engineer", ["JavaScript", "React", "TypeScript", "CSS", "HTML"]),
    ("Full Stack Developer", ["React", "Node.js", "Python", "PostgreSQL", "AWS"]),
    ("Data Analyst", ["SQL", "Python", "Excel", "Power BI", "Tableau"]),
    ("Data Engineer", ["Python", "SQL", "Airflow", "Spark", "AWS"]),
    ("Machine Learning Engineer", ["Python", "TensorFlow", "Scikit-learn", "MLflow", "SQL"]),
    ("DevOps Engineer", ["AWS", "Docker", "Kubernetes", "Terraform", "Linux"]),
    ("Product Manager", ["Product Strategy", "Roadmapping", "Jira", "Analytics", "Agile"]),
]

LOCATIONS = ["Bengaluru", "Noida", "Gurugram", "Hyderabad", "Remote"]
EDUCATION = [
    "B.Tech in Computer Science",
    "B.E. in Information Technology",
    "M.Tech in Software Engineering",
    "B.Sc. in Computer Science",
    "MCA",
]


def database_uri():
    url = Config.SQLALCHEMY_DATABASE_URI.strip()
    if url.startswith("postgres://"):
        url = "postgresql://" + url[len("postgres://"):]
    if url.startswith("postgresql://"):
        url = "postgresql+psycopg2://" + url[len("postgresql://"):]
    return url


def hash_password(password):
    return bcrypt.hashpw(password.encode("utf-8"), bcrypt.gensalt()).decode("utf-8")


def chunked(items, size=BATCH_SIZE):
    for start in range(0, len(items), size):
        yield items[start:start + size]


def get_or_create_credential(session, email, role):
    credential = session.execute(
        text("SELECT id, password_hash, role FROM login_credentials WHERE email = :email"),
        {"email": email},
    ).mappings().first()
    if credential:
        if credential["role"] != role:
            raise RuntimeError(f"Existing seed account has unexpected role: {email}")
        return credential["id"], False

    hashed = hash_password(PASSWORD)
    session.execute(
        text(
            "INSERT INTO login_credentials (email, password_hash, role, created_at) "
            "VALUES (:email, :password_hash, :role, :created_at)"
        ),
        {
            "email": email,
            "password_hash": hashed,
            "role": role,
            "created_at": datetime.utcnow(),
        },
    )
    session.flush()
    credential = session.execute(
        text("SELECT id FROM login_credentials WHERE email = :email"),
        {"email": email},
    ).mappings().first()
    return credential["id"], True


def seed_recruiters_and_jobs(session, recruiter_count):
    recruiters = []
    jobs = []

    for index in range(1, recruiter_count + 1):
        email = f"recruiter{index}{SEED_DOMAIN}"
        credential_id, created = get_or_create_credential(session, email, "recruiter")

        recruiter = session.execute(
            text("SELECT recruiter_id FROM recruiters WHERE credential_id = :credential_id"),
            {"credential_id": credential_id},
        ).mappings().first()

        if recruiter:
            recruiter_id = recruiter["recruiter_id"]
        else:
            company, full_name = COMPANIES[index - 1]
            session.execute(
                text(
                    "INSERT INTO recruiters "
                    "(credential_id, full_name, company_name, email, profile_photo, theme, created_at) "
                    "VALUES (:credential_id, :full_name, :company_name, :email, :profile_photo, :theme, :created_at)"
                ),
                {
                    "credential_id": credential_id,
                    "full_name": full_name,
                    "company_name": company,
                    "email": email,
                    "profile_photo": f"https://i.pravatar.cc/300?u={email}",
                    "theme": "light",
                    "created_at": datetime.utcnow(),
                },
            )
            session.flush()
            recruiter_id = session.execute(
                text("SELECT recruiter_id FROM recruiters WHERE credential_id = :credential_id"),
                {"credential_id": credential_id},
            ).scalar_one()

        recruiters.append(recruiter_id)
        print(f"[{'created' if created else 'skipped'}] recruiter {index}: {email}")

    session.commit()

    for recruiter_id in recruiters:
        existing_job_ids = session.execute(
            text("SELECT jd_id FROM job_descriptions WHERE recruiter_id = :recruiter_id"),
            {"recruiter_id": recruiter_id},
        ).scalars().all()
        if len(existing_job_ids) >= 4:
            continue

        recruiter = session.execute(
            text("SELECT company_name FROM recruiters WHERE recruiter_id = :recruiter_id"),
            {"recruiter_id": recruiter_id},
        ).scalar_one()

        for job_number in range(len(existing_job_ids) + 1, 5):
            role, skills = ROLE_TEMPLATES[(recruiter_id + job_number - 2) % len(ROLE_TEMPLATES)]
            location = LOCATIONS[(recruiter_id + job_number) % len(LOCATIONS)]
            status = "Closed" if job_number == 4 and recruiter_id % 3 == 0 else "Open"
            low = 6 + ((job_number + recruiter_id) % 14)
            high = low + 8
            salary = f"{low}-{high} LPA"
            description = (
                f"{recruiter} is hiring a {role} for its {location} team. "
                f"Work location: {location}. Compensation: {salary}. Status: {status}. "
                f"Candidates should be comfortable collaborating across product, engineering, "
                f"and analytics teams and delivering reliable production software."
            )
            jobs.append({
                "recruiter_id": recruiter_id,
                "role_title": role,
                "description": description,
                "required_skills": json.dumps(skills),
                "created_at": datetime.utcnow() - timedelta(days=random.randint(0, 90)),
            })

    for batch in chunked(jobs):
        session.execute(
            text(
                "INSERT INTO job_descriptions "
                "(recruiter_id, role_title, description, required_skills, created_at) "
                "VALUES (:recruiter_id, :role_title, :description, CAST(:required_skills AS JSON), :created_at)"
            ),
            batch,
        )
        session.commit()
        print(f"[progress] inserted job batch ({len(batch)} rows)")

    return recruiters


def seed_status():
    return random.choices(
        ["applied", "shortlisted", "interview", "rejected"],
        weights=[45, 25, 15, 15],
        k=1,
    )[0]


def match_score(skills, job):
    required = required_skills(job)
    matched_count = len(set(skills).intersection(required))
    return round(max(20, min(98, 42 + matched_count * 11 + random.uniform(-8, 8))), 1)


def required_skills(job):
    skills = job["required_skills"] or []
    return json.loads(skills) if isinstance(skills, str) else skills


def create_resume_file(index, full_name, education, experience, skills):
    SEED_RESUME_DIR.mkdir(parents=True, exist_ok=True)
    resume_name = f"candidate_{index:03d}_resume.txt"
    resume_path = SEED_RESUME_DIR / resume_name
    resume_path.write_text(
        f"{full_name}\n{education}\nExperience: {experience} years\n"
        f"Skills: {', '.join(skills)}\n",
        encoding="utf-8",
    )
    return str(resume_path), resume_name


def seed_candidates(session, faker, candidate_count, recruiter_ids):
    jobs = session.execute(
        text(
            "SELECT j.jd_id, j.role_title, j.description, j.required_skills "
            "FROM job_descriptions j "
            "JOIN recruiters r ON r.recruiter_id = j.recruiter_id "
            "JOIN login_credentials l ON l.id = r.credential_id "
            "WHERE l.email LIKE :pattern AND r.recruiter_id = ANY(:recruiter_ids) "
            "ORDER BY j.jd_id"
        ),
        {
            "pattern": f"%{SEED_DOMAIN}",
            "recruiter_ids": recruiter_ids,
        },
    ).mappings().all()
    if candidate_count and len(jobs) < 2:
        raise RuntimeError("At least two seed jobs are required for candidate applications")

    seed_job_ids = {job["jd_id"] for job in jobs}
    candidate_ids = []
    pending_applications = []
    pending_profiles = []
    legacy_statuses = {
        "Pending": "applied",
        "Shortlisted": "shortlisted",
        "Rejected": "rejected",
    }

    def flush_batch():
        if pending_profiles:
            for batch in chunked(pending_profiles):
                session.execute(
                    text(
                        "INSERT INTO candidates "
                        "(credential_id, full_name, email, profile_photo, theme, file_path, file_name, "
                        "raw_text, parsed_skills, experience_years, match_score, ai_verdict, "
                        "matched_skills, missing_skills, recommendation, summary, status, applied_jd_id, uploaded_at) "
                        "VALUES (:credential_id, :full_name, :email, :profile_photo, :theme, :file_path, :file_name, "
                        ":raw_text, CAST(:parsed_skills AS JSON), :experience_years, :match_score, :ai_verdict, "
                        "CAST(:matched_skills AS JSON), CAST(:missing_skills AS JSON), :recommendation, :summary, "
                        ":status, :applied_jd_id, :uploaded_at)"
                    ),
                    batch,
                )
            credential_ids = [profile["credential_id"] for profile in pending_profiles]
            candidate_by_credential = {
                credential_id: candidate_id
                for candidate_id, credential_id in session.execute(
                text(
                    "SELECT candidate_id, credential_id FROM candidates "
                    "WHERE credential_id = ANY(:credential_ids)"
                ),
                {"credential_ids": credential_ids},
                ).all()
            }
            for application in pending_applications:
                pending_credential = application.pop("_credential_id", None)
                if pending_credential is not None:
                    application["candidate_id"] = candidate_by_credential[pending_credential]
            pending_profiles.clear()

        for batch in chunked(pending_applications):
            session.execute(
                text(
                    "INSERT INTO applications "
                    "(candidate_id, jd_id, status, match_score, created_at, updated_at) "
                    "VALUES (:candidate_id, :jd_id, :status, :match_score, :created_at, :updated_at) "
                    "ON CONFLICT (candidate_id, jd_id) DO NOTHING"
                ),
                batch,
            )
        session.commit()
        pending_applications.clear()

    for index in range(1, candidate_count + 1):
        email = f"candidate{index}{SEED_DOMAIN}"
        credential_id, created = get_or_create_credential(session, email, "candidate")
        candidate = session.execute(
            text(
                "SELECT candidate_id, full_name, parsed_skills, experience_years, raw_text, "
                "file_path, file_name, applied_jd_id, match_score, status, uploaded_at "
                "FROM candidates WHERE credential_id = :credential_id"
            ),
            {"credential_id": credential_id},
        ).mappings().first()

        if candidate:
            candidate_id = candidate["candidate_id"]
            skills = candidate["parsed_skills"] or []
            if isinstance(skills, str):
                skills = json.loads(skills)
            full_name = candidate["full_name"]
            experience = candidate["experience_years"] or 0
            current_application_ids = set(session.execute(
                text("SELECT jd_id FROM applications WHERE candidate_id = :candidate_id"),
                {"candidate_id": candidate_id},
            ).scalars().all())
            if candidate["applied_jd_id"] in seed_job_ids:
                current_application_ids.add(candidate["applied_jd_id"])

            if candidate["applied_jd_id"] in seed_job_ids and candidate["applied_jd_id"] not in session.execute(
                text(
                    "SELECT jd_id FROM applications "
                    "WHERE candidate_id = :candidate_id AND jd_id = :jd_id"
                ),
                {
                    "candidate_id": candidate_id,
                    "jd_id": candidate["applied_jd_id"],
                },
            ).scalars().all():
                legacy_job = next(
                    job for job in jobs if job["jd_id"] == candidate["applied_jd_id"]
                )
                legacy_status = legacy_statuses.get(candidate["status"], "applied")
                pending_applications.append({
                    "candidate_id": candidate_id,
                    "jd_id": legacy_job["jd_id"],
                    "status": legacy_status,
                    "match_score": candidate["match_score"] or match_score(skills, legacy_job),
                    "created_at": candidate["uploaded_at"] or datetime.utcnow(),
                    "updated_at": candidate["uploaded_at"] or datetime.utcnow(),
                })
        else:
            candidate_id = None
            full_name = faker.name()
            experience = min(
                6.0,
                round(random.choice([0, 0.5, 1, 1.5, 2, 3, 4, 5, 6]) + random.random() * 0.5, 1),
            )
            skills = random.sample(
                [
                    "Python", "JavaScript", "React", "SQL", "Flask", "AWS",
                    "Docker", "TensorFlow", "Java", "Node.js", "Tableau", "Kubernetes",
                ],
                k=random.randint(3, 7),
            )
            current_application_ids = set()

        desired_count = random.randint(3, min(5, len(jobs)))
        if candidate_count >= 165 and index <= 5:
            desired_count = max(4, desired_count)
        desired_count = max(len(current_application_ids), desired_count)
        new_jobs = random.sample(
            [job for job in jobs if job["jd_id"] not in current_application_ids],
            k=max(
                0,
                min(
                    desired_count - len(current_application_ids),
                    len(jobs) - len(current_application_ids),
                ),
            ),
        )
        if candidate_id is None:
            primary_job = new_jobs[0]
            primary_score = match_score(skills, primary_job)
            primary_status = seed_status()
            verdict = (
                "Strong Match" if primary_score >= 75 else
                "Moderate Match" if primary_score >= 50 else
                "Weak Match"
            )
            recommendation = (
                "Shortlist" if primary_score >= 75 else
                "Consider" if primary_score >= 50 else
                "Reject"
            )
            legacy_profile_status = {
                "applied": "Pending",
                "shortlisted": "Shortlisted",
                "interview": "Pending",
                "rejected": "Rejected",
            }[primary_status]
            education = random.choice(EDUCATION)
            raw_text = (
                f"{full_name} has {experience:.1f} years of experience. "
                f"Education: {education}. Skills: {', '.join(skills)}."
            )
            resume_path, resume_name = create_resume_file(
                index, full_name, education, experience, skills
            )
            uploaded_at = datetime.utcnow() - timedelta(days=random.randint(0, 60))
            primary_skills = required_skills(primary_job)
            pending_profiles.append({
                "credential_id": credential_id,
                "full_name": full_name,
                "email": email,
                "profile_photo": f"https://i.pravatar.cc/300?u={email}",
                "theme": "light",
                "file_path": resume_path,
                "file_name": resume_name,
                "raw_text": raw_text,
                "parsed_skills": json.dumps(skills),
                "experience_years": experience,
                "match_score": primary_score,
                "ai_verdict": verdict,
                "matched_skills": json.dumps(list(set(skills).intersection(primary_skills))),
                "missing_skills": json.dumps([s for s in primary_skills if s not in skills]),
                "recommendation": recommendation,
                "summary": (
                    f"{full_name} has {experience:.1f} years of experience and "
                    f"a {primary_score:.1f}% match for {primary_job['role_title']}."
                ),
                "status": legacy_profile_status,
                "applied_jd_id": primary_job["jd_id"],
                "uploaded_at": uploaded_at,
            })
            current_application_ids.add(primary_job["jd_id"])
            pending_applications.append({
                "_credential_id": credential_id,
                "jd_id": primary_job["jd_id"],
                "status": primary_status,
                "match_score": primary_score,
                "created_at": uploaded_at,
                "updated_at": uploaded_at,
            })
            new_jobs = [job for job in new_jobs if job["jd_id"] != primary_job["jd_id"]]
        elif not candidate["file_path"] or not os.path.isfile(candidate["file_path"]):
            education = random.choice(EDUCATION)
            raw_text = candidate["raw_text"] or (
                f"{full_name} has {experience:.1f} years of experience. "
                f"Education: {education}. Skills: {', '.join(skills)}."
            )
            resume_path, resume_name = create_resume_file(
                index, full_name, education, experience, skills
            )
            session.execute(
                text(
                    "UPDATE candidates SET file_path = :file_path, file_name = :file_name, "
                    "raw_text = COALESCE(raw_text, :raw_text) WHERE candidate_id = :candidate_id"
                ),
                {
                    "file_path": resume_path,
                    "file_name": resume_name,
                    "raw_text": raw_text,
                    "candidate_id": candidate_id,
                },
            )

        for job in new_jobs:
            created_at = datetime.utcnow() - timedelta(days=random.randint(0, 60))
            new_application = {
                "jd_id": job["jd_id"],
                "status": seed_status(),
                "match_score": match_score(skills, job),
                "created_at": created_at,
                "updated_at": created_at,
            }
            if candidate_id is None:
                new_application["_credential_id"] = credential_id
            else:
                new_application["candidate_id"] = candidate_id
            pending_applications.append(new_application)

        candidate_ids.append(candidate_id if candidate_id is not None else credential_id)
        print(f"[{'created' if created else 'skipped'}] candidate {index}: {email}")

        if index % BATCH_SIZE == 0:
            flush_batch()
            print(f"[progress] committed candidate and application batch ({BATCH_SIZE} candidates)")
            time.sleep(0.05)

    if pending_profiles or pending_applications:
        flush_batch()
    return candidate_ids


def reset_seed_data(session):
    print("[reset] Removing only @recruitai-seed.test seed records...")
    credential_ids = session.execute(
        text("SELECT id FROM login_credentials WHERE email LIKE :pattern"),
        {"pattern": f"%{SEED_DOMAIN}"},
    ).scalars().all()

    if credential_ids:
        candidate_ids = session.execute(
            text("SELECT candidate_id FROM candidates WHERE credential_id = ANY(:ids)"),
            {"ids": credential_ids},
        ).scalars().all()
        recruiter_ids = session.execute(
            text("SELECT recruiter_id FROM recruiters WHERE credential_id = ANY(:ids)"),
            {"ids": credential_ids},
        ).scalars().all()
        resume_paths = session.execute(
            text("SELECT file_path FROM candidates WHERE credential_id = ANY(:ids)"),
            {"ids": credential_ids},
        ).scalars().all()

        if candidate_ids:
            session.execute(
                text("DELETE FROM applications WHERE candidate_id = ANY(:ids)"),
                {"ids": candidate_ids},
            )
            session.execute(
                text("DELETE FROM candidates WHERE candidate_id = ANY(:ids)"),
                {"ids": candidate_ids},
            )
        if recruiter_ids:
            session.execute(
                text("DELETE FROM job_descriptions WHERE recruiter_id = ANY(:ids)"),
                {"ids": recruiter_ids},
            )
            session.execute(
                text("DELETE FROM recruiters WHERE recruiter_id = ANY(:ids)"),
                {"ids": recruiter_ids},
            )
        session.execute(
            text("DELETE FROM login_credentials WHERE id = ANY(:ids)"),
            {"ids": credential_ids},
        )

    session.commit()
    for path in resume_paths if credential_ids else []:
        if not path:
            continue
        resume_path = Path(path).resolve()
        if resume_path.parent == SEED_RESUME_DIR.resolve():
            resume_path.unlink(missing_ok=True)
    print("[reset] Complete.")


def parse_args():
    parser = argparse.ArgumentParser(description="Bulk seed RecruitAI test data")
    parser.add_argument("--recruiters", type=int, default=18)
    parser.add_argument("--candidates", type=int, default=165)
    parser.add_argument("--reset", action="store_true")
    return parser.parse_args()


def main():
    args = parse_args()
    if args.recruiters < 0 or args.recruiters > len(COMPANIES):
        raise SystemExit(f"--recruiters must be between 0 and {len(COMPANIES)}")
    if args.candidates < 0:
        raise SystemExit("--candidates must be non-negative")

    faker = Faker("en_IN")
    faker.seed_instance(2026)
    random.seed(2026)

    engine = create_engine(database_uri(), pool_pre_ping=True)
    required_tables = {"login_credentials", "recruiters", "candidates", "job_descriptions"}
    missing = required_tables - set(inspect(engine).get_table_names())
    if missing:
        raise SystemExit(f"Missing required database tables: {', '.join(sorted(missing))}")
    Application.__table__.create(engine, checkfirst=True)

    with Session(engine) as session:
        if args.reset:
            reset_seed_data(session)
            engine.dispose()
            return

        recruiters = seed_recruiters_and_jobs(session, args.recruiters)
        candidates = seed_candidates(session, faker, args.candidates, recruiters)
        seeded_jobs = session.execute(
            text(
                "SELECT COUNT(*) FROM job_descriptions j "
                "JOIN recruiters r ON r.recruiter_id = j.recruiter_id "
                "JOIN login_credentials l ON l.id = r.credential_id "
                "WHERE l.email LIKE :pattern"
            ),
            {"pattern": f"%{SEED_DOMAIN}"},
        ).scalar_one()
        print(
            f"[done] Seeded {len(recruiters)} recruiters, "
            f"{seeded_jobs} jobs, and {len(candidates)} candidates."
        )

    engine.dispose()


if __name__ == "__main__":
    main()
