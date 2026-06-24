import json
import httpx
import logging
import urllib.request
import asyncio
from openai import OpenAI, AsyncOpenAI
from pydantic import BaseModel, Field
from typing import List, Dict, Optional
from config import OPENAI_API_KEY, PROXY_HTTP, CV_URL, CANDIDATE_NAME, TARGET_LOCATION, REMOTE_PREFERENCE, YEARS_OF_EXPERIENCE

logger = logging.getLogger(__name__)

# Инициализируем проксированный HTTP-клиент для OpenAI
if PROXY_HTTP:
    http_client = httpx.Client(
        proxy=PROXY_HTTP,
        timeout=30.0
    )
    async_http_client = httpx.AsyncClient(
        proxy=PROXY_HTTP,
        timeout=30.0
    )
    client = OpenAI(api_key=OPENAI_API_KEY, http_client=http_client)
    async_client = AsyncOpenAI(api_key=OPENAI_API_KEY, http_client=async_http_client)
else:
    client = OpenAI(api_key=OPENAI_API_KEY)
    async_client = AsyncOpenAI(api_key=OPENAI_API_KEY)

# =====================================================================
# Pydantic-модели для Structured Outputs
# =====================================================================

class LocationQuery(BaseModel):
    city: str
    state: str

class ProfileStrategy(BaseModel):
    primaryRoles: List[str] = Field(description="Strongest target roles (max 3)")
    secondaryRoles: List[str] = Field(description="Adjacent target roles (max 2)")
    allSkills: List[str] = Field(description="Every concrete tech/tool/practice from CV (15-25 items)")
    mustHaveSkills: List[str] = Field(description="Top 3 selling points/skills")
    niceToHaveSkills: List[str] = Field(description="3 bonus skills")
    seniority: str = Field(description="'Entry', 'Mid-level', 'Senior', 'Staff', or 'Principal'")
    yearsOfExperience: float
    experienceLevels: List[int] = Field(description="LinkedIn f_E experience codes (Entry->[2], Mid->[3,4], Senior->[4], Staff->[4,5])")
    searchQueries: List[str] = Field(description="Exactly 3 key search queries to run on job boards")
    exclusions: List[str] = Field(description="Max 5 exclusion strings for job titles")
    locationQuery: LocationQuery
    rationale: str = Field(description="One sentence, max 30 words")

class ScoreBreakdown(BaseModel):
    titleMatch: int = Field(ge=0, le=10)
    mustHaveSkillsMatch: int = Field(ge=0, le=30)
    contractTypeMatch: int = Field(ge=0, le=20)
    seniorityMatch: int = Field(ge=0, le=10)
    locationMatch: int = Field(ge=0, le=20)
    recencyMatch: int = Field(ge=0, le=10)

class JobScoreResult(BaseModel):
    score: int = Field(description="Total weighted score (0-100) after deductions")
    breakdown: ScoreBreakdown
    gatesFailed: List[str] = Field(description="Failed gates: 'mustHaveSkillsGate', 'seniorityGate', 'locationGate', 'exclusionGate'")
    matchedMustHave: List[str]
    missingMustHave: List[str]
    matchedNiceToHave: List[str]
    redFlags: List[str]
    deductions: float
    recommendation: str = Field(description="'APPLY', 'REVIEW', or 'SKIP'")
    reason: str = Field(description="Max 300 characters, detailing top driver of score and recommendation")
    generatedCoverLetter: str = Field(description="If recommendation is APPLY, generate a short, punchy cover letter in the language of the job description. Else empty string.")

# =====================================================================
# Методы Агента
# =====================================================================

def fetch_cv_content() -> str:
    """Скачивает текст резюме из внешнего Gist."""
    try:
        logger.info(f"ИИ: Загрузка резюме с Gist: {CV_URL}...")
        req = urllib.request.Request(CV_URL, headers={'User-Agent': 'Mozilla/5.0'})
        with urllib.request.urlopen(req, timeout=10) as response:
            return response.read().decode('utf-8')
    except Exception as e:
        logger.error(f"ИИ: Ошибка скачивания резюме: {e}")
        return "# Mekan Mammedov\nIT Specialist, Python / Go backend developer"

def generate_profile_strategy(cv_text: str) -> ProfileStrategy:
    """
    Анализирует текст резюме с помощью ИИ и создает 
    персонализированную стратегию поиска вакансий.
    """
    logger.info("ИИ: Анализ профиля кандидата и генерация поисковых запросов...")
    
    system_prompt = f"""You are a top-tier job-search strategist. Analyze the provided candidate's CV and build a precise search strategy.
Rules:
- primaryRoles: ordered by strongest signal first. Max 3.
- secondaryRoles: adjacent roles candidate qualifies for. Max 2.
- searchQueries: exactly 3 search query strings. You MUST append words like "Freelance", "Contract", or "Project" to them. E.g. "Python Developer Freelance".
- allSkills: flat array of 15-25 concrete tools/languages/frameworks from resume.
- mustHaveSkills: top 3 selling skills.
- seniority: "Entry", "Mid-level", "Senior", "Staff", or "Principal".
- locationQuery: {{city, state}} object representing candidate's target location.

Candidate static info:
- Target Location: {TARGET_LOCATION}
- Remote preference: {REMOTE_PREFERENCE}
- Static Years of Experience: {YEARS_OF_EXPERIENCE}
"""
    
    try:
        completion = client.beta.chat.completions.parse(
            model="gpt-4o-mini", # Используем стабильную и недорогую gpt-4o-mini
            messages=[
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": f"Candidate CV Markdown:\n\n{cv_text}"}
            ],
            response_format=ProfileStrategy,
            temperature=0.2
        )
        strategy = completion.choices[0].message.parsed
        logger.info(f"ИИ: Стратегия поиска сгенерирована! Ключевые слова: {strategy.searchQueries}")
        return strategy
    except Exception as e:
        logger.error(f"ИИ: Ошибка генерации стратегии: {e}")
        # Возвращаем дефолтную стратегию при сбое
        return ProfileStrategy(
            primaryRoles=["AI Automation Architect", "Backend Developer", "Full Stack Developer"],
            secondaryRoles=["Python Developer", "Go Developer"],
            allSkills=["Python", "Go", "n8n", "PostgreSQL", "Docker", "Git", "REST API", "OpenAI", "FastAPI"],
            mustHaveSkills=["Python", "n8n", "Go"],
            niceToHaveSkills=["PostgreSQL", "Docker", "Git"],
            seniority="Senior",
            yearsOfExperience=5.1,
            experienceLevels=[4],
            searchQueries=["AI Automation Architect", "n8n Developer", "Python Developer"],
            exclusions=["Frontend", "Mobile", "UI/UX"],
            locationQuery=LocationQuery(city="Ashgabat", state="Turkmenistan"),
            rationale="Backend & AI Automation specialist."
        )

def score_job_vacancy(vacancy: dict, strategy: ProfileStrategy) -> JobScoreResult:
    """
    Выполняет строгий ATS-скоринг вакансии на основе
    стратегии поиска кандидата, используя OpenAI API.
    """
    logger.info(f"ИИ: Скоринг вакансии '{vacancy.get('title')}' от '{vacancy.get('company_name')}'...")
    
    system_prompt = """You are a job-fit scorer mirroring a strict ATS + recruiter pipeline. Score a single job posting against candidate profile.
    
=== CRITICAL — SKILL LOOKUP ===
- Authoritative candidate skill inventory = candidate.allSkills.
- candidate.mustHaveSkills / niceToHaveSkills are RANKING SIGNALS for fit, NOT proof of absence.
- Before flagging any JD requirement as missing, search candidate.allSkills literally + common synonyms.
- Synonym map:
  - "CI/CD": Harness, Jenkins, GitHub Actions, GitLab CI, CircleCI, ArgoCD
  - "Version Control" / "Git": Git, GitHub, GitLab, Bitbucket
  - "Testing": Jest, Mocha, Vitest, Junit, Mockito, Pytest, Cypress, Playwright
  - "Containers": Docker, Podman
  - "Orchestration": Kubernetes, K8s, ECS, EKS
  - "SQL": PostgreSQL, MySQL, BigQuery, SQLite
- Treat Git as implicit for ANY SDE/SWE role. Never flag missing Git.
- missingMustHave = JD requirement absent from candidate.allSkills (after synonym expansion).

=== STAGE 1: HARD GATES ===
Apply in order. Any fail -> recommendation="SKIP", score capped 0-25.
- mustHaveSkillsGate: JD's required skills coverage against candidate.allSkills >= 40%. Below 40% -> fail. (Be lenient, focus on core tech).
- contractTypeGate: If the job strictly says "работа в штате", "full-time only", "долгосрочное сотрудничество (годы)", or strictly demands 40h/week permanent employment -> fail. We want freelance/project work!
- locationGate: If location is Russia, CIS (СНГ), or Remote -> pass. If it is a highly competitive Western market (USA/UK/EU) with NO remote/visa sponsorship -> fail. We strongly prefer low competition markets!
- exclusionGate: any exclusions term in JD title -> fail.

=== STAGE 2: WEIGHTED SCORE (0-100) ===
- titleMatch (10): exact match -> 10, adjacent -> 7, loose -> 4, off-domain -> 0.
- mustHaveSkillsMatch (30): ratio of JD-must-haves found in candidate.allSkills * 30.
- contractTypeMatch (20): "Freelance", "contract", "project", "проектная работа", "на неделю", "разовая задача", "MVP" -> 20. "Part-time" -> 15. Unspecified but not strictly full-time -> 10. Strictly Full-time -> 0.
- seniorityMatch (10): fit between candidate.yearsOfExperience and JDrequired.
- locationMatch (20): Russia, CIS, or Remote -> 20. Other low-competition regions -> 15. High-competition (USA/EU) -> 0.
- recencyMatch (10): If job posted_at is within last 3 days -> 10, 4-7 days -> 5, older or missing -> 0.

=== STAGE 3: RED FLAG DEDUCTIONS ===
Only apply deductions from this list:
- JD demands skill candidate lacks and it is absolutely critical -> -10
- Strictly full-time permanent onsite -> -30

=== RECOMMENDATION ===
- All gates pass and score >= 60 -> "APPLY"
- All gates pass and score 30-59 -> "REVIEW" (Save almost all jobs that match basic skills and location)
- Any gate fail OR score < 30 -> "SKIP"
- HARD CAP: We want to collect as many jobs as possible if they match the skills, are project-based, and are in CIS/Russia/Remote. Be generous with "REVIEW".

=== COVER LETTER ===
If the recommendation is "APPLY" or "REVIEW", you MUST generate a customized cover letter in `generatedCoverLetter`.
- Write it in the same language as the job description (Russian or English).
- Make it short, punchy, and highly relevant to the JD requirements.
- Emphasize that you are available for project/contract/freelance work.
- Use placeholders for candidate name.
If recommendation is "SKIP", return an empty string.
"""

    candidate_profile = {
        "candidateName": CANDIDATE_NAME,
        "yearsOfExperience": strategy.yearsOfExperience,
        "seniority": strategy.seniority,
        "allSkills": strategy.allSkills,
        "mustHaveSkills": strategy.mustHaveSkills,
        "niceToHaveSkills": strategy.niceToHaveSkills,
        "remotePreference": REMOTE_PREFERENCE,
        "locationQuery": {"city": strategy.locationQuery.city, "state": strategy.locationQuery.state},
        "exclusions": strategy.exclusions,
        "primaryRoles": strategy.primaryRoles
    }

    user_content = f"""Candidate profile:
{json.dumps(candidate_profile, ensure_ascii=False, indent=2)}

Job posting:
- Title: {vacancy.get('title')}
- Company: {vacancy.get('company_name')}
- Location: {vacancy.get('location')}
- Source: {vacancy.get('source')}
- Posted at: {vacancy.get('posted_at')}
- Description: {vacancy.get('description')}
"""

    try:
        completion = client.beta.chat.completions.parse(
            model="gpt-4o-mini",
            messages=[
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_content}
            ],
            response_format=JobScoreResult,
            temperature=0.1
        )
        return completion.choices[0].message.parsed
    except Exception as e:
        logger.error(f"ИИ: Ошибка скоринга вакансии: {e}")
        # Дефолтный фолбэк скоринг при сбое ИИ
        return JobScoreResult(
            score=40,
            breakdown=ScoreBreakdown(titleMatch=5, mustHaveSkillsMatch=10, contractTypeMatch=5, seniorityMatch=10, locationMatch=5, recencyMatch=5),
            gatesFailed=["aiSystemError"],
            matchedMustHave=[],
            missingMustHave=[],
            matchedNiceToHave=[],
            redFlags=["AI Scorer error or timeout"],
            deductions=0,
            recommendation="SKIP",
            reason="AI processing encountered an error.",
            generatedCoverLetter=""
        )

async def score_job_vacancy_async(vacancy: dict, strategy: ProfileStrategy) -> JobScoreResult:
    """
    Асинхронно выполняет строгий ATS-скоринг вакансии.
    """
    logger.info(f"ИИ: Скоринг вакансии '{vacancy.get('title')}' от '{vacancy.get('company_name')}' (async)...")
    
    # system_prompt is the exact same as synchronous version
    system_prompt = """You are a job-fit scorer mirroring a strict ATS + recruiter pipeline. Score a single job posting against candidate profile.
    
=== CRITICAL — SKILL LOOKUP ===
- Authoritative candidate skill inventory = candidate.allSkills.
- candidate.mustHaveSkills / niceToHaveSkills are RANKING SIGNALS for fit, NOT proof of absence.
- Before flagging any JD requirement as missing, search candidate.allSkills literally + common synonyms.
- Synonym map:
  - "CI/CD": Harness, Jenkins, GitHub Actions, GitLab CI, CircleCI, ArgoCD
  - "Version Control" / "Git": Git, GitHub, GitLab, Bitbucket
  - "Testing": Jest, Mocha, Vitest, Junit, Mockito, Pytest, Cypress, Playwright
  - "Containers": Docker, Podman
  - "Orchestration": Kubernetes, K8s, ECS, EKS
  - "SQL": PostgreSQL, MySQL, BigQuery, SQLite
- Treat Git as implicit for ANY SDE/SWE role. Never flag missing Git.
- missingMustHave = JD requirement absent from candidate.allSkills (after synonym expansion).

=== STAGE 1: HARD GATES ===
Apply in order. Any fail -> recommendation="SKIP", score capped 0-25.
- mustHaveSkillsGate: JD's required skills coverage against candidate.allSkills >= 40%. Below 40% -> fail. (Be lenient, focus on core tech).
- contractTypeGate: If the job strictly says "работа в штате", "full-time only", "долгосрочное сотрудничество (годы)", or strictly demands 40h/week permanent employment -> fail. We want freelance/project work!
- locationGate: If location is Russia, CIS (СНГ), or Remote -> pass. If it is a highly competitive Western market (USA/UK/EU) with NO remote/visa sponsorship -> fail. We strongly prefer low competition markets!
- exclusionGate: any exclusions term in JD title -> fail.

=== STAGE 2: WEIGHTED SCORE (0-100) ===
- titleMatch (10): exact match -> 10, adjacent -> 7, loose -> 4, off-domain -> 0.
- mustHaveSkillsMatch (30): ratio of JD-must-haves found in candidate.allSkills * 30.
- contractTypeMatch (20): "Freelance", "contract", "project", "проектная работа", "на неделю", "разовая задача", "MVP" -> 20. "Part-time" -> 15. Unspecified but not strictly full-time -> 10. Strictly Full-time -> 0.
- seniorityMatch (10): fit between candidate.yearsOfExperience and JDrequired.
- locationMatch (20): Russia, CIS, or Remote -> 20. Other low-competition regions -> 15. High-competition (USA/EU) -> 0.
- recencyMatch (10): If job posted_at is within last 3 days -> 10, 4-7 days -> 5, older or missing -> 0.

=== STAGE 3: RED FLAG DEDUCTIONS ===
Only apply deductions from this list:
- JD demands skill candidate lacks and it is absolutely critical -> -10
- Strictly full-time permanent onsite -> -30

=== RECOMMENDATION ===
- All gates pass and score >= 60 -> "APPLY"
- All gates pass and score 30-59 -> "REVIEW" (Save almost all jobs that match basic skills and location)
- Any gate fail OR score < 30 -> "SKIP"
- HARD CAP: We want to collect as many jobs as possible if they match the skills, are project-based, and are in CIS/Russia/Remote. Be generous with "REVIEW".

=== COVER LETTER ===
If the recommendation is "APPLY" or "REVIEW", you MUST generate a customized cover letter in `generatedCoverLetter`.
- Write it in the same language as the job description (Russian or English).
- Make it short, punchy, and highly relevant to the JD requirements.
- Emphasize that you are available for project/contract/freelance work.
- Use placeholders for candidate name.
If recommendation is "SKIP", return an empty string.
"""

    candidate_profile = {
        "candidateName": CANDIDATE_NAME,
        "yearsOfExperience": strategy.yearsOfExperience,
        "seniority": strategy.seniority,
        "allSkills": strategy.allSkills,
        "mustHaveSkills": strategy.mustHaveSkills,
        "niceToHaveSkills": strategy.niceToHaveSkills,
        "remotePreference": REMOTE_PREFERENCE,
        "locationQuery": {"city": strategy.locationQuery.city, "state": strategy.locationQuery.state},
        "exclusions": strategy.exclusions,
        "primaryRoles": strategy.primaryRoles
    }

    user_content = f"""Candidate profile:
{json.dumps(candidate_profile, ensure_ascii=False, indent=2)}

Job posting:
- Title: {vacancy.get('title')}
- Company: {vacancy.get('company_name')}
- Location: {vacancy.get('location')}
- Source: {vacancy.get('source')}
- Posted at: {vacancy.get('posted_at')}
- Description: {vacancy.get('description')}
"""

    try:
        completion = await async_client.beta.chat.completions.parse(
            model="gpt-4o-mini",
            messages=[
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_content}
            ],
            response_format=JobScoreResult,
            temperature=0.1
        )
        return completion.choices[0].message.parsed
    except Exception as e:
        logger.error(f"ИИ: Ошибка асинхронного скоринга вакансии: {e}")
        return JobScoreResult(
            score=40,
            breakdown=ScoreBreakdown(titleMatch=5, mustHaveSkillsMatch=10, contractTypeMatch=5, seniorityMatch=10, locationMatch=5, recencyMatch=5),
            gatesFailed=["aiSystemError"],
            matchedMustHave=[],
            missingMustHave=[],
            matchedNiceToHave=[],
            redFlags=["AI Scorer error or timeout"],
            deductions=0,
            recommendation="SKIP",
            reason="AI processing encountered an error.",
            generatedCoverLetter=""
        )
