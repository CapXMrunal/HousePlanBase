FROM python:3.12-slim

WORKDIR /app

COPY server/requirements.txt server/requirements.txt
RUN pip install --no-cache-dir -r server/requirements.txt

COPY . .

ENV PORT=5000
EXPOSE 5000

# No API key needed — this runs a local geometry engine, not an LLM.
CMD ["python", "server/server.py"]
