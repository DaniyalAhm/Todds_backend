from functools import wraps
from collections import defaultdict
from flask import request, jsonify
import time
from logging_utils import get_logger

logger = get_logger(__name__)

rate_limit_store = defaultdict(list)
MAX_REQUESTS_PER_MINUTE = 60

def rate_limit(f):
    @wraps(f)
    def decorated_function(*args, **kwargs):
        client_ip = request.remote_addr or 'unknown'
        now = time.time()
        rate_limit_store[client_ip] = [req_time for req_time in rate_limit_store[client_ip] if now - req_time < 60]
        if len(rate_limit_store[client_ip]) >= MAX_REQUESTS_PER_MINUTE:
            logger.warning(f"Rate limiting triggered for IP: {client_ip}")
            return jsonify({"error": "Too many requests"}), 429
        rate_limit_store[client_ip].append(now)
        return f(*args, **kwargs)
    return decorated_function