"""Sample UK job listings (clearly tagged as sample/demo) used only when no live API keys are set."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List


def get_sample_uk_jobs() -> List[Dict[str, Any]]:
    now = datetime.now(timezone.utc)
    return [
        {
            "source": "sample",
            "external_id": "uk_demo_001",
            "profile_name": "Senior AI & Data Engineer (GenAI / RAG)",
            "company_name": "Northstar Analytics UK",
            "company_details": "London-based enterprise AI & cloud analytics consultancy (250+ employees, FinTech & HealthTech clients).",
            "location": "London, UK (Hybrid)",
            "work_mode": "Hybrid",
            "job_type": "Permanent",
            "employment_schedule": "Full-Time",
            "contract_duration": "",
            "raw_job_type": "permanent full_time",
            "salary_min": "70000",
            "salary_max": "90000",
            "currency": "GBP",
            "posted_at": (now - timedelta(hours=2)).replace(microsecond=0).isoformat(),
            "job_description": (
                "About the Company\nNorthstar Analytics builds production Generative AI platforms for regulated UK enterprises.\n\n"
                "Responsibilities\n- Design and maintain end-to-end RAG pipelines, hybrid retrieval (vector + BM25), and cross-encoder re-ranking.\n"
                "- Build multi-agent workflows with LangGraph, LangChain, and FastAPI.\n"
                "- Integrate governed warehouse layers using Snowflake, dbt, Apache Airflow, and AWS Bedrock.\n"
                "- Implement LLM routing, observability (Datadog/CloudWatch), and automated data quality tests.\n\n"
                "Requirements\n- 4+ years experience in Python, SQL, AWS (S3, Lambda, Step Functions), and modern ELT.\n"
                "- Hands-on production experience with pgvector or ChromaDB, Redis caching, and Docker CI/CD.\n"
                "- Strong dimensional modeling (Star Schema, SCD Type 2).\n\n"
                "Nice to Have\n- Experience with Terraform, Kubernetes, and Model Context Protocol (MCP).\n"
                "- Evaluation frameworks such as Ragas or LangSmith."
            ),
            "apply_portal": "Greenhouse (Sample)",
            "portal_category": "Greenhouse",
            "apply_url": "https://boards.greenhouse.io/northstar-sample/jobs/1001",
            "source_url": "https://boards.greenhouse.io/northstar-sample/jobs/1001",
        },
        {
            "source": "sample",
            "external_id": "uk_demo_002",
            "profile_name": "Data Engineer (Snowflake, dbt, Airflow)",
            "company_name": "Broadland Digital Health",
            "company_details": "Norwich & Cambridge digital health platform supporting NHS data pipelines.",
            "location": "Norwich, UK (Hybrid / Remote UK)",
            "work_mode": "Remote",
            "job_type": "Permanent",
            "employment_schedule": "Full-Time",
            "contract_duration": "",
            "raw_job_type": "permanent full_time",
            "salary_min": "55000",
            "salary_max": "72000",
            "currency": "GBP",
            "posted_at": (now - timedelta(hours=5)).replace(microsecond=0).isoformat(),
            "job_description": (
                "Responsibilities\n- Build scalable Medallion Architecture pipelines on AWS S3 and Snowflake.\n"
                "- Develop modular dbt Core/Cloud models with comprehensive dbt tests and SCD Type 2 tables.\n"
                "- Orchestrate batch and CDC pipelines using Apache Airflow and AWS DMS.\n"
                "- Optimize analytical SQL queries and support BI & AI reporting teams.\n\n"
                "Requirements\n- Strong Python, SQL (PostgreSQL/Snowflake), Apache Spark (PySpark), and Airflow.\n"
                "- Experience with AWS EventBridge, Lambda, and CI/CD.\n\n"
                "Nice to Have\n- Experience with Kafka streaming or Databricks Unity Catalog."
            ),
            "apply_portal": "Lever (Sample)",
            "portal_category": "Lever",
            "apply_url": "https://jobs.lever.co/broadland-sample/2002",
            "source_url": "https://jobs.lever.co/broadland-sample/2002",
        },
        {
            "source": "sample",
            "external_id": "uk_demo_003",
            "profile_name": "Applied AI Engineer — Part-Time",
            "company_name": "Thames LegalTech Labs",
            "company_details": "Boutique UK legal AI startup building document intelligence and contract Q&A assistants.",
            "location": "Remote, UK",
            "work_mode": "Remote",
            "job_type": "Part-Time",
            "employment_schedule": "Part-Time",
            "contract_duration": "",
            "raw_job_type": "part_time permanent",
            "salary_min": "38000",
            "salary_max": "48000",
            "currency": "GBP",
            "posted_at": (now - timedelta(hours=3)).replace(microsecond=0).isoformat(),
            "job_description": (
                "About the Role\nFlexible 24 hours/week part-time Applied AI Engineer role (pro-rata salary).\n\n"
                "Responsibilities\n- Improve semantic chunking, retrieval recall, and guardrails for legal RAG assistants.\n"
                "- Build FastAPI + Pydantic microservices connecting Azure OpenAI and self-hosted Ollama models.\n"
                "- Reduce LLM inference latency using Redis semantic caching and LiteLLM fallbacks.\n\n"
                "Requirements\n- Proven Python, FastAPI, AsyncIO, RAG, and vector databases (pgvector/ChromaDB).\n"
                "- Prompt engineering and hallucination-reduction techniques.\n\n"
                "Nice to Have\n- Legal NLP datasets or OpenTelemetry tracing."
            ),
            "apply_portal": "Direct Email (Sample)",
            "portal_category": "Direct Email",
            "apply_url": "mailto:careers@thameslegaltech-sample.co.uk?subject=Applied%20AI%20Engineer%20Part-Time",
            "source_url": "mailto:careers@thameslegaltech-sample.co.uk",
        },
        {
            "source": "sample",
            "external_id": "uk_demo_004",
            "profile_name": "Contract LLM & Data Platform Engineer",
            "company_name": "Clydebank FinOps Ltd",
            "company_details": "Edinburgh financial services technology firm modernizing internal AI copilots.",
            "location": "Edinburgh, UK (Remote)",
            "work_mode": "Remote",
            "job_type": "Contract",
            "employment_schedule": "Full-Time",
            "contract_duration": "6 months",
            "raw_job_type": "contract 6 months",
            "salary_min": "550",
            "salary_max": "675",
            "currency": "GBP/day",
            "posted_at": (now - timedelta(hours=6)).replace(microsecond=0).isoformat(),
            "job_description": (
                "Responsibilities\n- 6-month Outside IR35 contract delivering Text-to-SQL multi-agent tooling over Snowflake.\n"
                "- Implement MCP servers for secure metadata inspection and Airflow DAG triggers.\n"
                "- Build monitoring dashboards in Datadog tracking token cost, vector lag, and API latency.\n\n"
                "Requirements\n- AWS Bedrock, LiteLLM, Python, SQL, Snowflake, Apache Airflow, and Docker.\n"
                "- Demonstrable RAG optimization and Root-Cause Analysis experience.\n\n"
                "Nice to Have\n- Terraform IaC and AWS CDK."
            ),
            "apply_portal": "Ashby (Sample)",
            "portal_category": "Ashby",
            "apply_url": "https://jobs.ashbyhq.com/clydebank-sample/4004",
            "source_url": "https://jobs.ashbyhq.com/clydebank-sample/4004",
        },
        {
            "source": "sample",
            "external_id": "uk_demo_005",
            "profile_name": "Analytics & Data Engineer (Fixed-Term)",
            "company_name": "Pennine Retail Group",
            "company_details": "Manchester omnichannel retail enterprise migrating legacy reporting to cloud ELT.",
            "location": "Manchester, UK (Hybrid)",
            "work_mode": "Hybrid",
            "job_type": "Fixed-Term",
            "employment_schedule": "Full-Time",
            "contract_duration": "12 months",
            "raw_job_type": "fixed-term 12 months",
            "salary_min": "50000",
            "salary_max": "62000",
            "currency": "GBP",
            "posted_at": (now - timedelta(hours=8)).replace(microsecond=0).isoformat(),
            "job_description": (
                "Responsibilities\n- 12-month fixed-term contract modernizing MySQL/MSSQL CDC replication into S3.\n"
                "- Refactor high-volume dbt models using incremental materialization and surrogate keys.\n"
                "- Deliver Star Schema dimensional models and automated data quality tests.\n\n"
                "Requirements\n- Python, SQL, dbt, Snowflake, AWS DMS, and Airflow.\n\n"
                "Nice to Have\n- Power BI semantic models and Great Expectations."
            ),
            "apply_portal": "Reed.co.uk (Sample)",
            "portal_category": "External / Login Required",
            "apply_url": "https://www.reed.co.uk/jobs/pennine-analytics-sample/5005",
            "source_url": "https://www.reed.co.uk/jobs/pennine-analytics-sample/5005",
        },
    ]
