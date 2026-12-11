"""The OpenWeatherMap client, and the forecasts built on it: the 5-day forecast, current weather and THI,
drone flight conditions and spraying conditions, kept in MongoDB for a while.
"""

from datetime import datetime, timedelta, timezone
import logging
from typing import List, Optional, Union

import httpx
from fastapi import HTTPException
from beanie.operators import And

from src.core import config
from src import utils
from src.external_services import openweathermap_key
from src.core.dao import Dao
from src.models.point import Point
from src.models.prediction import Prediction
from src.models.spray import SprayForecast
from src.models.uav import FlightStatus, FlyStatus, UAVModel
from src.models.weather_data import WeatherData
from src.ocsm.base import JSONLDGraph
from src.external_services.interoperability import InteroperabilitySchema
from src.core.exceptions import InvalidWeatherDataError, UAVModelNotFoundError

logger = logging.getLogger(__name__)

NO_KEY_MESSAGE = ("The weather service has no OpenWeatherMap API key: forecasts, spray and flight conditions need one. "
                  "A platform admin can add one in the dashboard (Settings, Installation), or set "
                  "WEATHER_SRV_OPENWEATHERMAP_API_KEY (free keys at https://openweathermap.org/api).")


_warned_no_key = False


async def _api_key() -> str:
    """The key: the one saved in the dashboard (via the GateKeeper) or the setting. Without one, say so once in
    the log and answer every request with the same clear message."""
    global _warned_no_key
    key = await openweathermap_key.openweathermap_key()
    if key:
        return key
    if not _warned_no_key:
        logger.warning(NO_KEY_MESSAGE)
        _warned_no_key = True
    raise SourceError(NO_KEY_MESSAGE)


def _request_failed(error: httpx.HTTPError, what: str) -> str:
    """A message without the request address, which would include the API key."""
    response = getattr(error, "response", None)
    if response is not None and response.status_code == 401:
        openweathermap_key.key_refused()
        return ("OpenWeatherMap refused the API key (401): check the key under Settings, Installation in the "
                "dashboard, or WEATHER_SRV_OPENWEATHERMAP_API_KEY.")
    status = f" (status {response.status_code})" if response is not None else ""
    return f"OpenWeatherMap could not provide the {what}{status}; try again later."


class SourceError(Exception):
   """OpenWeatherMap can't provide the data (no or refused API key, provider down), with a message for the caller."""
   ...

class OpenWeatherMap():

    """Forecasts and current weather from OpenWeatherMap, and the conditions computed from them."""
    properties = {
        'service': 'openWeatherMaps',
        'operation': 'weatherForecast',
        'dataClassification': 'prediction',
        'dataType': 'weather',
        'endpointURI': 'http://api.openweathermap.org/data/2.5',
        'documentationURI': 'https://openweathermap.org/forecast5',
        'dataExpiration': 3000,
        'dataProximityRadius': 100,
        'extracted_schema': {
            'period': {
                'timestamp': ['dt'],
            },
            'measurements': {
                'ambient_temperature': ['main', 'temp'],
                'ambient_humidity': ['main', 'humidity'],
                'wind_speed': ['wind', 'speed'],
                'wind_direction': ['wind', 'deg'],
                'precipitation': ['pop'],
                'rainfall_3h': ['rain', '3h'],
            }
        },
    }

    def __init__(self):
       self.dao = None

    def setup_dao(self, dao: Dao):
       """Gives the service its data access object."""
       self.dao = dao

    async def get_predictions(self, lat: float, lon: float) -> List[Prediction]:
        """The forecast predictions for a location: those of the last 3 hours from the database, else a new
        5-day forecast from OpenWeatherMap.
        """
        try:
            predictions = await self.dao.find_predictions_for_point(lat, lon)
            if predictions:
                return predictions

            key = await _api_key()
            point = await self.dao.find_or_create_point(lat, lon)
            url = (f'{self.properties["endpointURI"]}/forecast?units=metric&lat={lat}&lon={lon}'
                   f'&appid={key}')
            openweathermap_json = await utils.http_get(url)
            predictions = await self.parseForecast5dayResponse(point, openweathermap_json)
        except httpx.HTTPError as httpe:
            # Not the exception itself: an httpx error names the request address, which holds the API key.
            logger.warning("OpenWeatherMap request failed: %s", _request_failed(httpe, "forecast"))
            raise SourceError(_request_failed(httpe, "forecast")) from httpe
        else:
            return predictions

    async def get_weather_forecast5days(self, lat: float, lon: float) -> List[Prediction]:
        """The 5-day forecast predictions for a location; SourceError when OpenWeatherMap can't provide them."""
        predictions = await self.get_predictions(lat, lon)
        return predictions

    async def get_weather_forecast5days_ld(self, lat: float, lon: float) -> dict:
        """The 5-day forecast for a location as OCSM linked data."""
        predictions = await self.get_predictions(lat, lon)
        point = await self.dao.find_point(lat, lon)
        jsonld_data = InteroperabilitySchema.predictions_to_jsonld(predictions, point)
        return jsonld_data

    async def get_thi(self, lat: float, lon: float, ocsm=False) -> Union[WeatherData, JSONLDGraph]:
        """The current THI for a location (with its weather data), or as OCSM linked data with ocsm=True."""
        weather_data = await self.save_weather_data_thi(lat, lon)
        if not ocsm:
            return weather_data
        # OCSM schema object
        jsonld_data = InteroperabilitySchema.weather_data_to_jsonld(weather_data)
        return jsonld_data

    async def get_weather(self, lat: float, lon: float) -> WeatherData:
        """The current weather for a location: saved within the cache time, else fetched and saved.

        SourceError when OpenWeatherMap can't provide it.
        """
        weather_data = await self.save_weather_data_thi(lat, lon)
        return weather_data

    async def get_flight_forecast_for_all_uavs(
            self, lat: float, lon: float,
            uavmodels: Optional[List[str]] = None,
            status_filter: Optional[List[str]] = None,
            ocsm=False
    ) -> Union[FlyStatus, JSONLDGraph]:

        """Flight conditions every 3 hours for 5 days for the drone models (all when none are given),
        optionally only some statuses; as OCSM linked data with ocsm=True.
        """
        try:
            flystatuses = await self.ensure_forecast_for_uavs_and_location(lat, lon, uav_model_names=uavmodels)

            if status_filter:
                if not all(f in [v for v in FlightStatus] for f in status_filter):
                    raise ValueError(f"Status name must be one of {[v.value for v in FlightStatus]}")
                flystatuses = [fs for fs in flystatuses if fs.status in status_filter]
        except httpx.HTTPError as httpe:
            # Not the exception itself: an httpx error names the request address, which holds the API key.
            logger.warning("OpenWeatherMap request failed: %s", _request_failed(httpe, "flight conditions"))
            raise HTTPException(status_code=502, detail=_request_failed(httpe, "flight conditions")) from httpe
        except InvalidWeatherDataError as iwd:
            raise HTTPException(status_code=500, detail="Invalid weather data received from OpenWeatherMaps") from iwd
        except UAVModelNotFoundError as uavnf:
            raise HTTPException(status_code=404, detail=str(uavnf)) from uavnf
        except HTTPException:
            raise   # an intended answer (503 without a key, 502 provider failure) passes through unchanged
        except Exception as e:
            raise HTTPException(status_code=500, detail=str(e)) from e

        if not ocsm:
            return flystatuses
        else:
            jsonld = InteroperabilitySchema.serialize_flystatus(flystatuses)
            return jsonld


    async def get_flight_forecast_for_uav(
            self,
            lat: float, lon: float,
            uavmodel: str,
            ocsm=False
    ) -> Union[FlyStatus, JSONLDGraph]:

        """Flight conditions every 3 hours for 5 days for one drone model; 404 when it isn't known."""
        try:
            flystatuses = await self.ensure_forecast_for_uavs_and_location(lat, lon, [uavmodel])
        except httpx.HTTPError as httpe:
            # Not the exception itself: an httpx error names the request address, which holds the API key.
            logger.warning("OpenWeatherMap request failed: %s", _request_failed(httpe, "flight conditions"))
            raise HTTPException(status_code=502, detail=_request_failed(httpe, "flight conditions")) from httpe
        except InvalidWeatherDataError as iwd:
            raise HTTPException(status_code=500, detail="Invalid weather data received from OpenWeatherMaps") from iwd
        except UAVModelNotFoundError as uavnf:
            raise HTTPException(status_code=404, detail=str(uavnf)) from uavnf
        except HTTPException:
            raise   # an intended answer (503 without a key, 502 provider failure) passes through unchanged
        except Exception as e:
            raise HTTPException(status_code=500, detail=str(e)) from e

        if not ocsm:
            return flystatuses
        else:
            jsonld = InteroperabilitySchema.serialize_flystatus(flystatuses)
            return jsonld

    async def get_spray_forecast(self, lat: float, lon: float, ocsm=False) -> Union[List[SprayForecast], JSONLDGraph]:
        """Spraying conditions every 3 hours for 5 days for a location; as OCSM linked data with ocsm=True."""
        try:
            forecasts = await self.ensure_spray_forecast_for_location(lat, lon)
        except httpx.HTTPError as httpe:
            # Not the exception itself: an httpx error names the request address, which holds the API key.
            logger.warning("OpenWeatherMap request failed: %s", _request_failed(httpe, "spray conditions"))
            raise HTTPException(status_code=502, detail=_request_failed(httpe, "spray conditions")) from httpe
        except InvalidWeatherDataError as iwd:
            raise HTTPException(status_code=500, detail="Invalid weather data received from OpenWeatherMaps") from iwd
        except UAVModelNotFoundError as uavnf:
            raise HTTPException(status_code=404, detail=str(uavnf)) from uavnf
        except HTTPException:
            raise   # an intended answer (503 without a key, 502 provider failure) passes through unchanged
        except Exception as e:
            raise HTTPException(status_code=500, detail=str(e)) from e

        if not ocsm:
            return forecasts
        else:
            jsonld = InteroperabilitySchema.serialize_spray_forecasts(forecasts)
            return jsonld


    async def save_weather_data_thi(self, lat: float, lon: float) -> WeatherData:
        """The current weather with its THI for a location: saved within the cache time, else fetched from
        OpenWeatherMap and saved.
        """
        try:
            weather_data = await self.dao.find_weather_data_for_point(lat, lon)
            if weather_data:
                return weather_data

            key = await _api_key()
            point = await self.dao.find_or_create_point(lat, lon)
            url = (f'{self.properties["endpointURI"]}/weather?units=metric&lat={lat}&lon={lon}'
                   f'&appid={key}')
            openweathermap_json = await utils.http_get(url)
            temp = openweathermap_json["main"]["temp"]
            rh = openweathermap_json["main"]["humidity"]
            thi = utils.calculate_thi(temp, rh)
        except httpx.HTTPError as httpe:
            # Not the exception itself: an httpx error names the request address, which holds the API key.
            logger.warning("OpenWeatherMap request failed: %s", _request_failed(httpe, "current weather"))
            raise SourceError(_request_failed(httpe, "current weather")) from httpe

        return await self.dao.save_weather_data_for_point(point, data=openweathermap_json, thi=thi)

    async def ensure_forecast_for_uavs_and_location(
            self,
            lat: float,
            lon: float,
            uav_model_names: Optional[List[str]] = None,
            return_existing=True
    ) -> List[FlyStatus]:

        """The flight conditions of the drone models for a location, computing and saving those not saved yet
        from a new 5-day forecast.
        """
        point = await self.dao.find_or_create_point(lat, lon)

        if uav_model_names:
            # Match the requested names to known drones, ignoring case and extra spaces.
            # Unknown names are skipped, so one unknown machine doesn't stop the others' forecasts.
            uavs, missing_uavs = utils.match_uav_models(uav_model_names, await UAVModel.find_all().to_list())
            if missing_uavs:
                logger.warning("Skipping UAV models with no known flight limits: %s", ", ".join(missing_uavs))
            if not uavs:
                raise UAVModelNotFoundError(f"UAV models not found: {', '.join(missing_uavs)}")
            uav_model_names = [uav.model for uav in uavs]
            uav_lookup = {uav.model: uav for uav in uavs}
        else:
            uavs = await UAVModel.find_all().to_list()
            if not uavs:
                raise UAVModelNotFoundError("No UAV models found")
            uav_model_names = [uav.model for uav in uavs]
            uav_lookup = {uav.model: uav for uav in uavs}


        now = datetime.now(timezone.utc)
        # Default cache time of UAV forecast
        hours_ago = datetime.utcnow() - timedelta(hours=config.CURRENT_WEATHER_DATA_CACHE_TIME)
        results = []

        # Check if any model needs forecast data
        models_to_fetch = []
        for model in uav_model_names:
            existing = await FlyStatus.find(And(
                (FlyStatus.uav_model == model),
                (FlyStatus.location == point.location),
                (FlyStatus.timestamp > now),
                (FlyStatus.created_at >= hours_ago),
            )).to_list()
            if not existing:
                models_to_fetch.append(model)
            else:
                results.extend(existing)

        # If no models need data, return what we found
        if not models_to_fetch:
            return results if return_existing else []

        # Fetch forecast from OpenWeatherMap only once
        try:
            key = await _api_key()
        except SourceError as e:
            raise HTTPException(status_code=503, detail=str(e)) from e
        url = (f'{self.properties["endpointURI"]}/forecast?units=metric&lat={lat}&lon={lon}'
               f'&appid={key}')
        openweathermap_json = await utils.http_get(url)
        forecast5 = openweathermap_json

        if "list" not in forecast5:
            raise InvalidWeatherDataError()

        for forecast in forecast5["list"]:
            forecast_time = datetime.strptime(forecast["dt_txt"], "%Y-%m-%d %H:%M:%S").replace(tzinfo=timezone.utc)

            weather_data = {
                "temp": forecast["main"]["temp"],
                "wind": forecast["wind"]["speed"],
                "precipitation": forecast.get("pop", 0),
                "rain": forecast.get("rain", {}).get("3h", 0.0) / 3
            }

            # Evaluate for each UAV model
            for model in models_to_fetch:
                uav = uav_lookup[model]
                status = await utils.evaluate_flight_conditions(uav, weather_data)

                flight_data = FlyStatus(
                    timestamp=forecast_time,
                    uav_model=model,
                    status=status.value,
                    weather_params=weather_data,
                    weather_source="OpenWeatherMap",
                    location=point.location.model_dump()
                )
                await flight_data.insert()
                results.append(flight_data)

        return results

    async def ensure_spray_forecast_for_location(self, lat, lon, return_existing=True) -> Optional[List[SprayForecast]]:

        """The spraying conditions for a location, computing and saving those not saved yet from a new 5-day
        forecast; with return_existing=False only the newly saved ones.
        """
        point = await self.dao.find_or_create_point(lat, lon)
        now = datetime.now()
        # Default cache time of spray forecast
        hours_ago = datetime.utcnow() - timedelta(hours=config.CURRENT_WEATHER_DATA_CACHE_TIME)

        results = await SprayForecast.find(And(
            SprayForecast.timestamp > now,
            SprayForecast.location == point.location,
            SprayForecast.created_at >= hours_ago,
        )).to_list()

        if results:
            return results if return_existing else []

        # No results found, generate and return
        results = await self._generate_spray_forecasts(lat, lon)
        return results

    async def _generate_spray_forecasts(self, lat: float, lon: float, save_to_db=True) -> List[SprayForecast]:
        try:
            key = await _api_key()
        except SourceError as e:
            raise HTTPException(status_code=503, detail=str(e)) from e
        url = (f'{self.properties["endpointURI"]}/forecast?units=metric&lat={lat}&lon={lon}'
               f'&appid={key}')
        openweathermap_json = await utils.http_get(url)

        if "list" not in openweathermap_json:
            raise InvalidWeatherDataError()

        point = await self.dao.find_or_create_point(lat, lon)
        results = []

        for entry in openweathermap_json["list"]:
            timestamp = datetime.strptime(entry["dt_txt"], "%Y-%m-%d %H:%M:%S").replace(tzinfo=timezone.utc)

            temp = entry["main"]["temp"]
            humidity = entry["main"]["humidity"]
            wind = entry["wind"]["speed"] * 3.6  # Convert m/s to km/h
            precipitation = entry.get("rain", {}).get("3h", 0.0)

            temp_wet_bulb = utils.calculate_wet_bulb(temp, humidity)
            delta_t = temp - temp_wet_bulb

            spray_condition, status_details = utils.evaluate_spray_conditions(
                temp, wind, precipitation, humidity, delta_t
            )

            spray_data = SprayForecast(
                timestamp=timestamp,
                source="OpenWeatherMap",
                location=point.location.model_dump(),
                spray_conditions=spray_condition,
                detailed_status=status_details
            )

            if save_to_db:
                await spray_data.insert()

            results.append(spray_data)

        return results




    async def parseForecast5dayResponse(self, point: Point, data: dict) -> List[Prediction]:
        """Saves a Prediction for each measurement of each 3-hour step of OpenWeatherMap's 5-day forecast and
        returns them. A forecast that can't be read is logged and the error passed on.
        """
        # Extract data to a list of Predictions
        extracted_data = []
        predictions = []
        try:
            for e in data['list']:
                extracted_element = utils.deepcopy_dict(self.properties['extracted_schema'])
                for key, path in self.properties['extracted_schema']['period'].items():
                    extracted_element['period'][key] = utils.extract_value_from_dict_path(e, path)
                for key, path in self.properties['extracted_schema']['measurements'].items():
                    extracted_element['measurements'][key] = utils.extract_value_from_dict_path(e, path)
                    if extracted_element['measurements'][key] is None:
                        continue
                    prediction = await Prediction(
                        value=extracted_element['measurements'][key],
                        measurement_type=key,
                        timestamp=extracted_element['period']['timestamp'],
                        data_type='weather',
                        source='openweathermaps',
                        spatial_entity=point
                        ).create()
                    predictions.append(prediction)
                    extracted_data.append(extracted_element)
        except Exception:
            # It used to return None here, which the callers then took for the predictions.
            logger.exception("OpenWeatherMap's 5-day forecast for point %s couldn't be read", point.id)
            raise
        else:
            return predictions
