"""One HTTP session for the downloaders, patient with slow or busy servers.

A request that times out, can't connect, or gets a 429/5xx answer is retried up to
six times, waiting longer each time (4, 8, 16... seconds, capped at two minutes).
"""
import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

TIMEOUT = (30, 120)  # seconds to connect, seconds to wait for data


def session(user_agent="loadline-research/0.1"):
    retry = Retry(total=6, connect=6, read=6, status=6, backoff_factor=4,
                  status_forcelist=(429, 500, 502, 503, 504), allowed_methods=frozenset({"GET"}),
                  respect_retry_after_header=True)
    http = requests.Session()
    http.mount("https://", HTTPAdapter(max_retries=retry))
    http.headers["User-Agent"] = user_agent
    return http
