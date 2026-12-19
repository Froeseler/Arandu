FROM python:3.12-slim
WORKDIR /app
COPY core/ core/
COPY config/routing.toml config/routing.toml
COPY models/ models/
COPY skills/ skills/
COPY main.py main.py
USER 65534:65534
ENTRYPOINT ["python", "-B", "main.py"]
CMD ["catalog"]
