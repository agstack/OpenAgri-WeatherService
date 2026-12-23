"""Farm Calendar, through GateKeeper: its parcels and drones, and the THI, flight and spraying forecasts
and THI alerts the service sends to it.
"""

import logging
import asyncio
import json
import re
import time
from datetime import datetime, timedelta, timezone
from typing import Optional, Tuple
from uuid import uuid4

from fastapi import FastAPI, HTTPException
import backoff

from src.core import config
from src import utils
from src.core.exceptions import RefreshJWTTokenError
from src.models.uav import UAVModel
from src.openagri_services.base import MicroserviceClient
from src.openagri_services.interoperability import (
    HasAgriParcel, MadeBySensorSchema, ObservationSchema, QuantityValueSchema, AlertSchema, RelatedObservation,
)


logger = logging.getLogger(__name__)

def _uuid_of(urn: str) -> str:
    """The id at the end of a Farm Calendar URN (urn:farmcalendar:Parcel:<id>); a bare id comes back as it is."""
    return urn.rsplit(':', 1)[-1]


def _slot(time_value, sensor) -> tuple:
    """What a forecast observation is matched on: its time as a UTC instant (to the second) and its sensor name."""
    if isinstance(time_value, datetime):
        at = time_value
    else:
        at = datetime.fromisoformat(str(time_value).replace('Z', '+00:00'))
    if at.tzinfo is None:
        at = at.replace(tzinfo=timezone.utc)
    return at.astimezone(timezone.utc).replace(microsecond=0), sensor or None


def thi_title(parcel_identifier: str, thi: float) -> str:
    """The calendar entry's title for a THI reading: the value first, then the parcel, so the number is read at a
    glance in the week and month views (AgStack Farm Calendar #135). A long parcel name is cut to 12 characters."""
    parcel = parcel_identifier if len(parcel_identifier) <= 12 else f"{parcel_identifier[:12]}..."
    return f"THI {round(thi, 2)}: {parcel}"


class FarmCalendarServiceClient(MicroserviceClient):

    """The Farm Calendar client of the scheduled jobs."""
    def __init__(self, app: FastAPI):
        super().__init__(base_url=config.GATEKEEPER_FARM_CALENDAR_API, service_name="Farm Calendar", app=app)

    @backoff.on_exception(
        backoff.expo,
        (HTTPException, RefreshJWTTokenError),
        # The following lambda uses `self.app` instance from `details` argument to run
        # the `setup_authentication_tokens` method in an async contenxt using the running event loop
        on_backoff=lambda details: asyncio.create_task(details['args'][0].app.setup_authentication_tokens()),
        max_tries=3
    )
    async def fetch_or_create_activity_type(self, activity_type: str, description: str, category="observation") -> str:
        """The id of the activity type with this name, created when Farm Calendar doesn't have it."""
        act_jsonld = await self.get(f'/FarmCalendarActivityTypes/?name={activity_type}')

        if not self._get_activity_type_id(act_jsonld):
            json_payload = {
                "name": activity_type,
                "description": description,
                "category": category
            }
            act_jsonld = await self.post('/FarmCalendarActivityTypes/', json=json_payload)

        return self._get_activity_type_id(act_jsonld)

    async def fetch_or_create_thi_activity_type(self) -> str:
        """The id of the THI observation activity type, created when missing."""
        self.thi_activity_type = await self.fetch_or_create_activity_type(
            'THI_Observation',
            'Activity type collecting observed values for Temperature Humidity Index'
        )
        return self.thi_activity_type

    async def fetch_or_create_flight_forecast_activity_type(self) -> str:
        """The id of the flight forecast observation activity type, created when missing."""
        self.ff_activity_type = await self.fetch_or_create_activity_type(
            'Flight_Forecast_Observation',
            'Activity type collecting observed values for UAV Flight Forecast'
        )
        return self.ff_activity_type

    async def fetch_or_create_spray_forecast_activity_type(self) -> str:
        """The id of the spraying forecast observation activity type, created when missing."""
        self.sp_activity_type = await self.fetch_or_create_activity_type(
            'Spray_Forecast_Observation',
            'Activity type collectins observed values for spray conditions forecast'
        )
        return self.sp_activity_type

    def _get_activity_type_id(self, jsonld: dict) -> str:
        graph = jsonld.get("@graph", [{}])
        return graph[0].get("@id", "") if graph else ""

    def _get_graph_id(self, jsonld: dict) -> str:
        graph = jsonld.get("@graph", [{}])
        return graph[0].get("@id", "") if graph else ""

    @backoff.on_exception(
        backoff.expo,
        (HTTPException,RefreshJWTTokenError),
        on_backoff=lambda details: asyncio.create_task(details['args'][0].app.setup_authentication_tokens()),
        max_tries=3
    )
    async def fetch_locations(self):
        """Farm Calendar's parcels with their farm, identifier and a location (lat, lon).

        Two calls: the parcels and the farms (for their names), whatever the number of parcels.
        """
        response = await self.get('/FarmParcels/')
        farm_names = await self._farm_names()

        locations = []
        for parcel in response.get("@graph", []):
            lat = parcel.get("location", {}).get("lat")
            lon = parcel.get("location", {}).get("long")
            identifier = parcel.get("identifier", "Unknown")
            parcel_id = parcel.get("@id", "")
            farm_id = (parcel.get("farm") or {}).get("@id", "")
            farm_name = farm_names.get(farm_id.split(":")[-1], "Unknown Farm")

            if lat is not None and lon is not None:
                locations.append({
                    "lat": lat,
                    "lon": lon,
                    "identifier": identifier,
                    "parcel_id": parcel_id,
                    "farm_name": farm_name
                })
            else:
                # Fallback: Extract first lat, lon from WKT polygon
                wkt = parcel.get("hasGeometry", {}).get("asWKT", "")
                coords = self._parse_wkt(wkt)
                if coords:
                    locations.append({
                        "lat": coords[0],
                        "lon": coords[1],
                        "identifier": identifier,
                        "parcel_id": parcel_id,
                        "farm_name": farm_name
                    })
            logger.debug(f"Processing parcel {identifier} at lat: {lat}, lon: {lon}")
        return locations

    async def _farm_names(self) -> dict:
        """The farms' names by the UUID in their id (urn:farmcalendar:Farm:uuid), from one call."""
        try:
            response = await self.get('/Farm/')
        except Exception as e:
            # Re-raise auth/HTTP-related exceptions so backoff can handle retries/token refresh.
            if isinstance(e, (HTTPException, RefreshJWTTokenError)):
                raise
            logger.warning(f"Could not fetch the farm names: {e}")
            return {}
        return {farm.get("@id", "").split(":")[-1]: farm.get("name", "Unknown Farm")
                for farm in response.get("@graph", []) if farm.get("@id")}

    # Extract first coordinate pair (lat, lon) from WKT POLYGON
    def _parse_wkt(self, wkt: str) -> Optional[Tuple[float, float]]:
        match = re.search(r"POLYGON\(\(\s*([\d\.\-]+) ([\d\.\-]+)", wkt)
        if match:
            lon, lat = float(match.group(1)), float(match.group(2))
            return lat, lon
        return

    async def fetch_and_cache_locations(self):
        """Reads the parcels and keeps them in app.state."""
        self.app.state.locations = await self.fetch_locations()
        logging.info(f"Cached {len(self.app.state.locations)} locations.")

    @backoff.on_exception(
        backoff.expo,
        (HTTPException, RefreshJWTTokenError),
        on_backoff=lambda details: asyncio.create_task(details['args'][0].app.setup_authentication_tokens()),
        max_tries=3
    )
    async def fetch_uavs(self):
        """The models of the drones registered in Farm Calendar (agricultural machines), by parcel."""
        response = await self.get('/AgriculturalMachines/')
        known_models = [uav.model for uav in await UAVModel.find_all().to_list()]
        return utils.drone_models_by_parcel(response.get("@graph", []), known_models)

    async def fetch_and_cache_uavs(self):
        """Reads the drones and keeps their models per parcel in app.state: {parcel id: [model, ...]}."""
        self.app.state.uavmodels = await self.fetch_uavs()
        drones = sum(len(models) for models in self.app.state.uavmodels.values())
        logging.info(f"Cached {drones} drone models on {len(self.app.state.uavmodels)} parcels.")

    @backoff.on_exception(
        backoff.expo,
        (HTTPException, RefreshJWTTokenError),
        on_backoff=lambda details: asyncio.create_task(details['args'][0].app.setup_authentication_tokens()),
        max_tries=3
    )
    async def send_thi(self, location_info):
        """Posts the current THI of a parcel to Farm Calendar as an observation."""
        lat = location_info["lat"]
        lon = location_info["lon"]
        farm_name = location_info.get("farm_name", "Unknown Farm")
        parcel_identifier = location_info.get("identifier", "Unknown")
        parcel_id = location_info.get("parcel_id", "")

        weather_data = await self.app.weather_app.save_weather_data_thi(lat, lon)
        # Get current unix timestamp
        current_timestamp = int(time.time())
        timezone = weather_data.data['timezone']
        observation = ObservationSchema(
            activityType=self.thi_activity_type,
            title=thi_title(parcel_identifier, weather_data.thi),
            details=(
                f"Temperature Humidity Index on {utils.convert_timestamp_to_string(current_timestamp, timezone)}\n"
                f"Farm: {farm_name}\n"
                f"Parcel Identifier: {parcel_identifier}\n"
                f"Location: lat {lat}, lon {lon}"
            ),
            # tz_offset=0 to ensure UTC timestamp
            phenomenonTime=utils.convert_timestamp_to_string(current_timestamp, tz_offset=0, iso=True),
            hasAgriParcel=HasAgriParcel(**{"@id": parcel_id.replace("FarmParcel", "Parcel")}),
            hasResult=QuantityValueSchema(
                **{
                    "@id": f"urn:farmcalendar:QuantityValue:{uuid4()}",
                    "hasValue": str(round(weather_data.thi, 2))
                }
            ),
            observedProperty="temperature_humidity_index"
        )
        json_payload = observation.model_dump(by_alias=True, exclude_none=True)
        logger.debug(json_payload)
        await self.post('/Observations/', json=json_payload)

    @backoff.on_exception(
        backoff.expo,
        (HTTPException, RefreshJWTTokenError),
        on_backoff=lambda details: asyncio.create_task(details['args'][0].app.setup_authentication_tokens()),
        max_tries=3
    )
    async def _posted_forecasts(self, activity_type: str, parcel_id: str) -> dict:
        """The forecast observations of one type that Farm Calendar already holds for a parcel, from three hours ago
        on: by slot, the record's id and the value it holds."""
        answer = await self.get('/Observations/', params={
            'activity_type': _uuid_of(activity_type),
            'parcel': _uuid_of(parcel_id),
            'fromDate': (datetime.now(timezone.utc) - timedelta(hours=3)).isoformat(),
        })
        posted = {}
        for record in answer.get('@graph', []):
            sensor = (record.get('madeBySensor') or {}).get('name')
            value = (record.get('hasResult') or {}).get('hasValue')
            posted[_slot(record['phenomenonTime'], sensor)] = (_uuid_of(record['@id']), value)
        return posted

    async def _replace_forecasts(self, activity_type: str, parcel_id: str, forecasts: list) -> Tuple[int, int, int]:
        """Brings Farm Calendar's forecast observations of one type for a parcel in line with `forecasts`, a list of
        (time, sensor, value, payload): a slot already there with the same value is left alone, one with another
        value is deleted and posted anew, a slot not there yet is posted. Observations of slots that have passed
        stay as they were. Returns how many were posted, replaced and kept."""
        posted = await self._posted_forecasts(activity_type, parcel_id)
        new = replaced = kept = 0
        for time_value, sensor, value, payload in forecasts:
            existing = posted.get(_slot(time_value, sensor))
            if existing is not None and str(existing[1]) == str(value):
                kept += 1
                continue
            if existing is not None:
                await self.delete(f'/Observations/{existing[0]}/')
                replaced += 1
            else:
                new += 1
            logger.debug(payload)
            await self.post('/Observations/', json=payload)
        return new, replaced, kept

    async def send_flight_forecast(self, location_info, uavmodels):
        """Brings the flight conditions of the parcel's drone models in Farm Calendar up to date with the current
        five-day forecast (see _replace_forecasts)."""
        lat = location_info["lat"]
        lon = location_info["lon"]
        farm_name = location_info.get("farm_name", "Unknown Farm")
        parcel_identifier = location_info.get("identifier", "Unknown")
        parcel_id = location_info.get("parcel_id", "")

        fly_statuses = await self.app.weather_app.ensure_forecast_for_uavs_and_location(
            lat, lon, uavmodels, return_existing=True
        )
        forecasts = []
        for fly_status in fly_statuses:
            phenomenon_time = fly_status.timestamp.isoformat()
            weather_str = f"Weather params: {json.dumps(fly_status.weather_params)}"
            observation = ObservationSchema(
                activityType=self.ff_activity_type,
                title=f"Farm: {farm_name}, Parcel: {parcel_identifier} - {fly_status.uav_model}: {fly_status.status}",
                details=(
                    f"Flight forecast for {fly_status.uav_model} at {phenomenon_time}\n"
                    f"Farm: {farm_name}\n"
                    f"Parcel Identifier: {parcel_identifier}\n"
                    f"Location: lat {lat}, lon {lon}\n\n"
                    f"{weather_str}"
                ),
                phenomenonTime=phenomenon_time,
                madeBySensor=MadeBySensorSchema(name=fly_status.uav_model),
                hasAgriParcel=HasAgriParcel(**{"@id": parcel_id.replace("FarmParcel", "Parcel")}),
                hasResult=QuantityValueSchema(
                    **{
                        "@id": f"urn:farmcalendar:QuantityValue:{uuid4()}",
                        "hasValue": fly_status.status
                    }
                ),
                observedProperty="flight_forecast_observation"
            )
            forecasts.append((fly_status.timestamp, fly_status.uav_model, fly_status.status,
                              observation.model_dump(by_alias=True, exclude_none=True)))
        new, replaced, kept = await self._replace_forecasts(self.ff_activity_type, parcel_id, forecasts)
        logger.info("Flight forecast for %s, %s: %d posted, %d replaced, %d unchanged",
                    farm_name, parcel_identifier, new, replaced, kept)

    @backoff.on_exception(
        backoff.expo,
        (HTTPException, RefreshJWTTokenError),
        on_backoff=lambda details: asyncio.create_task(details['args'][0].app.setup_authentication_tokens()),
        max_tries=3
    )
    async def send_spray_forecast(self, location_info):
        """Brings the spraying conditions of a parcel in Farm Calendar up to date with the current five-day forecast
        (see _replace_forecasts)."""
        lat = location_info["lat"]
        lon = location_info["lon"]
        farm_name = location_info.get("farm_name", "Unknown Farm")
        parcel_identifier = location_info.get("identifier", "Unknown")
        parcel_id = location_info.get("parcel_id", "")
        spray_forecasts = await self.app.weather_app.ensure_spray_forecast_for_location(lat, lon, return_existing=True)

        forecasts = []
        for sf in spray_forecasts:
            phenomenon_time = sf.timestamp.isoformat()

            observation = ObservationSchema(
                activityType=self.sp_activity_type,
                title=f"Farm: {farm_name}, Parcel: {parcel_identifier} - Spray: {sf.spray_conditions}",
                details=(
                    f"Spray specific conditions at {phenomenon_time}\n"
                    f"Farm: {farm_name}\n"
                    f"Parcel Identifier: {parcel_identifier}\n"
                    f"Location: lat {lat}, lon {lon}\n\n"
                    f"{json.dumps(sf.detailed_status, indent=2)}"
                ),
                phenomenonTime=phenomenon_time,
                hasAgriParcel=HasAgriParcel(**{"@id": parcel_id.replace("FarmParcel", "Parcel")}),
                hasResult=QuantityValueSchema(
                    **{
                        "@id": f"urn:farmcalendar:QuantityValue:{uuid4()}",
                        "hasValue": sf.spray_conditions
                    }
                ),
                observedProperty="spray_forecast_observation"
            )
            forecasts.append((sf.timestamp, None, sf.spray_conditions,
                              observation.model_dump(by_alias=True, exclude_none=True)))
        new, replaced, kept = await self._replace_forecasts(self.sp_activity_type, parcel_id, forecasts)
        logger.info("Spraying forecast for %s, %s: %d posted, %d replaced, %d unchanged",
                    farm_name, parcel_identifier, new, replaced, kept)

    # Per-severity activity types for THI alerts (color-coded)
    _THI_ALERT_ACTIVITY_TYPES = {
        "minor": {
            "name": "THI_Alert_Minor",
            "description": "THI heat stress alert — minor level",
            "background_color": "#D4EDDA",
            "border_color": "#28A745",
            "text_color": "#155724",
        },
        "moderate": {
            "name": "THI_Alert_Moderate",
            "description": "THI heat stress alert — moderate level",
            "background_color": "#FFF3CD",
            "border_color": "#FFC107",
            "text_color": "#856404",
        },
        "severe": {
            "name": "THI_Alert_Severe",
            "description": "THI heat stress alert — severe level",
            "background_color": "#FFE0B2",
            "border_color": "#FB8C00",
            "text_color": "#7F3300",
        },
        "critical": {
            "name": "THI_Alert_Critical",
            "description": "THI heat stress alert — critical level",
            "background_color": "#FFCDD2",
            "border_color": "#C62828",
            "text_color": "#7F0000",
        },
    }

    @backoff.on_exception(
        backoff.expo,
        (HTTPException, RefreshJWTTokenError),
        on_backoff=lambda details: asyncio.create_task(details['args'][0].app.setup_authentication_tokens()),
        max_tries=3
    )
    async def fetch_or_create_thi_alert_activity_types(self) -> None:
        """Makes sure the four THI alert activity types exist and keeps their ids by severity."""
        self.thi_alert_activity_type_ids = {}
        for severity, meta in self._THI_ALERT_ACTIVITY_TYPES.items():
            act_jsonld = await self.get(f'/FarmCalendarActivityTypes/?name={meta["name"]}')
            act_id = self._get_activity_type_id(act_jsonld)
            if not act_id:
                json_payload = {
                    "name": meta["name"],
                    "description": meta["description"],
                    "category": "alert",
                    "background_color": meta["background_color"],
                    "border_color": meta["border_color"],
                    "text_color": meta["text_color"],
                }
                act_jsonld = await self.post('/FarmCalendarActivityTypes/', json=json_payload)
                act_id = self._get_activity_type_id(act_jsonld)
            self.thi_alert_activity_type_ids[severity] = act_id
            logger.debug("THI alert activity type '%s' → %s", meta['name'], act_id)

    @backoff.on_exception(
        backoff.expo,
        (HTTPException, RefreshJWTTokenError),
        on_backoff=lambda details: asyncio.create_task(details['args'][0].app.setup_authentication_tokens()),
        max_tries=3
    )
    async def send_thi_alert(self, location_info):
        """Posts a THI alert of the matching severity to Farm Calendar when the parcel's THI reaches the
        lowest alert threshold.
        """
        lat = location_info["lat"]
        lon = location_info["lon"]
        farm_name = location_info.get("farm_name", "Unknown Farm")
        parcel_identifier = location_info.get("identifier", "Unknown")
        parcel_id = location_info.get("parcel_id", "")

        weather_data = await self.app.weather_app.save_weather_data_thi(lat, lon)
        current_timestamp = int(time.time())
        tz_offset = weather_data.data['timezone']
        thi_rounded = round(weather_data.thi, 2)
        observation = ObservationSchema(
            activityType=self.thi_activity_type,
            title=thi_title(parcel_identifier, weather_data.thi),
            details=(
                f"Temperature Humidity Index on {utils.convert_timestamp_to_string(current_timestamp, tz_offset)}\n"
                f"Farm: {farm_name}\n"
                f"Parcel Identifier: {parcel_identifier}\n"
                f"Location: lat {lat}, lon {lon}"
            ),
            phenomenonTime=utils.convert_timestamp_to_string(current_timestamp, tz_offset, iso=True),
            hasAgriParcel=HasAgriParcel(**{"@id": parcel_id.replace("FarmParcel", "Parcel")}),
            hasResult=QuantityValueSchema(
                **{
                    "@id": f"urn:farmcalendar:QuantityValue:{uuid4()}",
                    "hasValue": str(thi_rounded)
                }
            ),
            observedProperty="temperature_humidity_index"
        )
        obs_response = await self.post('/Observations/', json=observation.model_dump(by_alias=True, exclude_none=True))

        severity = utils.classify_thi_severity(weather_data.thi)
        if severity is None:
            logger.debug(
                "THI %s below alert threshold for %s/%s — observation posted, no alert posted",
                weather_data.thi, farm_name, parcel_identifier
            )
            return

        activity_type_id = self.thi_alert_activity_type_ids.get(severity)
        if not activity_type_id:
            logger.warning("No cached activity type id for severity '%s', skipping alert", severity)
            return

        obs_id = self._get_graph_id(obs_response)

        now = datetime.now(timezone.utc)
        valid_to = now + timedelta(hours=int(config.INTERVAL_THI_TO_FARMCALENDAR))

        alert = AlertSchema(
            activityType=activity_type_id,
            title=f"THI Heat Stress Alert [{severity.upper()}] — {parcel_identifier} (THI: {thi_rounded})",
            details=(
                f"Temperature Humidity Index: {thi_rounded}\n"
                f"Severity: {severity}\n"
                f"Farm: {farm_name}\n"
                f"Parcel Identifier: {parcel_identifier}\n"
                f"Location: lat {lat}, lon {lon}"
            ),
            severity=severity,
            validFrom=now.isoformat(),
            validTo=valid_to.isoformat(),
            relatedObservation=RelatedObservation(**{"@id": obs_id, "@type": "Observation"}),
        )
        json_payload = alert.model_dump(by_alias=True, exclude_none=True)
        logger.debug(json_payload)
        await self.post('/Alerts/', json=json_payload)
