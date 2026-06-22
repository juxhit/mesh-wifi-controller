FROM python:3.12-slim

WORKDIR /app

COPY pyproject.toml README.md alembic.ini ./
COPY mesh ./mesh

RUN pip install --no-cache-dir -e .

ENV MESH_BIND_HOST=0.0.0.0
ENV MESH_BIND_PORT=8000
ENV MESH_DATABASE_URL=sqlite:////data/mesh.db

VOLUME /data

EXPOSE 8000

CMD ["uvicorn", "mesh.main:app", "--host", "0.0.0.0", "--port", "8000"]
