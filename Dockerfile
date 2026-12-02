FROM python:3.13-slim
WORKDIR /app
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt
COPY platform_db.py studio.py activity.py server.py index.html ui.js style.css overlay.html overlay.js overlay.css ./
EXPOSE 8000
CMD ["python","server.py"]
