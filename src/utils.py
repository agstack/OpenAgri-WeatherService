"""Helpers: JSON paths, ids, timestamps, THI, the drone list, and the flight and spraying evaluations."""

import base64
import math
import csv
from datetime import datetime, timedelta, timezone
import functools
import glob
from importlib import import_module
import inspect
import logging
import os
import struct
import copy
import uuid
from typing import Optional


from fastapi import APIRouter
import httpx
from beanie.operators import In

from src.models.spray import SprayStatus
from src.models.uav import FlightStatus, UAVModel


logger = logging.getLogger(__name__)


def deepcopy_dict(d: dict) -> dict:
    """A deep copy of the dict."""
    return copy.deepcopy(d)


def extract_value_from_dict_path(d: dict, path: list):
    """The value at the path of keys in nested dicts, or None where a key is missing."""
    return functools.reduce(
                lambda elem, current_path: elem[current_path] if elem and current_path in elem else None,
                path,
                d
            )


def convert_timestamp_to_string(dt_timestamp, tz_offset, iso=False):
    """A UNIX timestamp in the given UTC offset as HH:MM:SS, or as ISO 8601 with iso=True."""
    tz = timezone(timedelta(seconds=tz_offset))
    dt_object =  datetime.fromtimestamp(dt_timestamp, tz=tz)

    if iso:
        return dt_object.isoformat()
    return dt_object.strftime("%H:%M:%S")


def list_routes_from_routers(routers: list[APIRouter]):
    """The routes of the routers."""
    routes = []
    for router in routers:
        for route in router.routes:
            if hasattr(route, "methods"):
                routes.append({"path": route.path, "methods": list(route.methods)})
    return routes


def generate_uuid(prefix, identifier=None):
    """An id `prefix:uuid`, with a new uuid unless one is given."""
    return f"urn:openagri:{prefix}:{identifier if identifier else uuid.uuid4()}"

URN_BASE_NAMESPACE = 'urn:openagri'

def generate_urn_prefix(*class_names):
    """The URN prefix of OCSM ids for the class names."""
    urn_prefix = ':'.join([URN_BASE_NAMESPACE] + list(*class_names))
    return urn_prefix

def generate_urn(*class_names, obj_id):
    """An OCSM id: the URN prefix of the class names, then the object's id."""
    urn_prefix = generate_urn_prefix(class_names)
    return f'{urn_prefix}:{obj_id}'


async def http_get(url: str) -> dict:
    """The JSON answer to a GET request; httpx.HTTPError for an error answer or a failed request."""
    async with httpx.AsyncClient() as client:
        r = await client.get(url)
        r.raise_for_status()
        return r.json()


def calculate_thi(temperature: float, relative_humidity: float) -> float:
    """The Temperature-Humidity Index from the temperature (°C) and relative humidity (%).

    See https://www.pericoli.com/en/temperature-humidity-index-what-you-need-to-know-about-it/
    """
    relative_humidity = relative_humidity / 100 # Convert to % percentage
    thi = (0.8 * temperature) + (relative_humidity * (temperature - 14.4)) + 46.4
    return round(thi, 2)


def classify_thi_severity(thi: float) -> Optional[str]:
    """The THI alert severity by the configured thresholds, or None below the lowest (no alert)."""
    from src.core import config
    if thi >= config.THI_THRESHOLD_CRITICAL:
        return "critical"
    if thi >= config.THI_THRESHOLD_SEVERE:
        return "severe"
    if thi >= config.THI_THRESHOLD_MODERATE:
        return "moderate"
    if thi >= config.THI_THRESHOLD_MINOR:
        return "minor"
    return None


def number_to_base32_string(num: float) -> str:
    '''
    Explanation:

    Struct Packing: struct.pack('>q', num) converts the integer number to a byte array in big-endian format using
    the >q format (signed long long, 8 bytes).
    Base32 Encoding: base64.b32encode encodes the byte array to a base-32 encoded bytes object.
    Decoding: .decode('utf-8') converts the bytes object to a string.
    Stripping Equals: .rstrip('=') removes any trailing equal signs used for padding in base-32 encoding.
    '''
    # Convert the number to a byte array
    byte_array = struct.pack('>q', num)  # Use '>q' for long long (8 bytes)
    
    # Encode the byte array using base32
    base32_encoded = base64.b32encode(byte_array).decode('utf-8').rstrip('=')
    
    return base32_encoded


def load_class(classpath):
    """The class at a dotted path, such as package.module.ClassName."""
    modulename, classname = classpath.rsplit('.', 1)
    module = import_module(modulename)
    return getattr(module, classname)


def load_classes(pathname, base_classes):
    """The subclasses of base_classes in the modules matching the glob pattern."""
    classes = []
    for path in glob.glob(pathname, recursive=True):
        # Handle both Windows and Unix path separators
        module_path = os.path.splitext(path)[0].strip('./').replace('/', '.').replace('\\', '.')
        module = import_module(module_path)
        for _, obj in inspect.getmembers(module):
            if inspect.isclass(obj) and obj not in base_classes and issubclass(obj, base_classes):
                classes.append(obj)

    return classes


async def load_uavs_from_csv(csv_path: str):
    """Loads the drone models of a CSV file (UTF-8, without BOM) into MongoDB: new models are added, changed
    limits updated.
    """
    logger.debug("Loading UAV models from: %s", csv_path)
    # Read all CSV entries into memory
    # NOTE: It is important CSV file is encoded in UTF-8 without BOM
    # BOM is a series bytes in the beginning to the document which describe the encoding
    # and endian-ness. BOM is added to CSV files created from MS Excel
    # Use another tool or GSheets to create the CSV file
    with open(csv_path, newline='', encoding='utf-8') as csvfile:
        reader = csv.DictReader(csvfile)
        csv_entries = [row for row in reader]

    # Get all model names from CSV
    all_model_names = [row["Model"] for row in csv_entries]

    # Fetch existing models from the DB
    existing_models = await UAVModel.find(In(UAVModel.model, all_model_names)).to_list()

    # Map existing models by model_id for quick lookup
    existing_map = {uavmodel.model: uavmodel for uavmodel in existing_models}

    inserts = []
    updates = []

    for row in csv_entries:
        # Convert data types where needed
        uav_data = {
            "model": row["Model"],
            "manufacturer": row["Manufacturer"],
            "min_operating_temp": float(row["Min. operating temp"]),
            "max_operating_temp": float(row["Max. operating temp"]),
            "max_wind_speed": float(row["Max. wind speed resistance"]),
            "precipitation_tolerance": float(row["Precipitation tolerance"]),
        }

        if uav_data["model"] in existing_map:
            model = existing_map[uav_data["model"]]
            # Perform update
            if (
                model.min_operating_temp != uav_data["min_operating_temp"] or
                model.max_operating_temp != uav_data["max_operating_temp"] or
                model.max_wind_speed != uav_data["max_wind_speed"] or
                model.precipitation_tolerance != uav_data["precipitation_tolerance"]
            ):

                model.min_operating_temp = uav_data["min_operating_temp"]
                model.max_operating_temp = uav_data["max_operating_temp"]
                model.max_wind_speed = uav_data["max_wind_speed"]
                model.precipitation_tolerance = uav_data["precipitation_tolerance"]
                # Prepare model for update
                updates.append(model)
        else:
            new_model = UAVModel(**uav_data)
            inserts.append(new_model)

    if not(inserts or updates):
        logger.info("No updates performed to the UAV database")

    # Perform bulk operations
    if inserts:
        await UAVModel.insert_many(inserts)
        logger.info("Inserted %d uav records into MongoDB.", len(inserts))

    for model in updates:
        await model.save()
    if updates:
        logger.info("Updated %d existing models", len(updates))



def calculate_wet_bulb(t_dry, rh_percent):
    """Calculate wet bulb temperature using Stull's empirical formula.

    https://journals.ametsoc.org/view/journals/apme/50/11/jamc-d-11-0143.1.xml

    Parameters:
    t_dry (float): Dry bulb temperature in Celsius
    rh_percent (float): Relative humidity as a percentage (0-100)

    Returns:
    float: Wet bulb temperature in Celsius

    Note: This is an approximation valid for RH between 5% and 99% and temperatures between -20°C and 50°C
    """
    t_wet = t_dry * math.atan(0.151977 * math.sqrt(rh_percent + 8.313659)) + \
            math.atan(t_dry + rh_percent) - \
            math.atan(rh_percent - 1.676331) + \
            0.00391838 * math.pow(rh_percent, 1.5) * math.atan(0.023101 * rh_percent) - \
            4.686035

    return t_wet



async def evaluate_flight_conditions(uav: UAVModel, weather: dict) -> FlightStatus:
    """Whether the drone can fly in the weather: NOT OK outside its temperature, wind or rain limits,
    MARGINAL in some rain, at 80% of its wind limit or with a high chance of rain it can't take, else OK.
    """
    temp = weather["temp"]
    wind = weather["wind"]
    precipitation_prob = weather["precipitation"]
    rain = weather["rain"]

    if temp < uav.min_operating_temp or temp > uav.max_operating_temp:
        return FlightStatus.NOT_OK
    if wind > uav.max_wind_speed or rain > uav.precipitation_tolerance:
        return FlightStatus.NOT_OK
    if wind >= uav.max_wind_speed * 0.8 or rain > 0:
        return FlightStatus.MARGINAL

    # Additional check for high probability of rain and UAVs with 0 mm/h tolerance
    if precipitation_prob > 0.7 and uav.precipitation_tolerance == 0:
        return FlightStatus.MARGINAL
    if precipitation_prob > 0.7 and uav.precipitation_tolerance * 0.8 <= rain:
        return FlightStatus.MARGINAL

    return FlightStatus.OK

#   Evaluate spray conditions based on weather data
#   Determines the spray condition based on weather parameters.
#   Returns a tuple: (spray_condition, detailed_status_dict)
#
#   Parameters:
#   - temp: Temperature in Celsius
#   - wind: Wind speed in km/h
#   - precipitation: Precipitation in mm
#   - humidity: Relative humidity in percentage
#   - delta_t: Temperature difference in Celsius
#
#   Returns:
#   - tuple: (SprayStatus enum value, dictionary of individual parameter statuses)
#
def _temperature_status(temp) -> SprayStatus:
    # Below 4 °C there is a risk of frost and sprays barely work on cold plants;
    # 4-8 °C is marginal; 8-18 °C is the best range; above 25 °C droplets evaporate quickly.
    if temp < 4:
        return SprayStatus.UNSUITABLE
    if temp < 8:
        return SprayStatus.MARGINAL
    if temp < 18:
        return SprayStatus.OPTIMAL
    if temp <= 25:
        return SprayStatus.MARGINAL
    return SprayStatus.UNSUITABLE


def _wind_status(wind) -> SprayStatus:
    if wind < 15:
        return SprayStatus.OPTIMAL
    if 15 <= wind <= 25:
        return SprayStatus.MARGINAL
    return SprayStatus.UNSUITABLE


def _precipitation_status(precipitation) -> SprayStatus:
    if precipitation == 0:
        return SprayStatus.OPTIMAL
    if 0 < precipitation <= 0.1:
        return SprayStatus.MARGINAL
    return SprayStatus.UNSUITABLE


def _humidity_status(humidity) -> SprayStatus:
    if 60 <= humidity <= 85:
        return SprayStatus.OPTIMAL
    if 45 <= humidity < 60 or 85 < humidity <= 95:
        return SprayStatus.MARGINAL
    return SprayStatus.UNSUITABLE


def _delta_t_status(delta_t) -> SprayStatus:
    if 2 <= delta_t <= 8:
        return SprayStatus.OPTIMAL
    if 0 <= delta_t < 2 or 8 < delta_t <= 10:
        return SprayStatus.MARGINAL
    return SprayStatus.UNSUITABLE


def evaluate_spray_conditions(temp, wind, precipitation, humidity, delta_t):
    """The spraying condition and the status of each measurement.

    temp in °C, wind in km/h, precipitation in mm, humidity in %, delta_t (dry minus wet-bulb
    temperature) in °C. Returns (overall status, {measurement: status}); the overall status is the worst
    of them.
    """
    # One status per measurement, in this order (the answer lists them so), then the worst of them overall.
    status = {
        "temperature_status": _temperature_status(temp),
        "wind_status": _wind_status(wind),
        "precipitation_status": _precipitation_status(precipitation),
        "humidity_status": _humidity_status(humidity),
        "delta_t_status": _delta_t_status(delta_t),
    }

    # Determine overall spray condition
    if SprayStatus.UNSUITABLE in status.values():
        spray_condition = SprayStatus.UNSUITABLE
    elif SprayStatus.MARGINAL in status.values():
        spray_condition = SprayStatus.MARGINAL
    else:
        spray_condition = SprayStatus.OPTIMAL

    return spray_condition, status


def normalise_model_name(name: str) -> str:
    """A drone model name compared without case or extra spaces: "mavic  pro" is "Mavic Pro"."""
    return " ".join((name or "").split()).casefold()


def match_uav_models(requested: list, known: list) -> tuple:
    """The known UAVModels for the requested model names, ignoring case and extra spaces.

    Returns (found models, requested names that match no known model). Each known model
    appears once in the result, even if it was requested under two spellings.
    """
    lookup = {normalise_model_name(uav.model): uav for uav in known}
    found, missing, seen = [], [], set()
    for name in requested:
        uav = lookup.get(normalise_model_name(name))
        if uav is None:
            missing.append(name)
        elif uav.model not in seen:
            seen.add(uav.model)
            found.append(uav)
    return found, missing


def drone_models_by_parcel(machines: list, known_models: list) -> dict:
    """Drone model names per parcel, from Farm Calendar's machines.

    Keyed by the parcel's ID (the part of its URN after the last colon). Machines typed as
    drones ("uav") count. Machines whose type is still "unspecified" count only when their
    model is a known drone, so older drones keep their forecasts until someone sets a type.
    A Farm Calendar without machine types counts every machine, as before. Machines with no
    parcel can't be placed and are left out.
    """
    known = {normalise_model_name(model) for model in known_models}
    by_parcel = {}
    for machine in machines:
        model = (machine.get("model") or "").strip()
        if not model:
            continue
        machine_type = machine.get("machine_type")
        if machine_type is not None and machine_type != "uav":
            if machine_type != "unspecified" or normalise_model_name(model) not in known:
                continue
        parcel_id = ((machine.get("hasAgriParcel") or {}).get("@id") or "").split(":")[-1]
        if not parcel_id:
            continue
        models = by_parcel.setdefault(parcel_id, [])
        if model not in models:
            models.append(model)
    return by_parcel
