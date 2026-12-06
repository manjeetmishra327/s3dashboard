"""
Market skills helper — works for ANY field.
The LLM reads the job postings and lists the skills each one asks for.
The counting and ranking is done in code, so the numbers are not LLM guesses.
"""

import os
import json
import logging
from collections import Counter
from openai import AsyncOpenAI

logger = logging.getLogger(__name__)
client = AsyncOpenAI(api_key=os.getenv("OPENAI_API_KEY"))
MODEL = "gpt-4o-mini"


def _job_snippet(job: dict) -> str:
    title = job.get("title") or job.get("job_title") or ""
    desc = job.get("description") or job.get("job_description") or ""
    reqs = job.get("skills_required") or []
    if isinstance(reqs, list):
        reqs = "; ".join(str(r) for r in reqs[:6])
    return f"{title}. {reqs}. {desc[:500]}"


async def extract_market_skills(jobs: list, target_role: str, max_jobs: int = 15) -> Counter:
    """Returns Counter of skill -> number of job postings that ask for it."""
    counter = Counter()
    snippets = [_job_snippet(j) for j in (jobs or [])[:max_jobs]]
    snippets = [s for s in snippets if len(s) > 40]
    if not snippets:
        return counter

    numbered = "\n\n".join(f"[{i}] {s}" for i, s in enumerate(snippets))
    system = "You extract the skills employers ask for from job postings in any field. Return only JSON."
    user = (
        f"Target role: {target_role}\n\n"
        "For each job posting below, list up to 8 specific skills, tools or competencies the employer asks for. "
        "Use short canonical lowercase names, for example: sql, excel, seo, stakeholder management, "
        "financial modelling, google analytics, requirements gathering, react. "
        "Include technical and non-technical skills. Skip vague filler such as 'team player'.\n\n"
        f"{numbered}\n\n"
        'Return JSON exactly like: {"jobs": [["skill", "skill"], ["skill"]]} '
        "with one list per posting, in the same order."
    )

    try:
        response = await client.chat.completions.create(
            model=MODEL,
            messages=[
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
            response_format={"type": "json_object"},
            temperature=0,
            max_tokens=1500,
            timeout=30,
        )
        data = json.loads(response.choices[0].message.content)
        for skills in data.get("jobs", []):
            seen = set()
            for s in skills:
                name = str(s).lower().strip()
                if name and len(name) < 40 and name not in seen:
                    seen.add(name)
                    counter[name] += 1
    except Exception as e:
        logger.warning(f"[MarketSkills] extraction failed (non-fatal): {e}")
    return counter


def demand_percentages(counter: Counter, top: int = 15) -> dict:
    """Convert counts to 0-100 demand scores."""
    if not counter:
        return {}
    mx = counter.most_common(1)[0][1]
    return {s: round(c / mx * 100) for s, c in counter.most_common(top)}