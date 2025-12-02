import random
# These are defaults.
NW_LATENCY_BASE = 0.960
NW_LATENCY_MU = 0.040
NW_LATENCY_SIGMA = 0.0
NUMBER_OF_CLIENTS = 1

def get_nw_latency():
    delay = NW_LATENCY_BASE + random.normalvariate(NW_LATENCY_MU, NW_LATENCY_SIGMA)
    if delay < 0:
        return NW_LATENCY_BASE
    return delay
