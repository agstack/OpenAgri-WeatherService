# Security policy

The Weather service holds an OpenWeatherMap API key, signs in to GateKeeper and sends forecasts to Farm Calendar, so
we take reports about it seriously.

## Reporting a vulnerability

Please do not open a public issue. Report it privately through GitHub instead: open the **Security** tab of
this repository and choose **Report a vulnerability**. Describe what you found, how to reproduce it and which
version or commit you tested.

We will confirm that we received the report, keep you informed while we look into it, and say when a fix is
available. Please give us a reasonable time to fix the problem before you make it public.

## Supported versions

Fixes are made on the `main` branch, and the container images `ghcr.io/openagri-eu/openagri-weatherservice:latest`
(with `-amd64` and `-arm64` variants) are rebuilt from it. Older images and tags do not receive fixes.
