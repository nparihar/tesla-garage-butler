FROM python:3.11-slim

LABEL maintainer="Tesla Garage Butler"
LABEL description="Automatically detect your Tesla at the garage and open the door"
LABEL net.unraid.docker.webui="http://[IP]:[PORT:8555]/dashboard"
LABEL net.unraid.docker.icon="https://raw.githubusercontent.com/nparihar/tesla-garage-butler/main/icon.png"

# Set working directory
WORKDIR /app

# Install dependencies
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Copy application code
COPY app/ ./app/

# Create config directory
RUN mkdir -p /config

# Environment variables
ENV CONFIG_DIR=/config
ENV PYTHONUNBUFFERED=1
ENV PYTHONDONTWRITEBYTECODE=1

# Expose port
EXPOSE 8555

# Health check
HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://localhost:8555/health')" || exit 1

# Run the application
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8555"]
