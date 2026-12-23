# Weather Service

[![License: Apache 2.0](https://img.shields.io/badge/License-Apache%202.0-blue.svg)](./LICENSE)
![Python](https://img.shields.io/badge/python-3.12+-blue)
![Docker](https://img.shields.io/badge/docker-ready-brightgreen)
[![Last commit](https://img.shields.io/github/last-commit/agstack/OpenAgri-WeatherService.svg?style=flat)](https://github.com/agstack/OpenAgri-WeatherService/commits)


Fast, reliable weather API with 5-day forecasts, agricultural indicators, UAV flight condition predictions, and spray condition forecasts.  
Built with [FastAPI](https://fastapi.tiangolo.com/) for high performance and easy integration.

**IMPORTANT**: This project is in an early stage. Some parts are stable, others need refactoring. We welcome contributors who want to help improve tests, documentation, and code quality.

---

## About

This service was created in the context of the [OpenAgri project](https://horizon-openagri.eu/), funded by the EU’s Horizon Europe research and innovation programme (Grant Agreement no. 101134083).

The Weather Service provides:

- **Forecasts** – 5-day forecasts in JSON and JSON-LD (OCSM) formats  
- **Current weather conditions** – temperature, humidity, wind, sky conditions  
- **Agricultural indicators** – Temperature-Humidity Index (THI)  
- **THI alerts for Farm Calendar** – optional severity-based alerts (`minor`, `moderate`, `severe`, `critical`) linked to THI observations  
- **UAV flight forecasts** – 5-day predictions for UAV flight conditions (by model, filterable)  
- **Spray condition forecasts** – support for agricultural spraying planning  
- **Historical weather API** – daily and hourly values. You can find more info [here](history.md)
- **Offline support** – cache last month’s history for specific locations  
- **Containerized builds** – multi-arch Docker images (AMD64 and ARM64)  

---

## Roadmap

High-level next steps for the Weather Service:

- [ ] Connect with local weather stations for improved ground-truth data  
- [ ] Integrate with additional 3rd party weather APIs  
- [ ] Enhance accuracy of weather, UAV, and spray forecasts by combining multiple data sources  

---

## Quickstart

### Requirements

- `git`
- `docker`
- `docker-compose`

### Installation

## Clone repository:

```bash
git clone https://github.com/agstack/OpenAgri-WeatherService.git
cd OpenAgri-WeatherService
cp env.example .env
```
You will then need to grab an api key for OpenWeatherMap API

## Getting an OpenWeather API Key

Some features of Weather Service use the [OpenWeather API](https://openweathermap.org/api).  
You’ll need your own API key to enable those calls.

1. Create a free account at [openweathermap.org](https://home.openweathermap.org/users/sign_up).
2. After signing up, go to your [API keys page](https://home.openweathermap.org/api_keys).
3. Copy the **default key** or generate a new one.
4. Either save it in the User Dashboard, signed in as a platform admin: *Settings*, *Installation* (it is kept,
   encrypted, by the GateKeeper and used within 5 minutes, without a restart), or add it to your `.env` file:
   ```env
   WEATHER_SRV_OPENWEATHERMAP_API_KEY=your-api-key-here
   ```
   A key saved in the dashboard takes precedence; removing it there returns to the `.env` one.
## Build & Run the service

```bash
docker compose -f docker-compose-x86_64.yml up
```

On ARM64 machines use `docker-compose-arm64.yml` instead. There is no default `docker-compose.yml`, so the `-f` option is needed.
The compose files start MongoDB and the image `ghcr.io/${DOCKER_REGISTRY}/openagri-weatherservice:${TAG}`
(`ghcr.io/openagri-eu/openagri-weatherservice:latest` with the values from `env.example`).

By default, the API documentation is available at:

http://127.0.0.1:8010/docs

(the port is `WEATHER_SRV_PORT`, which `env.example` sets to `8010`)

To build local docker image:
```bash
docker compose -f docker-compose-x86_64.yml up --build
```

## Authentication

All API endpoints require a JWT, except the `/api/v1/forecast/` endpoints.
Setting `DISABLE_AUTH=true` turns the check off.

### Get a token
Tokens come from the OpenAgri GateKeeper: sign in with `POST <gatekeeper>/api/login/`. The service accepts them
because it checks tokens with `JWT_KEY`, the same signing key as the GateKeeper (the compose files pass
`JWT_SIGNING_KEY` from `.env` as `JWT_KEY`). The service has no token endpoint of its own.

**Use the token**

Pass the token as a Bearer header:
```bash
TOKEN="<paste JWT here>"
curl -s "http://127.0.0.1:8010/api/data/weather/?lat=35.0&lon=33.23" \
  -H "Authorization: Bearer $TOKEN"
```

Tip: In Swagger UI (/docs), click Authorize and paste `Bearer <JWT>`.

## API Overview

### Forecasts

- `GET /api/data/forecast5/?lat={lat}&lon={lon}` – 5-day forecast (3-hour intervals, JSON)  
- `GET /api/linkeddata/forecast5/?lat={lat}&lon={lon}` – 5-day forecast (JSON-LD/OCSM)  
- `GET /api/v1/forecast/hourly/?lat={lat}&lon={lon}&days={days}` – Hourly forecast from Open-Meteo (1–16 days, default 5)
- `GET /api/v1/forecast/daily/irrigation/?lat={lat}&lon={lon}&days={days}` – Daily forecast for irrigation from Open-Meteo (1–16 days, default 16)

### Temperature-Humidity Index (THI)

- `GET /api/data/thi/?lat={lat}&lon={lon}` – THI (JSON)  
- `GET /api/linkeddata/thi/?lat={lat}&lon={lon}` – THI (JSON-LD/OCSM)  

### UAV Flight Forecast

- `GET /api/data/flight-forecast5/{uavmodel}/?lat={lat}&lon={lon}` – 5-day UAV forecast (by model)  
- `GET /api/data/flight-forecast5/?lat={lat}&lon={lon}&uavmodels={model}&status_filter={status}` – 5-day UAV forecast (filterable; `status_filter` is `OK`, `MARGINAL` or `NOT OK`)  
- `GET /api/linkeddata/flight-forecast5/` and `GET /api/linkeddata/flight-forecast5/{uavmodel}/` – the same in JSON-LD/OCSM
- `GET /api/data/uav-models/` – Drone models the flight forecast knows

Each 3-hour step is rated `OK`, `MARGINAL` or `NOT OK` against the drone's limits (operating temperature range,
maximum wind speed, precipitation tolerance). The drone list is loaded at startup from `data/drone_registrations.csv`
(mounted at `/data` by the compose files). Model names are matched regardless of case; unknown models are skipped,
and the request returns 404 when none of the requested models is known.

### Spray Condition Forecast

- `GET /api/data/spray-forecast/?lat={lat}&lon={lon}` – 5-day spray forecast (3-hour intervals, JSON)
- `GET /api/linkeddata/spray_forecast/?lat={lat}&lon={lon}` – 5-day spray forecast (JSON-LD/OCSM)
- `GET /api/v1/forecast/hourly/spray/?lat={lat}&lon={lon}&days={days}` – Hourly spray forecast from Open-Meteo (1–16 days, default 5)

Each step is rated `optimal`, `marginal` or `unsuitable`; the worst of these checks decides:

- Temperature: below 4 °C unsuitable, 4–8 °C marginal, 8–18 °C optimal, 18–25 °C marginal, above 25 °C unsuitable
- Wind: below 15 km/h optimal, 15–25 km/h marginal, above 25 km/h unsuitable
- Precipitation: 0 mm optimal, up to 0.1 mm marginal, more unsuitable
- Relative humidity: 60–85 % optimal, 45–60 % or 85–95 % marginal, otherwise unsuitable
- Delta-T: 2–8 °C optimal, 0–2 °C or 8–10 °C marginal, otherwise unsuitable

### Current Weather

- `GET /api/data/weather/?lat={lat}&lon={lon}` – Current conditions (JSON)

### Historical weather data

- `POST /api/v1/history/hourly/` - Hourly history
- `POST /api/v1/history/daily/` - Daily history
- `GET` / `POST /api/v1/locations/locations/` - List or add cached locations (`POST /api/v1/locations/locations/unique/` skips locations within `LOCATION_RADIUS_METERS` of a cached one)

---

## Documentation

- Interactive API docs: [http://127.0.0.1:8010/docs](http://127.0.0.1:8010/docs) (Swagger UI)  
- Full OpenAPI specification (JSON + OCSM JSON-LD) available via endpoints  
- The specification itself: [http://127.0.0.1:8010/openapi.json](http://127.0.0.1:8010/openapi.json)  

## Environment Variables

All The following can be set in a `.env` file or as system environment variables. They can also be found in the 
settings config file `src/core/config.py`. You can also check `env.example` for getting skeleton of the env variables 
to get started with

With Docker Compose, the container gets only the variables listed under `environment:` in the compose file, and
some of them are read from a differently named `.env` entry; that name is given in brackets below. The compose files
do not pass `PUSH_FLIGHT_FORECAST_TO_FARMCALENDAR`, `PUSH_SPRAY_F_TO_FARMCALENDAR`,
the THI thresholds, `HISTORY_WEATHER_PROVIDER`, `CURRENT_WEATHER_DATA_CACHE_TIME` or `LOCATION_RADIUS_METERS`;
add them there to change them. A variable left empty in `.env` reaches the container as an empty value. Number
settings, `PUSH_*` flags and `GATEKEEPER_FARM_CALENDAR_API` treat that as unset (default, or off); for the others
the code default is not used.

### Database and Server settings

We use MongoDB for storing historical weather data. Also MongoDb default port to be exposed is `27017`.

- `WEATHER_SRV_DATABASE_URI` – Database connection URL (default: `mongodb://root:root@localhost:27017/`)
- `WEATHER_SRV_DATABASE_NAME` - Database name (default: `openagridb`)
- `WEATHER_SRV_HOSTNAME` – Hostname under which Gatekeeper reaches this service, used when registering its routes (default: `weathersrv`)
- `WEATHER_SRV_PORT` – Port for the FastAPI server (default: `8000`; `env.example` sets `8010`)

### Jwt and Security settings

Which are typical default values for development and testing. For production, 
you should change these to secure values and manage them safely. Gatekeeper for credentials is recommended.

- `JWT_KEY` (`.env`: `JWT_SIGNING_KEY`) – Secret key for signing JWTs (default: `some-key`)
- `ALGORITHM` (`.env`: `JWT_ALG`) – Algorithm for JWT (default: `HS256`)
- `CRYPT_CONTEXT_SCHEME` (`.env`: `JWT_CRYPT_CONTEXT_SCHEME`) – Password hashing scheme (default: `bcrypt`)
- `ACCESS_TOKEN_EXPIRE_MINUTES` (`.env`: `JWT_ACCESS_TOKEN_EXPIRE_MINUTES`) – Token expiry in minutes (default: `240`)
- `DISABLE_AUTH` – Set to `true` to accept requests without a JWT (default: `false`)

- `GATEKEEPER_URL` (`.env`: `INTERNAL_GK_URL`) – Gatekeeper service URL; when set, the service registers its routes with Gatekeeper and runs the Farm Calendar jobs (default: ``)
- `WEATHER_SRV_GATEKEEPER_USER` (`.env`: `GATEKEEPER_SUPERUSER_USERNAME`) – Gatekeeper username (default: ``)
- `WEATHER_SRV_GATEKEEPER_PASSWORD` (`.env`: `GATEKEEPER_SUPERUSER_PASSWORD`) – Gatekeeper password (default: ``)
- `CURRENT_WEATHER_DATA_CACHE_TIME` - How long, in hours, stored weather, UAV and spray forecast data is reused before it is fetched again, (default: `1`)

### External API Keys

Api keys for 3rd party services, Which the Weather Service uses to fetch weather data. 
Create free accounts to get your own keys, or use Gatekeeper to manage them.

- `WEATHER_SRV_OPENWEATHERMAP_API_KEY` – OpenWeatherMap API key (required for some features). A key saved in the User Dashboard (*Settings*, *Installation*) takes precedence: the service asks the GateKeeper for it at most every 5 minutes (`GET /api/installation-settings/service-keys/`, signed in as `WEATHER_SRV_GATEKEEPER_USER`, which must be the GateKeeper's `SERVICE_ACCOUNT_USERNAME`, default `openagri_services`), and at once after OpenWeatherMap refuses a key. If the GateKeeper can't say, the last key it gave, or this setting, stays in use.
- `HISTORY_WEATHER_PROVIDER` - Weather data provider for historical data and the `/api/v1/forecast/` endpoints (default and only supported value: `openmeteo`)
- `GATEKEEPER_FARM_CALENDAR_API` - Where Farm Calendar is reached. Empty or unset: through the GateKeeper's proxy (`GATEKEEPER_URL` + `/api/proxy/farmcalendar/api/v1`) when `GATEKEEPER_URL` is set, else `http://farmcalendar:8002/api/v1/`. Set it to use another address.

### FARM Calendar settings
Integrations to Farm calendar service for information on this visit 
[OpenAgri-FarmCalendar](https://github.com/agstack/OpenAgri-FarmCalendar),This service allows for manual recording of: 
farmers operations, farmers observations, parcels properties and recording of farms’ assets.

For the usage examples you can check the implementations in `src/scheduler.py`, Which contains various schedules, 
and appropriate debug messages.

When Farm Calendar integration is enabled, the service can push THI observations, UAV flight forecasts,
spray forecasts, and THI heat-stress alerts for cached farm parcels. THI alerts are generated only when
the THI value reaches the configured `minor` threshold or above, and each alert is linked to its source
THI observation in Farm Calendar.

The jobs run only when `GATEKEEPER_URL` is set. Each `PUSH_*` flag is on only when set to `true`, `1`, `yes`
or `on` (any case); empty, `false`, `0` or `no` leave it off.

- `PUSH_THI_TO_FARMCALENDAR` - Push THI observations to farm calendar, (default: off; `env.example` sets `True`)
- `PUSH_THI_ALERTS_TO_FARMCALENDAR` - Enable scheduled THI heat-stress alerts in Farm Calendar, (default: off)
- `PUSH_FLIGHT_FORECAST_TO_FARMCALENDAR` - Push the drone flight forecast to the calendar, only for parcels with drones in Farm Calendar (default: off)
- `PUSH_SPRAY_F_TO_FARMCALENDAR` - Push the spraying forecast to the calendar (default: off)

  Both run once a day as a sliding window over the coming five days: a day's forecast is brought up to date as it
  gets nearer, the day that has come into view is added, and only the observations whose forecast changed are
  replaced. Observations of slots that have passed stay as they were.
- `INTERVAL_HOURS_THI_TO_FARMCALENDAR` - Interval in hours between THI and THI alert pushes, (default: `8`; the older name `INTERVAL_THI_TO_FARMCALENDAR` is also read)

### THI alert thresholds

These variables control the severity band used when `PUSH_THI_ALERTS_TO_FARMCALENDAR` is enabled:

- `THI_THRESHOLD_MINOR` - Minimum THI value that creates an alert (default: `72.0`)
- `THI_THRESHOLD_MODERATE` - Moderate alert threshold (default: `79.0`)
- `THI_THRESHOLD_SEVERE` - Severe alert threshold (default: `84.0`)
- `THI_THRESHOLD_CRITICAL` - Critical alert threshold (default: `89.0`)

### Testing and Misc

Variables related to testings, server and Debug.

- `LOGGING_LEVEL` - values can be `DEBUG` or `info` based on the testing level, (default: `INFO`)
- `EXTRA_ALLOWED_HOSTS` (`.env`: `WEATHER_SRV_EXTRA_ALLOWED_HOSTS`) - Comma-separated hosts allowed in the `Host` header of api requests, (Default: `*`)
- `LOCATION_RADIUS_METERS`- Radius in meters within which a cached location counts as already present, (default, `10000`)

---

## Example Requests

### Current Weather

```bash
curl "http://127.0.0.1:8010/api/data/weather/?lat=35.2&lon=33.3" \
  -H "Authorization: Bearer $TOKEN"
```
**Sample response:**

```json
{
  "id": "3f2b6c1e-8a4d-4e2b-9c7a-1d2e3f4a5b6c",
  "spatial_entity": {"location": {"type": "Point", "coordinates": [35.2, 33.3]}},
  "data": {
    "weather": [{"description": "clear sky"}],
    "main": {"temp": 28.5, "humidity": 62, "pressure": 1012},
    "wind": {"speed": 4.2},
    "dt": 1758196800
  }
}
```

### 5-Day Forecast

```bash
curl "http://127.0.0.1:8010/api/data/forecast5/?lat=35.2&lon=33.3" \
  -H "Authorization: Bearer $TOKEN"
```

### Daily history
```bash
curl -X POST "http://127.0.0.1:8010/api/v1/history/daily/" \
  -H "Authorization: Bearer $TOKEN" \
  -H "Content-Type: application/json" \
  -d '{
    "lat": 35.0,
    "lon": 33.2,
    "start": "2025-07-01",
    "end": "2025-07-03",
    "variables": ["temperature_2m_max", "temperature_2m_min"],
    "radius_km": 10
  }'
```

## Running tests

The tests mock MongoDB (`mongomock-motor`), so they run without a database:

```bash
pip install -r requirements.txt -r requirements-test.txt
pytest
```

`pytest.ini` runs the `tests` folder with coverage of `src` (terminal report, `htmlcov/` and `coverage.xml`).
The Docker image does not include the tests.

## Contributing

We welcome first-time contributions!

See the [contributing guide](CONTRIBUTING.md): it explains how to run the tests (`python -m pytest`) and the code checks (`ruff check .`), which GitHub runs on every push and pull request. Please report security problems privately, as described in [SECURITY.md](SECURITY.md), and follow the [code of conduct](CODE_OF_CONDUCT.md).

You can also open an issue to discuss ideas.

Weather Service is part of OpenAgri project, building tools for agriculture & climate data. Your contribution helps farmers and researchers.

This project exists thanks to all the people who contribute.

<a href="https://github.com/agstack/OpenAgri-WeatherService/graphs/contributors">
<img src="https://avatars.githubusercontent.com/u/1727181?v=4&s=80" width="60px;" alt="@fedjo's Avatar"/><img src="https://avatars.githubusercontent.com/u/369058?v=4&s=80" width="60px;" alt="@arruda's Avatar"/><img src="https://avatars.githubusercontent.com/u/58622550?v=4&s=80" width="60px;" alt="@GuND0Wn151's Avatar"/><img src="https://avatars.githubusercontent.com/u/159937181?v=4&s=80" width="60px;" alt="@Vidushi2709's Avatar"/></a>

## License

This project is licensed under the Apache License 2.0.
See the [LICENSE](LICENSE) file for details.
