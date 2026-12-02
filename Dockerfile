FROM python:3.13-slim
WORKDIR /app
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
COPY platform_db.py server.py index.html ui.js style.css ./
EXPOSE 8000
CMD ["python","server.py"]
