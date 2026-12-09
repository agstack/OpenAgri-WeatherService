"""A check of the access token."""

import logging
from typing import Annotated

from fastapi import APIRouter, Depends

from src.api.deps import authenticate_request


logger = logging.getLogger(__name__)

router = APIRouter()


@router.get("/test")
async def get_payload(payload: Annotated[dict, Depends(authenticate_request)]):
   """The access token's contents, to check that a token is accepted."""
   return payload
