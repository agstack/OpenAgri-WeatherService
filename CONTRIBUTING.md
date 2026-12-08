# Contributing to the Weather service

The service gives OpenAgri its weather: forecasts, past weather, the Temperature-Humidity Index, and drone-flight and
spraying conditions, which it also sends to Farm Calendar for every parcel. Farmers plan work on these answers, so
changes are kept small, tested and easy to review, and must not change a result by accident.

## Where

Open issues and pull requests at `openagri-eu/OpenAgri-WeatherService`, against `main`. Work from there is passed on
to the long-term copy at `agstack/OpenAgri-WeatherService` through pull requests.

Please report security problems privately as described in [SECURITY.md](SECURITY.md), never in a public issue.
Everyone taking part is expected to follow the [code of conduct](CODE_OF_CONDUCT.md).

## Setting up

You need Python 3.12 (the version of the images).

```bash
python3 -m venv .venv && . .venv/bin/activate
pip install -r requirements.txt -r requirements-test.txt ruff
```

The README explains the settings and how to run the service with MongoDB.

## Before you open a pull request

GitHub runs these checks on every push and pull request (`.github/workflows/tests.yml`); run them first, from the
repository root:

```bash
ruff check .
python -m pytest
```

- Add or change tests with the behaviour you change, in `tests/`. The tests use an in-memory MongoDB (mongomock) and
  replace the weather providers and the other OpenAgri services with fakes, so they need nothing running. Mongomock
  can't run geographic queries (`$near`); test those paths with a mock of the query.
- A change to the flight or spraying evaluation (`src/utils.py`) must keep its answers the same unless the change is
  meant to alter them; say in the pull request which thresholds change and why.
- Keep settings in the environment (`src/core/config.py` reads them) and document a new one in the README and
  `env.example`.
- Never log the OpenWeatherMap key or a GateKeeper token, not even at debug level.
- Write commit messages as one short line that says what changes and why.

## Licence

The service is licensed under the Apache License 2.0. By contributing you agree that your contribution is
licensed under the same terms.
