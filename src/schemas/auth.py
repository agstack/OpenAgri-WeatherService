"""Schemas of tokens."""

from pydantic import BaseModel


class AuthToken(BaseModel):
    """A token given to a user."""
    jwt_token: str
