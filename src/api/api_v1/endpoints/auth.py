import logging
from typing import Annotated

from fastapi import APIRouter, Depends

from src.api.deps import authenticate_request


logger = logging.getLogger(__name__)

router = APIRouter()


@router.get("/test")
async def get_payload(payload: Annotated[dict, Depends(authenticate_request)]):
   return payload
