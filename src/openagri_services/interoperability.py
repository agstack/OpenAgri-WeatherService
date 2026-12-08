"""The OCSM JSON-LD schemas of the observations and alerts sent to Farm Calendar."""

import logging
from typing import Optional, Union
from pydantic import BaseModel, Field


logger = logging.getLogger(__name__)


# Observation Related
class MadeBySensorSchema(BaseModel):
    """The sensor (here the service) that made an observation."""
    name: str

class QuantityValueSchema(BaseModel):
    """A value with its unit (for the flight forecast, a status such as OK)."""
    id: str = Field(..., alias="@id")
    type: str = Field(default="QuantityValue", alias="@type")
    unit: Optional[str] = None
    hasValue: str  # For flight forecast, e.g., "OK"

class HasAgriParcel(BaseModel):
    """The parcel an observation or alert is about."""
    id: str = Field(..., alias="@id")
    type: str = Field(default="Parcel", alias="@type")

class RelatedObservation(BaseModel):
    """The observation an alert comes from."""
    id: str = Field(..., alias="@id")
    type: str = Field(default="Observation", alias="@type")

class ObservationSchema(BaseModel):
    """An observation as Farm Calendar takes it."""
    id: Optional[str] = Field(default=None, alias="@id")
    type: str = Field(default="Observation", alias="@type")
    activityType: Union[str, dict]
    title: str
    details: str
    phenomenonTime: str
    madeBySensor: Optional[MadeBySensorSchema] = Field(default=None)
    hasAgriParcel: HasAgriParcel
    hasResult: QuantityValueSchema
    observedProperty: str


class AlertSchema(BaseModel):
    """An alert (such as a THI alert) as Farm Calendar takes it."""
    id: Optional[str] = Field(default=None, alias="@id")
    type: str = Field(default="Alert", alias="@type")
    activityType: Union[str, dict]
    title: str
    details: str
    severity: str
    validFrom: str
    validTo: str
    relatedObservation: RelatedObservation
    hasAgriParcel: Optional[HasAgriParcel] = Field(default=None)
