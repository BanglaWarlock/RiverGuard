FROM python:3.14-slim

ENV PYTHONUNBUFFERED=1
WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY *.py ./
RUN mkdir -p state

# Runs all the time: wakes at REPORT_TIME, sends what is due. See reporter.py for the other modes.
CMD ["python", "reporter.py"]
