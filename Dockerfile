FROM python:3.13-slim
WORKDIR /app
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt
COPY platform_db.py studio.py activity.py missions.py emoji_missions.py emoji_bank.py growth.py commercial.py core.py widgets.py live_tools.py growth_completion.py beta.py billing.py engagement.py stream_widgets.py stream-studio.html stream-overlay.html stream-studio.js stream-overlay.js stream-widgets.css chat_tools.py chat-studio.html chat-studio.js chat-studio.css chat-overlay.html chat-overlay.js chat-overlay.css engagement-overlay.html engagement-overlay.js engagement-overlay.css trust.py trust.html trust.js trust.css server.py super-admin.html super-admin.js super-admin.css index.html ui.js style.css athletic.css overlay.html overlay.js overlay.css manifest.webmanifest app-icon-192.png app-icon-512.png brand-talk2me.png last-overlay.html last-overlay.js last-overlay.css sw.js game-overlay.html game-overlay.js game-overlay.css widget-horse-*.png live-reveal.html live-reveal.js live-reveal.css giveaway-*.webp ./
COPY fetch_display_font.py ./
RUN python fetch_display_font.py
EXPOSE 8000
CMD ["python","server.py"]
