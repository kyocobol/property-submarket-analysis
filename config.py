import os
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = "./data"
OUTPUT_DIR = "./outputs"
load_dotenv(BASE_DIR / ".env")

# RentCast
RENTCAST_API_KEY = os.getenv("RENTCAST_API_KEY")
RENTCAST_URL = "https://api.rentcast.io/v1"
MAX_RADIUS = 1.0

# ArcGIS
ARCGIS_USERNAME = os.getenv("ARCGIS_USERNAME")
ARCGIS_PASSWORD = os.getenv("ARCGIS_PASSWORD")
ARCGIS_URL = "https://www.arcgis.com"
ARCGIS_TOKEN_URL = f"{ARCGIS_URL}/sharing/rest/generateToken"
ARCGIS_ENRICH_URL = "https://geoenrich.arcgis.com/arcgis/rest/services/World/geoenrichmentserver/GeoEnrichment/enrich"

# OpenAI
OPENAI_API_KEY = os.getenv("OPENAI_API_KEY")
OPENAI_MODEL = "gpt-5"

# PandasAI
PANDASAI_MODEL = "o3-mini"
