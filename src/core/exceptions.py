"""The service's own errors."""

class UAVModelNotFoundError(Exception):
    """A drone model the service doesn't know."""
    def __init__(self, uav_model: str):
        self.message = f"UAV model '{uav_model}' not found"
        super().__init__(self.message)


class InvalidWeatherDataError(Exception):
    """Weather data from OpenWeatherMap that can't be used."""
    def __init__(self):
        self.message = "Invalid weather data received from OpenWeatherMap"
        super().__init__(self.message)


class RefreshJWTTokenError(Exception):
    """Another service refused the service's token (it may have expired)."""
    def __init__(self, service_name):
        self.message = f"Authentication failed for {service_name} service. JWT token may be expired."
        super().__init__(self.message)
