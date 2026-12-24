import json
import re
import subprocess
from pathlib import Path
from typing import Any, Dict, List, Optional
from urllib.parse import quote_plus

import av
import cv2
import librosa
import mediapipe as mp
import numpy as np
import pandas as pd
import torch
import torch.nn as nn
from faster_whisper import WhisperModel
from mediapipe.tasks import python as mp_python
from mediapipe.tasks.python import vision as mp_vision
from sentence_transformers import SentenceTransformer
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity

from synergy import (
    CrossModuleContext,
    evaluate_career_synergy,
    evaluate_rights_synergy,
)

BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = BASE_DIR / "data"
MODELS_DIR = BASE_DIR / "models"

LOCKED_WEIGHTS = (0.5, 0.2, 0.2, 0.1)  # (semantic, skill, tfidf, preference)
ABSTENTION_THRESHOLD = 0.50

# Jurisdictional scope guard: immediately abstain on non-Indian statutory queries
FOREIGN_JURISDICTION_RE = re.compile(
    r"\b(united states|usa|us|u\.s\.a?\.?|america|american|fmla|california|new york|texas|"
    r"united kingdom|uk|u\.k\.?|britain|british|england|canada|canadian|australia|australian|"
    r"european union|germany|singapore|dubai|uae|u\.a\.e\.?|h1b|h-1b|green card|401k|irs)\b",
    re.IGNORECASE,
)

LEGAL_DISCLAIMER = (
    "Disclaimer: This response is for general workplace-rights awareness in India and does not constitute "
    "legal advice. HER360 is not an official complaint portal. For formal action or case-specific guidance, "
    "consult a qualified legal professional or use official Government of India channels."
)

# Feature C audio & speech constants (must match RAVDESS training config)
AUDIO_SR = 22050
CHUNK_DURATION = 3.0
TARGET_CHUNK_LEN = int(AUDIO_SR * CHUNK_DURATION)

# Common English, Hinglish, and Hindi/Marathi spoken filler words
FILLER_WORDS = {
    "um", "uh", "erm", "like", "actually", "basically", "literally",
    "matlab", "toh", "woh", "haan",
    "मतलब", "तो", "वो", "हाँ", "म्हणजे",
}

# Verified multilingual micro-coaching video catalog (en, hi, mr)
MICRO_COACHING_VIDEO_CATALOG: Dict[str, Dict[str, Dict[str, str]]] = {
    "en": {
        "video_coaching_gaze": {
            "tag": "video_coaching_gaze",
            "language": "en",
            "topic": "Camera Eye-Contact & Posture Drill",
            "title": "How To Talk to the Camera (Maintain Eye Contact without Memorising)",
            "channel": "Salma Jafri",
            "duration": "5:13",
            "youtube_url": "https://www.youtube.com/watch?v=n1yILT7-8F0",
            "embed_url": "https://www.youtube.com/embed/n1yILT7-8F0",
        },
        "video_coaching_voice": {
            "tag": "video_coaching_voice",
            "language": "en",
            "topic": "Vocal Tone & Confident Delivery",
            "title": "Interview Tip: Perfect Your Tone of Voice",
            "channel": "ATD",
            "duration": "2:20",
            "youtube_url": "https://www.youtube.com/watch?v=8znxH49xz9k",
            "embed_url": "https://www.youtube.com/embed/8znxH49xz9k",
        },
        "video_coaching_pace": {
            "tag": "video_coaching_pace",
            "language": "en",
            "topic": "Speaking Speed & Pacing Control",
            "title": "How to Avoid Speaking Too Fast",
            "channel": "London Speech Workshop",
            "duration": "2:05",
            "youtube_url": "https://www.youtube.com/watch?v=xiPZwvuNmu0",
            "embed_url": "https://www.youtube.com/embed/xiPZwvuNmu0",
        },
        "video_coaching_fillers": {
            "tag": "video_coaching_fillers",
            "language": "en",
            "topic": "Eliminating Filler Words",
            "title": "How to Avoid Filler Words",
            "channel": "Alexander Lyon Communication Coach",
            "duration": "3:04",
            "youtube_url": "https://www.youtube.com/watch?v=hUY8DiQgUUg",
            "embed_url": "https://www.youtube.com/embed/hUY8DiQgUUg",
        },
        "video_coaching_confidence": {
            "tag": "video_coaching_confidence",
            "language": "en",
            "topic": "Closing the On-Paper vs On-Camera Confidence Gap",
            "title": "Interview Confidence | 3 Steps to Feel Confident & Impress the Hiring Manager",
            "channel": "Dr. Shadé Zahrai",
            "duration": "7:59",
            "youtube_url": "https://www.youtube.com/watch?v=NA5_WyR6xYM",
            "embed_url": "https://www.youtube.com/embed/NA5_WyR6xYM",
        },
    },
    "hi": {
        "video_coaching_gaze": {
            "tag": "video_coaching_gaze",
            "language": "hi",
            "topic": "Interview Body Language & Eye Contact (Hindi)",
            "title": "Body Language in Interview in Hindi",
            "channel": "PD Classes (Manoj Sharma)",
            "duration": "11:52",
            "youtube_url": "https://www.youtube.com/watch?v=FwQ0Px6PNmM",
            "embed_url": "https://www.youtube.com/embed/FwQ0Px6PNmM",
        },
        "video_coaching_voice": {
            "tag": "video_coaching_voice",
            "language": "hi",
            "topic": "Nervous Voice & Vocal Confidence (Hindi)",
            "title": "Interview Nervous Voice & Voice Confidence Tips in Hindi",
            "channel": "Media Master Class",
            "duration": "13:57",
            "youtube_url": "https://www.youtube.com/watch?v=kYXyi7WD0j4",
            "embed_url": "https://www.youtube.com/embed/kYXyi7WD0j4",
        },
        "video_coaching_pace": {
            "tag": "video_coaching_pace",
            "language": "hi",
            "topic": "Speaking Pace & Clear Delivery (Hindi)",
            "title": "Speed Mein Bolne Ki Aadat Kaise Sudharein",
            "channel": "Media Master Class",
            "duration": "8:39",
            "youtube_url": "https://www.youtube.com/watch?v=XOXPhjN4n1M",
            "embed_url": "https://www.youtube.com/embed/XOXPhjN4n1M",
        },
        "video_coaching_fillers": {
            "tag": "video_coaching_fillers",
            "language": "hi",
            "topic": "Fluent Communication Without Hesitation (Hindi)",
            "title": "Communication Skills Technique for Introverts in Hindi",
            "channel": "GREAT IDEAS GREAT LIFE",
            "duration": "10:18",
            "youtube_url": "https://www.youtube.com/watch?v=5BDOUOWKN7E",
            "embed_url": "https://www.youtube.com/embed/5BDOUOWKN7E",
        },
        "video_coaching_confidence": {
            "tag": "video_coaching_confidence",
            "language": "hi",
            "topic": "Dealing with Interview Anxiety (Hindi)",
            "title": "Dealing with Interview Anxiety",
            "channel": "Anubhav Jain",
            "duration": "6:07",
            "youtube_url": "https://www.youtube.com/watch?v=KVY4z9aNdOc",
            "embed_url": "https://www.youtube.com/embed/KVY4z9aNdOc",
        },
    },
    "mr": {
        "video_coaching_gaze": {
            "tag": "video_coaching_gaze",
            "language": "mr",
            "topic": "Interview Confidence & Presence (Marathi)",
            "title": "Interview Madhye Kase Confident Rahal (Marathi)",
            "channel": "Rahul Sawant",
            "duration": "9:13",
            "youtube_url": "https://www.youtube.com/watch?v=IqT26aRBnVM",
            "embed_url": "https://www.youtube.com/embed/IqT26aRBnVM",
        },
        "video_coaching_confidence": {
            "tag": "video_coaching_confidence",
            "language": "mr",
            "topic": "Overcoming Interview Fear (Marathi)",
            "title": "Interview Chi Bhiti Door Kara (Marathi)",
            "channel": "Rahul Sawant",
            "duration": "5:17",
            "youtube_url": "https://www.youtube.com/watch?v=jEBcJEoAoNA",
            "embed_url": "https://www.youtube.com/embed/jEBcJEoAoNA",
        },
    },
}


def _get_coaching_video(tag: str, preferred_language: str = "en") -> Dict[str, Any]:
    """Returns a curated video in the requested language, falling back with YouTube auto-captions."""
    lang = (preferred_language or "en").strip().lower()[:2]
    if not lang.isalpha():
        lang = "en"

    if lang in MICRO_COACHING_VIDEO_CATALOG and tag in MICRO_COACHING_VIDEO_CATALOG[lang]:
        item = dict(MICRO_COACHING_VIDEO_CATALOG[lang][tag])
        item["captions_fallback"] = False
        return item

    # For Marathi gaps not yet in Marathi catalog, fall back to Hindi; otherwise English + localized captions
    fallback_lang = "hi" if (lang == "mr" and tag in MICRO_COACHING_VIDEO_CATALOG["hi"]) else "en"
    item = dict(MICRO_COACHING_VIDEO_CATALOG[fallback_lang][tag])
    item["embed_url"] = f"{item['embed_url']}?cc_load_policy=1&cc_lang_pref={lang}"
    item["captions_fallback"] = True
    item["requested_language"] = lang
    return item


def _minmax_norm(scores: np.ndarray) -> np.ndarray:
    s_min, s_max = float(np.min(scores)), float(np.max(scores))
    if (s_max - s_min) < 1e-12:
        return np.zeros_like(scores, dtype=float)
    return (scores - s_min) / (s_max - s_min)


_RETURNSHIP_URLS = {
    "rebegin": ("TCS Rebegin Returnship", "https://www.tcs.com/careers/india/rebegin"),
    "rekindle": ("Amazon Rekindle India", "https://atoz.amazon/en-us/jobs/career-programs/rekindle"),
    "restart with infosys": ("Restart with Infosys", "https://www.infosys.com/careers/exclusive-programs.html"),
    "herkey": ("HerKey (Women & Restarters)", "https://www.herkey.com/jobs"),
    "jobsforher": ("HerKey (Women & Restarters)", "https://www.herkey.com/jobs"),
}


def build_apply_links(
    role_title: str,
    work_mode: str = "",
    india_context: Optional[dict] = None,
) -> List[dict]:
    """Build role-specific India job search URLs and curated returnship portal links."""
    indian_titles = []
    returnship_programs = []
    if isinstance(india_context, dict):
        indian_titles = india_context.get("indian_job_titles") or []
        returnship_programs = india_context.get("indian_returnship_programs") or []
    elif india_context is not None:
        indian_titles = getattr(india_context, "indian_job_titles", None) or []
        returnship_programs = getattr(india_context, "indian_returnship_programs", None) or []

    # Use localized Indian job title if present, else clean O*NET title
    search_role = (indian_titles[0] if indian_titles else role_title.split(",")[0]).strip()
    q = quote_plus(search_role)
    slug = re.sub(r"[^a-z0-9]+", "-", search_role.lower()).strip("-")

    linkedin_url = f"https://www.linkedin.com/jobs/search/?keywords={q}&location=India"
    if "remote" in (work_mode or "").lower():
        linkedin_url += "&f_WT=2"

    links = [
        {
            "label": f"LinkedIn Jobs · {search_role}",
            "url": linkedin_url,
            "type": "job_portal",
        },
        {
            "label": f"Naukri · {search_role}",
            "url": f"https://www.naukri.com/{slug}-jobs-in-india?k={q}&l=india",
            "type": "job_portal",
        },
        {
            "label": f"Indeed India · {search_role}",
            "url": f"https://in.indeed.com/jobs?q={q}&l=India",
            "type": "job_portal",
        },
    ]

    seen_urls = {item["url"] for item in links}

    def _add_returnship(label: str, url: str) -> None:
        if url not in seen_urls:
            seen_urls.add(url)
            links.append({"label": label, "url": url, "type": "returnship"})

    _add_returnship("HerKey (Women & Restarters)", "https://www.herkey.com/jobs")
    for prog in returnship_programs:
        prog_l = str(prog).lower()
        for key, (label, url) in _RETURNSHIP_URLS.items():
            if key in prog_l:
                _add_returnship(label, url)
    _add_returnship("TCS Rebegin Returnship", "https://www.tcs.com/careers/india/rebegin")
    _add_returnship("Amazon Rekindle India", "https://atoz.amazon/en-us/jobs/career-programs/rekindle")

    return links


class CareerRecommenderService:
    """Feature A: Locked-in Preference-Aware Hybrid Recommender + Skill-Gap & Roadmap Generator."""

    def __init__(self, embed_model: SentenceTransformer):
        self.embed_model = embed_model

        # Load finalized O*NET datasets
        self.occ_final = pd.read_csv(DATA_DIR / "HER360_Occupations_Final_910.csv")
        self.career_skills_35 = pd.read_csv(DATA_DIR / "HER360_Career_Skills35_Processed.csv")
        self.sw_910 = pd.read_csv(DATA_DIR / "HER360_Software_Skills_910.csv")
        self.rel_final = pd.read_csv(DATA_DIR / "HER360_Related_Occupations_910.csv")

        self.occ_final["Occupation_Text"] = self.occ_final["Occupation_Text"].fillna("")
        self.occ_codes_ordered = self.occ_final["O*NET-SOC Code"].values
        self.occ_titles_map = dict(zip(self.occ_final["O*NET-SOC Code"], self.occ_final["Title"]))
        self.occ_major_groups = np.array([code[:2] for code in self.occ_codes_ordered])

        # 1. TF-IDF index
        self.tfidf_vectorizer = TfidfVectorizer(stop_words="english", ngram_range=(1, 2), min_df=1)
        self.occ_tfidf_matrix = self.tfidf_vectorizer.fit_transform(self.occ_final["Occupation_Text"])

        # 2. Dense semantic embeddings (MiniLM) — cached on disk for fast startup
        occ_emb_cache = DATA_DIR / "occ_embeddings.npy"
        self.occ_embeddings = None
        if occ_emb_cache.exists():
            cached_occ = np.load(occ_emb_cache)
            if cached_occ.shape[0] == len(self.occ_final):
                self.occ_embeddings = cached_occ
        if self.occ_embeddings is None:
            self.occ_embeddings = self.embed_model.encode(
                self.occ_final["Occupation_Text"].tolist(),
                normalize_embeddings=True,
                show_progress_bar=False,
            )
            np.save(occ_emb_cache, self.occ_embeddings)

        # 3. Weighted 35-skill matrix
        skills_df = self.career_skills_35.copy()
        skills_df["Skill_Weight"] = np.where(
            skills_df["Not_Relevant"] == "Y",
            0.0,
            (skills_df["Importance"] / 5.0) * (skills_df["Level"] / 7.0),
        )
        occ_skill_pivot = (
            skills_df.pivot(index="O*NET-SOC Code", columns="Element Name", values="Skill_Weight")
            .reindex(self.occ_codes_ordered)
            .fillna(0.0)
        )
        self.skill_columns = sorted(occ_skill_pivot.columns.tolist())
        occ_skill_pivot = occ_skill_pivot[self.skill_columns]
        self.skill_to_idx = {name: i for i, name in enumerate(self.skill_columns)}
        self.occ_skill_matrix = occ_skill_pivot.values

        # 4. Software tools & Hot Tech lookup
        self.occ_tools_map: Dict[str, List[tuple]] = {code: [] for code in self.occ_codes_ordered}
        for row in self.sw_910[["O*NET-SOC Code", "Workplace Example", "Hot Technology"]].itertuples(index=False):
            tool_name = str(row[1]).strip().lower()
            if tool_name and tool_name != "nan":
                self.occ_tools_map[row[0]].append((tool_name, row[2] == "Y"))

        # 5. Required skills per occupation (Importance >= 3.0)
        req_skills_df = self.career_skills_35[
            (self.career_skills_35["Not_Relevant"] != "Y") & (self.career_skills_35["Importance"] >= 3.0)
        ].copy()
        req_skills_df["Priority"] = (req_skills_df["Importance"] / 5.0) * (req_skills_df["Level"] / 7.0)
        req_skills_df = req_skills_df.sort_values(["O*NET-SOC Code", "Priority"], ascending=[True, False])
        self.occ_req_skills_map = req_skills_df.groupby("O*NET-SOC Code")["Element Name"].apply(list).to_dict()

        # 6. Related career transitions lookup
        tier_order = {"Primary-Short": 0, "Primary-Long": 1, "Supplemental": 2}
        rel_sorted = self.rel_final.copy()
        rel_sorted["Tier_Rank"] = rel_sorted["Relatedness Tier"].map(tier_order).fillna(3)
        rel_sorted = rel_sorted.sort_values(["O*NET-SOC Code", "Tier_Rank"])
        self.occ_related_map = (
            rel_sorted.groupby("O*NET-SOC Code")["Related O*NET-SOC Code"]
            .apply(lambda s: [self.occ_titles_map[c] for c in s[:3] if c in self.occ_titles_map])
            .to_dict()
        )

        # 7. Indian labor market localization lookup (NCO-2015, INR CTC, returnships)
        loc_path = DATA_DIR / "india_localization.json"
        if loc_path.exists():
            with open(loc_path, "r", encoding="utf-8") as f:
                self.india_loc = json.load(f)
        else:
            self.india_loc = {"exact_roles": {}, "major_groups": {}, "default": None}

    def _get_india_localization(self, soc_code: str) -> Optional[Dict[str, Any]]:
        exact = self.india_loc.get("exact_roles", {})
        if soc_code in exact:
            return exact[soc_code]
        major_prefix = soc_code[:2] if soc_code else ""
        major_groups = self.india_loc.get("major_groups", {})
        if major_prefix in major_groups:
            return major_groups[major_prefix]
        return self.india_loc.get("default")

    def _profile_to_text(self, summary_text: str, core_skills: List[str], software_tools: List[str]) -> str:
        return f"{summary_text} Skills: {', '.join(core_skills)}. Tools: {', '.join(software_tools)}."

    def _build_roadmap(self, rec: dict, work_mode: str, weekly_hours: int) -> dict:
        title = rec["title"]
        code = rec["onet_soc_code"]
        matched_skills = rec["matched_core_skills"]
        skill_gaps = rec["priority_skill_gaps"][:3]
        matched_tools = rec["matched_tools"]
        hot_tech_gaps = rec["top_hot_tech_to_learn"][:3]
        related = rec["related_transitions"]

        pace_label = "4–6 weeks" if weekly_hours >= 10 else "6–10 weeks"

        return {
            "Target_Occupation": f"{title} ({code})",
            "Match_Score": rec["hybrid_score"],
            "Stated_Preferences": {
                "Work_Mode": work_mode,
                "Study_Pace": f"{weekly_hours} hrs/week (Est. {pace_label} per upskilling phase)",
            },
            "Why_Recommended": (
                f"Strong alignment with your existing skills ({', '.join(matched_skills[:3]) or 'transferable profile'}) "
                f"and tools ({', '.join(matched_tools[:3]) or 'general workplace tools'})."
            ),
            "Phases": [
                {
                    "Phase": "Phase 1: Refresh & Position Existing Strengths (Weeks 1–2)",
                    "Actions": [
                        f"Highlight your matched core skills on your resume: {', '.join(matched_skills) or 'Core transferable strengths'}.",
                        f"Refresh hands-on fluency in tools you already know: {', '.join(matched_tools) or 'Relevant workplace software'}.",
                        f"Frame past experience around outcomes relevant to {title} roles.",
                    ],
                },
                {
                    "Phase": f"Phase 2: Close Priority Skill & Tool Gaps ({pace_label})",
                    "Actions": [
                        f"Strengthen top missing O*NET core skills: {', '.join(skill_gaps) or 'No major core gaps detected'}.",
                        f"Learn high-demand (Hot Technology) tools for this role: {', '.join(hot_tech_gaps) or 'No major tool gaps detected'}.",
                    ],
                },
                {
                    "Phase": "Phase 3: Proof of Work & Re-entry Applications (Final 2–4 Weeks)",
                    "Actions": [
                        f"Build 1 small portfolio artifact or case study combining {matched_tools[0] if matched_tools else 'your core domain'} with {hot_tech_gaps[0] if hot_tech_gaps else 'a target workflow'}.",
                        f"Target {work_mode} openings and structured returnship programs for {title}.",
                        f"Keep adjacent backup paths open: {', '.join(related) if related else 'Explore related O*NET roles'}.",
                    ],
                },
            ],
        }

    def recommend(
        self,
        summary_text: str,
        core_skills: List[str],
        software_tools: List[str],
        preferred_major_groups: List[str],
        work_mode: str = "Flexible / Remote",
        weekly_hours: int = 8,
        top_k: int = 3,
        cross_module_context: Optional[CrossModuleContext] = None,
    ) -> dict:
        profile_text = self._profile_to_text(summary_text, core_skills, software_tools)

        # Component 1: Semantic
        q_emb = self.embed_model.encode([profile_text], normalize_embeddings=True)[0]
        sem_scores = _minmax_norm(np.array(np.dot(self.occ_embeddings, q_emb), dtype=float))

        # Component 2: Weighted Skills + Software Tools
        user_vec = np.zeros((1, len(self.skill_columns)), dtype=float)
        for s in core_skills:
            if s in self.skill_to_idx:
                user_vec[0, self.skill_to_idx[s]] = 1.0
        core_scores = (
            cosine_similarity(user_vec, self.occ_skill_matrix).flatten()
            if user_vec.sum() > 0
            else np.zeros(len(self.occ_codes_ordered), dtype=float)
        )

        clean_tools = [t.strip().lower() for t in software_tools if t.strip()]
        tool_patterns = [re.compile(r"(?<!\w)" + re.escape(t) + r"(?!\w)") for t in clean_tools]
        sw_scores = np.zeros(len(self.occ_codes_ordered), dtype=float)
        if clean_tools:
            max_possible = len(clean_tools) * 1.2
            for idx, code in enumerate(self.occ_codes_ordered):
                matched_weight = 0.0
                for pat in tool_patterns:
                    best = 0.0
                    for tool_text, is_hot in self.occ_tools_map[code]:
                        if pat.search(tool_text):
                            best = max(best, 1.2 if is_hot else 1.0)
                    matched_weight += best
                sw_scores[idx] = matched_weight / max_possible
        skill_scores = _minmax_norm(0.5 * core_scores + 0.5 * sw_scores)

        # Component 3: TF-IDF
        kw_scores = _minmax_norm(
            cosine_similarity(self.tfidf_vectorizer.transform([profile_text]), self.occ_tfidf_matrix).flatten()
        )

        # Component 4: Explicit Preference
        prefs = set(preferred_major_groups)
        pref_scores = (
            np.array([1.0 if g in prefs else 0.0 for g in self.occ_major_groups], dtype=float)
            if prefs
            else np.zeros(len(self.occ_codes_ordered), dtype=float)
        )

        a, b, g, d = LOCKED_WEIGHTS
        final_scores = a * sem_scores + b * skill_scores + g * kw_scores + d * pref_scores
        top_indices = np.argsort(final_scores)[::-1][:top_k]

        user_skills_set = set(core_skills)
        recommendations = []

        for idx in top_indices:
            code = self.occ_codes_ordered[idx]
            title = self.occ_titles_map[code]

            req_skills = self.occ_req_skills_map.get(code, [])[:8]
            matched_skills = [s for s in req_skills if s in user_skills_set]
            missing_skills = [s for s in req_skills if s not in user_skills_set][:5]

            matched_tools, missing_hot_tools = [], []
            for tool_text, is_hot in self.occ_tools_map.get(code, []):
                if any(pat.search(tool_text) for pat in tool_patterns):
                    if tool_text not in matched_tools:
                        matched_tools.append(tool_text)
                elif is_hot and tool_text not in missing_hot_tools:
                    missing_hot_tools.append(tool_text)

            india_ctx = self._get_india_localization(code)

            item = {
                "onet_soc_code": code,
                "title": title,
                "hybrid_score": round(float(final_scores[idx]), 4),
                "matched_core_skills": matched_skills,
                "priority_skill_gaps": missing_skills,
                "matched_tools": matched_tools[:5],
                "top_hot_tech_to_learn": missing_hot_tools[:5],
                "related_transitions": self.occ_related_map.get(code, []),
                "india_context": india_ctx,
                "apply_links": build_apply_links(title, work_mode, india_ctx),
            }
            recommendations.append(item)

        # Evaluate Cross-Module Synergy (Healthcare pace + Finance budget/runway)
        synergy_report = None
        effective_hours = weekly_hours
        if recommendations:
            top_rec = recommendations[0]
            synergy_report = evaluate_career_synergy(
                top_role_title=top_rec["title"],
                onet_soc_code=top_rec["onet_soc_code"],
                requested_weekly_hours=weekly_hours,
                missing_skills=top_rec["priority_skill_gaps"],
                missing_hot_tech=top_rec["top_hot_tech_to_learn"],
                context=cross_module_context,
            )
            effective_hours = synergy_report["effective_weekly_hours"]

        for item in recommendations:
            item["restart_roadmap"] = self._build_roadmap(item, work_mode, effective_hours)

        return {
            "model_version": "HER360-FeatureA-Hybrid-v1",
            "weights": {"semantic": a, "skills": b, "tfidf": g, "preference": d},
            "recommendations": recommendations,
            "synergy": synergy_report,
        }


class WorkplaceRightsService:
    """Feature B: Source-Grounded Workplace Rights Assistant (India) with Safe Abstention."""

    def __init__(self, embed_model: SentenceTransformer):
        self.embed_model = embed_model

        corpus_v2_path = DATA_DIR / "HER360_Workplace_Rights_Corpus_v2.json"
        corpus_v1_path = DATA_DIR / "HER360_Workplace_Rights_Corpus_v1.json"
        active_corpus_path = corpus_v2_path if corpus_v2_path.exists() else corpus_v1_path

        with open(active_corpus_path, "r", encoding="utf-8") as f:
            corpus = json.load(f)

        self.corpus_df = pd.DataFrame(corpus)
        self.corpus_df["search_text"] = (
            self.corpus_df["act_name"] + " | " +
            self.corpus_df["section"] + " | " +
            self.corpus_df["topic"] + ": " +
            self.corpus_df["text"]
        )

        # Cached on disk for fast startup (auto-refreshes when corpus size changes)
        corpus_emb_cache = DATA_DIR / "corpus_embeddings.npy"
        self.corpus_embeddings = None
        if corpus_emb_cache.exists():
            cached_corpus = np.load(corpus_emb_cache)
            if cached_corpus.shape[0] == len(self.corpus_df):
                self.corpus_embeddings = cached_corpus
        if self.corpus_embeddings is None:
            self.corpus_embeddings = self.embed_model.encode(
                self.corpus_df["search_text"].tolist(),
                normalize_embeddings=True,
                show_progress_bar=False,
            )
            np.save(corpus_emb_cache, self.corpus_embeddings)

    def _abstain_response(self, query: str, confidence: float) -> dict:
        return {
            "query": query,
            "status": "ABSTAINED",
            "confidence_score": round(confidence, 4),
            "answer": (
                "I cannot provide a reliable, source-grounded answer to this question from my verified "
                "Indian workplace-rights corpus. Please consult a qualified legal professional or check "
                "official Government of India portals (India Code: https://www.indiacode.nic.in/, "
                "Ministry of Labour & Employment: https://labour.gov.in/)."
            ),
            "key_points": [],
            "full_legal_text": None,
            "citations": [],
            "disclaimer": LEGAL_DISCLAIMER,
            "cross_module_actions": [],
        }

    def _clean_clause(self, text: str, max_len: int = 240) -> str:
        """Trim noisy statutory markers and cap length cleanly at a sentence/word boundary."""
        cleaned = re.sub(r"\bIndiaCode\b:?\s*", "", text)
        cleaned = re.sub(r"\s*Explanation\.?[—–-].*$", "", cleaned, flags=re.IGNORECASE)
        cleaned = re.sub(r":?\s*Provided\s+(?:further\s+|also\s+)?that.*$", ".", cleaned, flags=re.IGNORECASE)
        cleaned = re.sub(r"^\(\d+[a-z]?\)\s*", "", cleaned).strip()
        cleaned = re.sub(r"\s+", " ", cleaned)
        if len(cleaned) <= max_len:
            return cleaned
        cut = cleaned[:max_len]
        for sep in (". ", "; ", ", "):
            pos = cut.rfind(sep)
            if pos >= max_len // 2:
                return cut[:pos].rstrip(".,; ") + "."
        return cut.rsplit(" ", 1)[0].rstrip(".,; ") + "..."

    def _extract_key_points(self, row: pd.Series, q_emb: np.ndarray, max_clauses: int = 2) -> List[str]:
        """Extract concise, query-matched points directly from a verified statutory row."""
        points: List[str] = [f"{row['section']} ({row['act_name']}): {row['topic']}."]

        raw_text = str(row.get("text") or "").strip()
        if not raw_text:
            return points

        # Split by numbered statutory subsections like (1), (2), (3) first; fall back to sentences
        chunks = re.split(r"(?=\(\d+\)\s)", raw_text)
        if len(chunks) <= 1:
            chunks = re.split(r"(?<=[.!?])\s+", raw_text)

        candidates = []
        for ch in chunks:
            c = self._clean_clause(ch)
            if len(c) >= 35 and c not in candidates:
                candidates.append(c)

        if not candidates:
            return points

        cand_embs = self.embed_model.encode(candidates, normalize_embeddings=True, show_progress_bar=False)
        cand_scores = np.dot(cand_embs, q_emb)
        best_indices = np.argsort(cand_scores)[::-1][:max_clauses]

        for i in sorted(best_indices):
            points.append(candidates[int(i)])

        return points

    def ask(self, query: str, top_k: int = 2, threshold: float = ABSTENTION_THRESHOLD) -> dict:
        # Step 1: Jurisdictional scope guard (blocks foreign labor law queries immediately)
        if FOREIGN_JURISDICTION_RE.search(query):
            return self._abstain_response(query, confidence=0.0)

        # Step 2: Dense semantic retrieval against verified Indian statutory corpus
        q_emb = self.embed_model.encode([query], normalize_embeddings=True)[0]
        scores = np.array(np.dot(self.corpus_embeddings, q_emb), dtype=float)
        top_idx = np.argsort(scores)[::-1][:top_k]
        top_score = float(scores[top_idx[0]])

        # Step 3: Conservative confidence gate
        if top_score < threshold:
            return self._abstain_response(query, confidence=top_score)

        citations = []
        full_parts = []
        key_points: List[str] = []

        for rank, idx in enumerate(top_idx):
            if float(scores[idx]) >= threshold - 0.05:
                row = self.corpus_df.iloc[idx]
                full_parts.append(f"[{row['section']} - {row['topic']}]\n{row['text']}")
                citations.append({
                    "doc_id": row["doc_id"],
                    "act_name": row["act_name"],
                    "section": row["section"],
                    "official_channel": row["official_channel"],
                    "source_url": row["source_url"],
                    "last_verified_date": row["last_verified_date"],
                    "similarity_score": round(float(scores[idx]), 4),
                })
                # Primary section gets headline + 2 closest clauses; secondary gets headline only
                if rank == 0:
                    key_points.extend(self._extract_key_points(row, q_emb, max_clauses=2))
                else:
                    key_points.append(f"Related — {row['section']} ({row['act_name']}): {row['topic']}.")

        cross_module_actions = evaluate_rights_synergy(citations)
        concise_answer = "\n".join(f"• {pt}" for pt in key_points)

        return {
            "query": query,
            "status": "ANSWERED",
            "confidence_score": round(top_score, 4),
            "answer": concise_answer,
            "key_points": key_points,
            "full_legal_text": "\n\n".join(full_parts),
            "citations": citations,
            "disclaimer": LEGAL_DISCLAIMER,
            "cross_module_actions": cross_module_actions,
        }


class VocalConfidenceCNNBiLSTM(nn.Module):
    """1D-CNN + BiLSTM vocal prosody classifier trained on RAVDESS."""

    def __init__(self, in_channels: int = 82):
        super().__init__()
        self.conv = nn.Sequential(
            nn.Conv1d(in_channels, 128, kernel_size=5, padding=2),
            nn.BatchNorm1d(128),
            nn.ReLU(),
            nn.MaxPool1d(2),
            nn.Dropout(0.2),
            nn.Conv1d(128, 128, kernel_size=3, padding=1),
            nn.BatchNorm1d(128),
            nn.ReLU(),
            nn.MaxPool1d(2),
            nn.Dropout(0.2),
        )
        self.bilstm = nn.LSTM(
            input_size=128,
            hidden_size=64,
            num_layers=1,
            batch_first=True,
            bidirectional=True,
        )
        self.classifier = nn.Sequential(
            nn.Linear(256, 64),
            nn.ReLU(),
            nn.Dropout(0.3),
            nn.Linear(64, 1),
        )

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        h = self.conv(x)
        h = h.permute(0, 2, 1)
        lstm_out, _ = self.bilstm(h)
        mean_pool = lstm_out.mean(dim=1)
        max_pool = lstm_out.max(dim=1).values
        fused = torch.cat([mean_pool, max_pool], dim=1)
        return self.classifier(fused).squeeze(-1)


class InterviewCoachService:
    """Feature C: 3-Stream Multimodal Video Interview & Pitch Analyzer (Audio DL + MediaPipe + Multilingual Whisper)."""

    def __init__(self):
        self.device = torch.device("cpu")
        self.is_ready = False
        self.vocal_model: Optional[VocalConfidenceCNNBiLSTM] = None
        self.chan_mean: Optional[np.ndarray] = None
        self.chan_std: Optional[np.ndarray] = None
        self.face_landmarker: Optional[mp_vision.FaceLandmarker] = None
        self.whisper_asr: Optional[WhisperModel] = None

        model_path = MODELS_DIR / "feature_c_vocal_model.pt"
        scaler_path = MODELS_DIR / "feature_c_scaler.npz"
        landmarker_path = MODELS_DIR / "face_landmarker.task"

        if model_path.exists() and scaler_path.exists() and landmarker_path.exists():
            scaler_data = np.load(scaler_path)
            self.chan_mean = scaler_data["mean"]
            self.chan_std = scaler_data["std"]

            self.vocal_model = VocalConfidenceCNNBiLSTM(in_channels=82).to(self.device)
            self.vocal_model.load_state_dict(torch.load(model_path, map_location=self.device))
            self.vocal_model.eval()

            base_options = mp_python.BaseOptions(model_asset_path=str(landmarker_path))
            landmarker_options = mp_vision.FaceLandmarkerOptions(
                base_options=base_options,
                running_mode=mp_vision.RunningMode.IMAGE,
                num_faces=1,
            )
            self.face_landmarker = mp_vision.FaceLandmarker.create_from_options(landmarker_options)
            # Multilingual Whisper ("tiny") supports English, Hindi, Marathi, and other Indian languages
            self.whisper_asr = WhisperModel("tiny", device="cpu", compute_type="int8")
            self.is_ready = True

    def _extract_mono_audio(self, video_path: str, target_sr: int = AUDIO_SR) -> np.ndarray:
        """Extracts mono float32 waveform directly from video using bundled PyAV (no external ffmpeg needed)."""
        try:
            with av.open(video_path) as container:
                if not container.streams.audio:
                    return np.zeros(target_sr, dtype=np.float32)
                resampler = av.AudioResampler(format="fltp", layout="mono", rate=target_sr)
                chunks = []
                for frame in container.decode(audio=0):
                    for resampled_frame in resampler.resample(frame):
                        chunks.append(resampled_frame.to_ndarray().flatten())
                if chunks:
                    return np.concatenate(chunks).astype(np.float32)
        except Exception:
            pass

        # Fallback if system ffmpeg is available
        wav_tmp = f"{video_path}.wav"
        subprocess.run(
            ["ffmpeg", "-y", "-i", video_path, "-ac", "1", "-ar", str(target_sr), wav_tmp],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            check=True,
        )
        y, _ = librosa.load(wav_tmp, sr=target_sr, mono=True)
        Path(wav_tmp).unlink(missing_ok=True)
        return y.astype(np.float32)

    def _analyze_video_stream(self, video_path: str, sample_fps: int = 3) -> dict:
        cap = cv2.VideoCapture(video_path)
        native_fps = cap.get(cv2.CAP_PROP_FPS) or 25.0
        step = max(1, int(round(native_fps / sample_fps)))

        face_detected_frames = 0
        eye_contact_frames = 0
        nose_positions = []

        frame_idx = 0
        while cap.isOpened():
            ret, frame = cap.read()
            if not ret:
                break
            if frame_idx % step == 0:
                rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
                mp_img = mp.Image(image_format=mp.ImageFormat.SRGB, data=rgb)
                res = self.face_landmarker.detect(mp_img)

                if res.face_landmarks:
                    face_detected_frames += 1
                    lm = res.face_landmarks[0]
                    nose = np.array([lm[1].x, lm[1].y])
                    left_eye = np.array([lm[33].x, lm[33].y])
                    right_eye = np.array([lm[263].x, lm[263].y])
                    forehead = np.array([lm[10].x, lm[10].y])
                    chin = np.array([lm[152].x, lm[152].y])

                    nose_positions.append(nose)

                    d_left = np.linalg.norm(nose - left_eye)
                    d_right = np.linalg.norm(nose - right_eye)
                    yaw_ratio = d_left / (d_left + d_right + 1e-6)

                    d_top = np.linalg.norm(nose - forehead)
                    d_full = np.linalg.norm(chin - forehead) + 1e-6
                    pitch_ratio = d_top / d_full

                    if 0.36 <= yaw_ratio <= 0.64 and 0.35 <= pitch_ratio <= 0.68:
                        eye_contact_frames += 1
            frame_idx += 1
        cap.release()

        if face_detected_frames == 0:
            return {"eye_contact_pct": 0.0, "posture_stability_pct": 0.0, "visual_score": 0.0}

        eye_contact_pct = (eye_contact_frames / face_detected_frames) * 100.0
        jitter = float(np.mean(np.std(np.array(nose_positions), axis=0))) if len(nose_positions) > 1 else 0.0
        stability_pct = max(0.0, min(100.0, (1.0 - jitter * 6.0) * 100.0))
        visual_score = 0.65 * eye_contact_pct + 0.35 * stability_pct

        return {
            "eye_contact_pct": round(eye_contact_pct, 1),
            "posture_stability_pct": round(stability_pct, 1),
            "visual_score": round(visual_score, 1),
        }

    def _analyze_audio_and_speech(self, y: np.ndarray) -> dict:
        duration_sec = max(1.0, len(y) / AUDIO_SR)

        # 1. Sliding 3-sec window inference using trained 1D-CNN-BiLSTM (language-agnostic prosody)
        chunk_probs = []
        for start in range(0, max(1, len(y) - TARGET_CHUNK_LEN + 1), TARGET_CHUNK_LEN):
            chunk = y[start : start + TARGET_CHUNK_LEN]
            if len(chunk) < TARGET_CHUNK_LEN:
                chunk = np.pad(chunk, (0, TARGET_CHUNK_LEN - len(chunk)))
            if np.max(np.abs(chunk)) > 0:
                chunk = chunk / np.max(np.abs(chunk))
            mfcc = librosa.feature.mfcc(y=chunk, sr=AUDIO_SR, n_mfcc=40)
            seq = np.vstack([
                mfcc,
                librosa.feature.delta(mfcc),
                librosa.feature.rms(y=chunk),
                librosa.feature.zero_crossing_rate(y=chunk),
            ]).astype(np.float32)
            seq_norm = (seq[None, :, :] - self.chan_mean) / self.chan_std
            with torch.no_grad():
                prob = torch.sigmoid(self.vocal_model(torch.tensor(seq_norm).to(self.device))).item()
                chunk_probs.append(prob)

        vocal_confidence = float(np.mean(chunk_probs)) * 100.0 if chunk_probs else 50.0

        # Hesitation pause count (> 0.6s low-energy silence)
        intervals = librosa.effects.split(y, top_db=28)
        hesitation_pauses = 0
        for i in range(1, len(intervals)):
            gap_sec = (intervals[i][0] - intervals[i - 1][1]) / AUDIO_SR
            if gap_sec >= 0.6:
                hesitation_pauses += 1

        # 2. Multilingual Whisper speech metrics (pass 16kHz numpy array directly)
        y_16k = librosa.resample(y, orig_sr=AUDIO_SR, target_sr=16000)
        segments, info = self.whisper_asr.transcribe(y_16k.astype(np.float32), beam_size=1)
        transcript = " ".join(s.text.strip() for s in segments).strip()
        detected_language = getattr(info, "language", "en") or "en"

        # Whitespace tokenization preserves Devanagari combining marks (matras) accurately
        cleaned_text = re.sub(r"[^\w\s\u0900-\u097F]", " ", transcript.lower())
        words = [w for w in cleaned_text.split() if w]
        wpm = (len(words) / duration_sec) * 60.0
        filler_count = sum(1 for w in words if w in FILLER_WORDS)

        pace_penalty = max(0.0, abs(wpm - 130.0) - 20.0) * 0.8
        filler_penalty = filler_count * 4.0
        fluency_score = max(0.0, min(100.0, 100.0 - pace_penalty - filler_penalty))

        return {
            "vocal_confidence_score": round(vocal_confidence, 1),
            "hesitation_pauses": hesitation_pauses,
            "speaking_rate_wpm": round(wpm, 1),
            "filler_word_count": filler_count,
            "fluency_score": round(fluency_score, 1),
            "detected_language": detected_language,
            "transcript_preview": transcript,
        }

    def analyze_video(
        self,
        video_path: str,
        target_role: str = "Data Analyst",
        feature_a_skill_match_pct: float = 84.0,
        preferred_language: str = "auto",
    ) -> dict:
        if not self.is_ready:
            raise RuntimeError(
                "Feature C model weights not found in career/backend/models/. "
                "Place feature_c_vocal_model.pt, feature_c_scaler.npz, and face_landmarker.task there."
            )

        y = self._extract_mono_audio(video_path, target_sr=AUDIO_SR)
        vis = self._analyze_video_stream(video_path)
        aud = self._analyze_audio_and_speech(y)

        # Late Multimodal Fusion (45% Vocal DL + 35% Visual MediaPipe + 20% Speech Fluency)
        delivery_score = round(
            0.45 * aud["vocal_confidence_score"]
            + 0.35 * vis["visual_score"]
            + 0.20 * aud["fluency_score"],
            1,
        )

        # Novelty Metric: On-Paper Skill Readiness (Feature A) vs On-Camera Delivery (Feature C)
        readiness_gap = round(feature_a_skill_match_pct - delivery_score, 1)

        # Resolve coaching language (auto-detected spoken language or explicit user choice)
        pref = (preferred_language or "auto").strip().lower()
        active_lang = aud.get("detected_language", "en") if pref == "auto" else pref[:2]

        tips = []
        recommended_videos = []
        seen_urls = set()

        def _add_video(tag: str) -> None:
            vid = _get_coaching_video(tag, active_lang)
            if vid["youtube_url"] not in seen_urls:
                seen_urls.add(vid["youtube_url"])
                recommended_videos.append(vid)

        if vis["eye_contact_pct"] < 70.0:
            tips.append("Look directly at the webcam lens rather than reading notes on screen to improve eye contact.")
            _add_video("video_coaching_gaze")

        if aud["vocal_confidence_score"] < 65.0 or aud["hesitation_pauses"] >= 3:
            tips.append("Your vocal tone showed slight tension/pauses; pause silently for 1 second between thoughts instead of rushing.")
            _add_video("video_coaching_voice")

        if aud["speaking_rate_wpm"] > 155:
            tips.append(f"Your speaking speed ({aud['speaking_rate_wpm']} WPM) is fast; aim for 120–140 WPM for executive clarity.")
            _add_video("video_coaching_pace")

        if aud["filler_word_count"] >= 3:
            tips.append(f"Detected {aud['filler_word_count']} filler words; replace fillers with a brief silent breath.")
            _add_video("video_coaching_fillers")

        if readiness_gap >= 15.0:
            _add_video("video_coaching_confidence")

        if not tips:
            tips.append("Strong, composed on-camera delivery! Your vocal tone and eye contact match your on-paper readiness.")

        return {
            "model_version": "HER360-FeatureC-Multimodal-v1",
            "target_role": target_role,
            "coaching_language": active_lang,
            "on_paper_skill_score_pct": feature_a_skill_match_pct,
            "on_camera_delivery_score_pct": delivery_score,
            "paper_vs_camera_gap_pct": readiness_gap,
            "visual_metrics": vis,
            "audio_and_fluency_metrics": aud,
            "deterministic_coaching_tips": tips,
            "recommended_micro_videos": recommended_videos,
        }