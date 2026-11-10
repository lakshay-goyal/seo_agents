"""seo_agents: explore a website's GitHub repository for SEO, research keywords, propose on-page and technical SEO
changes, and open a pull request with the reports. Start reading at main.py (host) and
seo_pipeline/seo_pipeline_orchestrator.py (the eight steps inside the Docker sandbox). How a run is logged and
evaluated: shared/observability/ (the run log) and agent_evaluation/ (the evaluators and the LLM judge).

Importing the package loads the project's .env file (python-dotenv).
"""

from dotenv import load_dotenv

load_dotenv()
