FROM python:3.12-slim

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY . .

ENV PORT=8000
EXPOSE 8000

# EXPERIMENT_CSV, DASHBOARD_ADMIN_TOKEN, ANTHROPIC_API_KEY are optional env
# vars — see DEPLOY.md. Without them: synthetic data + demo (free) narrative.
CMD ["sh", "-c", "uvicorn webapp.main:app --host 0.0.0.0 --port ${PORT}"]
