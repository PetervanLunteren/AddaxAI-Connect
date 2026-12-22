# Python 3.12, not 3.11 like the other services: sparrow-comm needs 3.12 or
# newer. This service does not use the shared library, so the versions never
# meet.
FROM python:3.12-slim

WORKDIR /app

COPY services/sparrow-receiver/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# pip can print a dependency ERROR line and still exit 0. pip check turns
# that into a failed build.
RUN pip check

COPY services/sparrow-receiver/main.py .

CMD ["uvicorn", "--factory", "main:app_from_env", "--host", "0.0.0.0", "--port", "8000", "--proxy-headers"]
