FROM python:3.11-slim

# System dependencies for PostGIS / GDAL
RUN apt-get update && apt-get install -y \
    libpq-dev gcc libgdal-dev \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY . .

# Train ML model on build
RUN python -c "import sys; sys.path.insert(0,'..'); exec(open('../ml/train_model.py').read())" 2>/dev/null || true

EXPOSE 5000
CMD ["gunicorn", "-w", "4", "-b", "0.0.0.0:5000", "--timeout", "120", "app:create_app()"]
