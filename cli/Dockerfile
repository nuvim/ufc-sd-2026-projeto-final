FROM python:3.12-slim

WORKDIR /app

COPY cli/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY cli/cli.py ./

ENTRYPOINT ["python", "-u", "cli.py"]
CMD ["--help"]

