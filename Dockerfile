# Dfs app: static frontend + weather proxy. Small, stdlib-only Python.
FROM python:3.12-slim
WORKDIR /app
COPY server.py .
COPY public ./public
EXPOSE 8901
CMD ["python", "server.py"]
