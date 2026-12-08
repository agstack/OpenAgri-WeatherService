"""The token check every endpoint depends on."""

from typing import Annotated

from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from fastapi import Depends, HTTPException, status
import jwt
from pydantic import ValidationError


from src.core import config


security_scheme = HTTPBearer(auto_error=False)


async def authenticate_request(credentials: Annotated[HTTPAuthorizationCredentials, Depends(security_scheme)]) -> str: # type: ignore
    """The access token's contents after checking its signature and expiry; 403 without a valid token.

    With DISABLE_AUTH nothing is checked.
    """
    if config.DISABLE_AUTH:
        return {}
    if credentials is None:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Could not validate credentials",
        )
    try:
        token = credentials.credentials
        decoded_jwt_token = jwt.decode(
            token, config.KEY, algorithms=[config.ALGORITHM]
        )
    except (jwt.PyJWTError, ValidationError) as error:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Could not validate credentials",
        ) from error
    return decoded_jwt_token
