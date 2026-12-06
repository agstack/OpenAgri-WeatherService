import logging

from fastapi import APIRouter, Depends, Request, HTTPException, status

from src.api.deps import authenticate_request
from src.core import config


logger = logging.getLogger(__name__)

router = APIRouter()


@router.get("/test")
async def get_payload(payload: dict =  Depends(authenticate_request)):
   return payload
