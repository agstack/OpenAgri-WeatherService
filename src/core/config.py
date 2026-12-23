"""Settings, read from the environment (and a .env file); see env.example and the README."""

import os
import dotenv


dotenv.load_dotenv()


def _flag(name: str) -> bool:
    """On only for 1, true, yes or on (any case). Unset, empty, false, 0 or no mean off."""
    return os.environ.get(name, '').strip().lower() in ('1', 'true', 'yes', 'on')


def _number(name: str, default, cast=float):
    """The setting as a number. Unset or empty (as compose passes an unset ${VAR}) means the default."""
    value = os.environ.get(name, '').strip()
    return cast(value) if value else default

# LOGGING
LOGGING_LEVEL = os.environ.get('LOGGING_LEVEL', 'INFO')

# SERVER
WEATHER_SRV_PORT = os.environ.get('WEATHER_SRV_PORT', '8000')
WEATHER_SRV_HOSTNAME = os.environ.get('WEATHER_SRV_HOSTNAME', 'weathersrv')

# DB
DATABASE_URI = os.environ.get('WEATHER_SRV_DATABASE_URI', 'mongodb://root:root@localhost:27017/')
DATABASE_NAME = os.environ.get('WEATHER_SRV_DATABASE_NAME', 'openagridb')

# Weather providers
OPENWEATHERMAP_API_KEY = os.environ.get('WEATHER_SRV_OPENWEATHERMAP_API_KEY', '')
HISTORY_WEATHER_PROVIDER = os.environ.get('HISTORY_WEATHER_PROVIDER', 'openmeteo')
OM_CACHE_VARIABLES = {
    "daily": [
        "temperature_2m_min",
        "temperature_2m_max",
        "temperature_2m_mean",
        "precipitation_sum",
        "rain_sum",
        "wind_speed_10m_max",
        "wind_gusts_10m_max",
        "wind_direction_10m_dominant"
    ],
    "hourly": [
        "temperature_2m",
        "relative_humidity_2m",
        "precipitation",
        "rain",
        "pressure_msl",
        "surface_pressure",
        "cloud_cover",
        "et0_fao_evapotranspiration",
        "wind_speed_10m",
        "wind_direction_10m",
        "wind_gusts_10m",
        "soil_temperature_0_to_7cm",
        "soil_temperature_7_to_28cm",
        "soil_temperature_28_to_100cm",
        "soil_temperature_100_to_255cm",
        "soil_moisture_0_to_7cm",
        "soil_moisture_7_to_28cm",
        "soil_moisture_28_to_100cm",
        "soil_moisture_100_to_255cm"
    ]
}

# ALLOWED_HOSTS
EXTRA_ALLOWED_HOSTS = os.environ.get('EXTRA_ALLOWED_HOSTS', "*").replace(' ', '').split(',')

# GATEKEEPER
GATEKEEPER_URL = os.environ.get('GATEKEEPER_URL', '').rstrip('/')
WEATHER_SRV_GATEKEEPER_USER = os.environ.get('WEATHER_SRV_GATEKEEPER_USER', '')
WEATHER_SRV_GATEKEEPER_PASSWORD = os.environ.get('WEATHER_SRV_GATEKEEPER_PASSWORD', '')

# APP
CURRENT_WEATHER_DATA_CACHE_TIME = _number('CURRENT_WEATHER_DATA_CACHE_TIME', 1)  # hours
LOCATION_RADIUS_METERS = _number('LOCATION_RADIUS_METERS', 10000, int)

# FARM CALENDAR
PUSH_THI_TO_FARMCALENDAR = _flag('PUSH_THI_TO_FARMCALENDAR')
PUSH_THI_ALERTS_TO_FARMCALENDAR = _flag('PUSH_THI_ALERTS_TO_FARMCALENDAR')
PUSH_FLIGHT_FORECAST_TO_FARMCALENDAR = _flag('PUSH_FLIGHT_FORECAST_TO_FARMCALENDAR')
PUSH_SPRAY_F_TO_FARMCALENDAR = _flag('PUSH_SPRAY_F_TO_FARMCALENDAR')
# Where Farm Calendar is reached. With a GateKeeper, through its proxy, as the other services do, so every call
# passes the GateKeeper's checks; without one, Farm Calendar itself. GATEKEEPER_FARM_CALENDAR_API, when set,
# names another address (older compose files point it straight at Farm Calendar).
GATEKEEPER_FARM_CALENDAR_API = (
    os.environ.get('GATEKEEPER_FARM_CALENDAR_API', '').strip()
    or (f'{GATEKEEPER_URL}/api/proxy/farmcalendar/api/v1' if GATEKEEPER_URL else 'http://farmcalendar:8002/api/v1/')
).rstrip('/')

# TASKS
# Hours between THI pushes. INTERVAL_THI_TO_FARMCALENDAR is the older name some compose files still pass.
INTERVAL_THI_TO_FARMCALENDAR = (_number('INTERVAL_HOURS_THI_TO_FARMCALENDAR', None)
                                or _number('INTERVAL_THI_TO_FARMCALENDAR', 8))

# THI ALERT THRESHOLDS
THI_THRESHOLD_MINOR = _number('THI_THRESHOLD_MINOR', 72.0)
THI_THRESHOLD_MODERATE = _number('THI_THRESHOLD_MODERATE', 79.0)
THI_THRESHOLD_SEVERE = _number('THI_THRESHOLD_SEVERE', 84.0)
THI_THRESHOLD_CRITICAL = float(os.environ.get('THI_THRESHOLD_CRITICAL', 89.0))

# JWT
ACCESS_TOKEN_EXPIRE_MINUTES = int(os.environ.get('ACCESS_TOKEN_EXPIRE_MINUTES', '240'))
KEY = os.environ.get('JWT_KEY', '')
ALGORITHM = os.environ.get('ALGORITHM', 'HS256')
CRYPT_CONTEXT_SCHEME = os.environ.get('CRYPT_CONTEXT_SCHEME', 'bcrypt')
DISABLE_AUTH = os.environ.get('DISABLE_AUTH', 'false').lower() == 'true'
if not KEY and not DISABLE_AUTH:
    raise RuntimeError("JWT_KEY is not set: give it the GateKeeper's signing key (JWT_SIGNING_KEY), "
                       "or set DISABLE_AUTH=true for a service without authentication.")

# The commit this image was built from (set at build time); GET /version reports it to the GateKeeper.
OPENAGRI_COMMIT = os.environ.get('OPENAGRI_COMMIT', '').strip()
