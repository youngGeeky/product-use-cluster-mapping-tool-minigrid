import sys
from loguru import logger
from app.core.config import settings

def setup_logging():
    logger.remove()
    fmt = "<green>{time:YYYY-MM-DD HH:mm:ss}</green> | <level>{level: <8}</level> | <cyan>{name}</cyan> | <level>{message}</level>"
    logger.add(sys.stdout, format=fmt, level=settings.log_level, colorize=True)
    logger.add("logs/pucmt_{time:YYYY-MM-DD}.log", rotation="00:00", retention="14 days", compression="gz", format=fmt, level="DEBUG", enqueue=True)
    logger.info("Logging ready | country={} | env={}", settings.active_country, settings.app_env)
