FROM python:3.14-slim
WORKDIR /bot
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
COPY requirements.txt .
RUN python -m pip install --no-cache-dir -r requirements.txt && python -m pip check
COPY bstracker/ bstracker/
ENV BSTRACKER_GUILDS=/state
RUN mkdir -m 0700 /state && chown 10001:10001 /state
USER 10001:10001
ENTRYPOINT ["python", "-m", "bstracker"]
CMD ["preview", "aide"]
